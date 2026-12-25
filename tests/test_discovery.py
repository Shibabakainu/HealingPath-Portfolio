"""Offline origin-aware vertical backend checks; disposable DBs and fake matrix."""
import asyncio
from contextlib import asynccontextmanager
from datetime import timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import select, func
from sqlalchemy.orm import Session

from test_auth import setup, register, bootstrap, PROFILE
from test_experiences import create, read
from healingpath.api import app
from healingpath import discovery
from healingpath.db_models import Experience, Feedback, Profile, PersonalizationState, PersonalizationUpdate, AuthSession, User, now
from healingpath.models import CurrentState, Preferences, Spot
from healingpath.recommendation import rank_spots, calculate_user_need_vector, cosine_similarity
from healingpath.sample_spots import SAMPLE_SPOTS
from healingpath.text_analysis import get_text_analyzer, DisabledAnalyzer, zero_steps
from healingpath.travel_provider import get_travel_provider, TransitEstimate, TransitMatrix, TravelUnavailable

STATE = dict(stress_level=7, cognitive_fatigue=6, social_need=0)


class Label:
    def __init__(self, ja='合成の公共駅', en='Synthetic public station'):
        self.ja, self.en = ja, en
    def model_dump(self):
        return dict(ja=self.ja, en=self.en)


class Matrix:
    name, enabled, timeout_seconds = 'fake', True, .2
    def __init__(self):
        self.calls = []
        self.scenario = 'success'
        self.partial = False
    async def durations(self, origin, destinations):
        self.calls.append((origin, destinations))
        if self.scenario == 'slow':
            await asyncio.sleep(1)
        if self.scenario in ('quota_limited', 'provider_error', 'timeout'):
            raise TravelUnavailable(self.scenario)
        if self.scenario == 'malformed':
            return TransitMatrix({d.spot_id: SimpleNamespace(duration_seconds=float('nan'), distance_meters=1)
                                  for d in destinations}, {}, '2026-11-09T00:00:00Z')
        estimates, failures = {}, {}
        for index, dest in enumerate(destinations):
            if self.partial and index % 2:
                failures[dest.spot_id] = 'no_route'
            else:
                seconds = 600 + index*30 + (0 if origin[1] < 136 else 1800)
                estimates[dest.spot_id] = TransitEstimate(seconds, 1000+index*100)
        return TransitMatrix(estimates, failures, '2026-11-09T00:00:00Z')


@pytest.fixture
def service(setup, monkeypatch):
    client, engine = setup
    matrix = Matrix()
    origins = {id: SimpleNamespace(origin_id=id, region=region, label=Label(), latitude=lat, longitude=lon)
        for id, region, lat, lon in [('kobe-sannomiya', 'kobe', 34.693, 135.195),
            ('osaka-umeda', 'osaka', 34.702, 135.496), ('tokyo-station', 'tokyo', 35.681, 139.767)]}
    from healingpath.expansion_catalog import load_expansion_catalog
    arrivals = {spot.spot_id: SimpleNamespace(spot_id=spot.spot_id, label=Label(),
        waypoint=SimpleNamespace(model_dump=lambda **kwargs: {'address': 'Synthetic official park entrance, Japan'}),
        official_access_url=spot.references[0].url, notes=Label(), remaining_access=Label(),
        external_url='https://www.google.com/maps/dir/?api=1&destination=synthetic-public-arrival&travelmode=transit')
        for spot in load_expansion_catalog().spots}
    monkeypatch.setattr(discovery, 'registry', lambda: (lambda: tuple(origins.values()), origins.get, arrivals.get))
    app.dependency_overrides[get_travel_provider] = lambda: matrix
    app.dependency_overrides[get_text_analyzer] = DisabledAnalyzer
    try:
        yield client, engine, matrix
    finally:
        app.dependency_overrides.pop(get_travel_provider, None)
        app.dependency_overrides.pop(get_text_analyzer, None)


def request(client, **changes):
    return client.post('/api/discovery', json={**dict(mode='demo', origin_id='osaka-umeda',
        destination_region='osaka', state=STATE), **changes})


def registered(client, **changes):
    return client.post('/api/discovery', headers=bootstrap(client), json={**dict(mode='registered',
        origin_id='osaka-umeda', destination_region='osaka', state=STATE), **changes})


@pytest.mark.parametrize('region,origin', [('kobe','kobe-sannomiya'),('osaka','osaka-umeda'),('tokyo','tokyo-station')])
@pytest.mark.parametrize('enabled',[False,True])
def test_persisted_regional_cycle_privacy_idempotency_and_feedback(service,region,origin,enabled):
    from uuid import uuid4
    from test_experiences import patch
    c,e,matrix=service;matrix.enabled=enabled
    # The fake adapter's availability is explicit (normally inherited from config).
    register(c,e)
    assert c.put('/api/engagement',headers=bootstrap(c),json={'expected_revision':1,'action':'enable'}).status_code==200
    body=dict(mode='registered',origin_id=origin,destination_region=region,state=STATE,
        client_request_id=str(uuid4()),emotion_text='SYNTHETIC_PRIVATE_TEXT')
    first=c.post('/api/experiences/discovery',headers=bootstrap(c),json=body)
    assert first.status_code==200,first.text
    data=first.json();id=data['experience_id']
    assert data['experience_persisted']
    retry=c.post('/api/experiences/discovery',headers=bootstrap(c),json=body)
    assert retry.json()==data and len(matrix.calls)==int(enabled)
    rows=data['recommendations']+data['environmental_discovery'];spot=rows[0]['spot_id']
    assert patch(c,id,{'selected_spot_id':'unexposed-spot'}).status_code==422
    assert patch(c,id,{'selected_spot_id':spot}).status_code==200
    assert patch(c,id,dict(spot_id=spot,arrival_confirmed=True,readiness_mode='continue',requested_duration_min=15,
        activity_duration_min=15,activity_family='independent_pause' if region!='kobe' else None)).status_code==(200 if region!='kobe' else 422)
    if region=='kobe':
        assert patch(c,id,dict(spot_id=spot,arrival_confirmed=True,readiness_mode='continue',requested_duration_min=15,
            activity_duration_min=None,activity_family=None)).status_code==200
    feedback=c.post('/api/experiences/'+id+'/feedback',headers=bootstrap(c),json={'recommendation_suitability':4,'environment_match':4,
        'overall_satisfaction':5,'journey_burden_perception':5,**({'activity_usefulness':5} if region!='kobe' else {})})
    assert feedback.status_code==200,feedback.text
    assert feedback.json()['personalization_processing']['decision']['reason']=='INCOMPATIBLE_EXPERIENCE_VERSION'
    assert c.get('/api/experiences/'+id+'/feedback').json()['feedback']['environment_match']==4
    engagement=c.get('/api/engagement')
    assert engagement.status_code==200 and engagement.json()['qualifying_self_reports']==0
    history=c.get('/api/experiences').json()['experiences']
    assert len(history)==1 and history[0]['selected_spot_id']==spot
    assert 'SYNTHETIC_PRIVATE_TEXT' not in str(history)
    assert 'latitude' not in str(history) and 'longitude' not in str(history)
    assert c.post('/api/experiences/discovery',json=body).status_code==403
    c.cookies.clear();register(c,e)
    assert c.get('/api/experiences/'+id).status_code==404
    assert c.get('/api/experiences/'+id+'/feedback').status_code==404
    assert patch(c,id,{'selected_spot_id':spot}).status_code==404


def test_persisted_discovery_rejects_guest_csrf_and_client_scores(service):
    from uuid import uuid4
    c,e,matrix=service
    body=dict(mode='registered',origin_id='osaka-umeda',destination_region='osaka',state=STATE,client_request_id=str(uuid4()))
    assert c.post('/api/experiences/discovery',headers=bootstrap(c),json=body).status_code==401
    register(c,e)
    assert c.post('/api/experiences/discovery',json=body).status_code==403
    assert c.post('/api/experiences/discovery',headers={**bootstrap(c),'Origin':'https://untrusted.invalid'},json=body).status_code==403
    assert c.post('/api/experiences/discovery',headers=bootstrap(c),json={**body,'recommendations':[{'final_score':1}]}).status_code==422
    assert c.post('/api/experiences/discovery',headers=bootstrap(c),json={**body,'mode':'demo'}).status_code==422
    assert c.get('/api/experiences').json()['experiences']==[] and not matrix.calls


@pytest.mark.parametrize('origin,region,count', [
    ('kobe-sannomiya', 'kobe', 6), ('osaka-umeda', 'osaka', 6), ('tokyo-station', 'tokyo', 6),
])
def test_region_preselection_positive_feasibility_and_real_engine_equivalence(service, origin, region, count):
    client, engine, matrix = service
    response = request(client, origin_id=origin, destination_region=region)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body['contract'] == discovery.CONTRACT and body['origin']['origin_id'] == origin
    assert body['destination_region'] == region and body['travel_mode'] == 'TRANSIT'
    assert len(matrix.calls) == 1 and len(matrix.calls[0][1]) == count
    assert not body['legacy_reference_used'] and not body['experience_persisted']
    assert body['mode'] == ('mixed' if region == 'kobe' else 'travel_adjusted')
    assert body['provider_status'] == 'ok' and len(body['recommendations']) == 6
    state = CurrentState(**STATE); prefs = Preferences(**discovery.DEMO_PREFS)
    spots = [Spot(item['spot_id'], item['spot_name'], *item['spot_vector'],
                  item['travel_time_min'], item['difficulty']) for item in body['recommendations']]
    exact = rank_spots(state, prefs, spots, 60)
    assert [r.spot_id for r in exact] == [r['spot_id'] for r in body['recommendations']]
    for actual, expected in zip(body['recommendations'], exact):
        for field in ('match_score', 'feasibility', 'final_score', 'distance_factor', 'difficulty_penalty'):
            assert actual[field] == getattr(expected, field)
        assert actual['travel']['kind'] == 'origin_transit'
        assert actual['travel']['departure_time'] == '2026-11-09T00:00:00Z'
        assert 'origin=' not in actual['directions_url']
        assert not actual['arrival']['internal_route_ready']
    if region != 'kobe':
        assert all(r['provisional'] and r['display']['en']['name'] for r in body['recommendations'])
    assert response.headers['cache-control'] == 'no-store'
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(Experience)) == 0


def test_same_environment_different_origins_changes_duration_and_score_not_need(service):
    client, _, matrix = service
    a = request(client, origin_id='osaka-umeda').json()
    b = request(client, origin_id='tokyo-station').json()
    assert a['user_need_vector'] == b['user_need_vector']
    before = {r['spot_id']: r for r in a['recommendations']}
    assert all(r['travel_time_min'] > before[r['spot_id']]['travel_time_min'] for r in b['recommendations'])
    assert any(r['final_score'] != before[r['spot_id']]['final_score'] for r in b['recommendations'])
    assert len(matrix.calls) == 2


def test_partial_routes_keep_unknown_feasibility_separate(service):
    client, _, matrix = service; matrix.partial = True
    body = request(client).json()
    assert body['mode'] == 'mixed' and body['provider_status'] == 'partial'
    assert len(body['recommendations']) == 3 and len(body['environmental_discovery']) == 3
    for item in body['environmental_discovery']:
        assert item['travel']['reason_code'] == 'no_route'
        assert item['match_score'] > 0
        assert all(item[key] is None for key in ('travel_time_min', 'distance_factor',
            'difficulty_penalty', 'feasibility', 'final_score'))
    assert not {r['spot_id'] for r in body['recommendations']} & {r['spot_id'] for r in body['environmental_discovery']}


@pytest.mark.parametrize('scenario,reason', [('quota_limited', 'quota_limited'),
    ('provider_error', 'provider_error'), ('timeout', 'timeout'), ('slow', 'timeout'),
    ('malformed', 'invalid_response'), ('disabled', 'provider_disabled')])
def test_provider_failures_are_usable_environment_only_without_legacy_times(service, scenario, reason):
    client, _, matrix = service
    matrix.scenario = scenario
    if scenario == 'disabled':
        matrix.enabled = False
    body = request(client, origin_id='tokyo-station').json()
    assert body['mode'] == 'environment_only' and body['provider_status'] == reason
    assert not body['recommendations'] and len(body['environmental_discovery']) == 6
    assert body['discovery_status'] == 'ok'
    assert all(r['travel_time_min'] is None and r['travel']['reason_code'] == reason
               for r in body['environmental_discovery'])
    assert len(matrix.calls) == (0 if scenario == 'disabled' else 1)


def test_sannomiya_origin_does_not_implicitly_enable_legacy_reference(service):
    client, _, matrix = service; matrix.enabled = False
    body = request(client, origin_id='kobe-sannomiya', destination_region='kobe').json()
    assert not body['legacy_reference_used'] and body['mode'] == 'environment_only'
    assert all(r['travel_time_min'] is None for r in body['environmental_discovery'])


@pytest.mark.parametrize('change', [dict(origin_id='unknown'), dict(destination_region='kyoto'),
    dict(origin={'latitude': 35., 'longitude': 139.}), dict(profile={'green_pref': 1}),
    dict(max_accept_min=999), dict(state={**STATE, 'stress_level': True}), dict(emotion_text='x'*1001)])
def test_invalid_input_cannot_trigger_paid_provider(service, change):
    client, _, matrix = service
    response = request(client, **change)
    assert response.status_code == 422 and not matrix.calls


def test_registered_uses_exact_backend_profile_and_no_discovery_persistence(service):
    client, engine, matrix = service
    assert register(client, engine, initial_profile={**PROFILE, 'green_pref': .55,
        'water_pref': .60, 'open_pref': .65, 'max_accept_min': 80}).status_code == 200
    response = registered(client); assert response.status_code == 200, response.text
    body = response.json()
    expected = dict(green_pref=.55, water_pref=.60, open_pref=.65)
    assert body['max_accept_min'] == 80 and body['profile_context']['base'] == expected
    assert body['analysis']['baseline_profile'] == expected
    assert body['user_need_vector'] == list(calculate_user_need_vector(CurrentState(**STATE), Preferences(**expected)))
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(Experience)) == 0
        assert db.scalar(select(func.count()).select_from(Feedback)) == 0
        assert db.scalar(select(func.count()).select_from(PersonalizationUpdate)) == 0
        profile = db.scalar(select(Profile))
        assert profile.green_pref == .55 and profile.water_pref == .60 and profile.open_pref == .65


def test_registered_csrf_expiration_and_demo_profile_isolation(service):
    client, engine, matrix = service
    assert registered(client).status_code == 401
    register(client, engine)
    assert client.post('/api/discovery', json=dict(mode='registered', origin_id='osaka-umeda',
        destination_region='osaka', state=STATE)).status_code == 403
    demo = request(client).json()
    assert demo['analysis']['baseline_profile'] == discovery.DEMO_PREFS and demo['max_accept_min'] == 60
    matrix.calls.clear()
    with Session(engine) as db:
        db.scalar(select(AuthSession)).expires_at = now()-timedelta(seconds=1); db.commit()
    assert registered(client).status_code == 401 and not matrix.calls


def test_text_steps_do_not_mutate_backend_profile_and_personalization_pipeline(service):
    client, engine, _ = service
    register(client, engine, initial_profile={**PROFILE, 'green_pref': .55, 'water_pref': .60, 'open_pref': .65})
    class Analyzer:
        provider, model, timeout_seconds = 'fake', 'synthetic', 1
        async def analyze(self, text):
            return zero_steps().model_copy(update={'green_pref_step': 1})
    app.dependency_overrides[get_text_analyzer] = Analyzer
    body = registered(client, emotion_text='synthetic supplementary statement').json()
    assert body['profile_context']['base']['green_pref'] == .55
    assert body['profile_context']['effective']['green_pref'] == .8
    with Session(engine) as db:
        assert db.scalar(select(Profile)).green_pref == .55
        assert db.scalar(select(func.count()).select_from(PersonalizationUpdate)) == 0


def test_zero_need_skips_routes_and_long_distance_has_no_zero_score_fill(service):
    client, engine, matrix = service
    register(client, engine, initial_profile={**PROFILE, 'green_pref': 0., 'water_pref': 0., 'open_pref': 0.})
    zero = registered(client, state=dict(stress_level=0, cognitive_fatigue=0, social_need=5)).json()
    assert zero['status'] == zero['discovery_status'] == 'insufficient_need'
    assert not matrix.calls and not zero['recommendations'] and not zero['environmental_discovery']
    with Session(engine) as db:
        p=db.scalar(select(Profile)); p.max_accept_min=1.; db.commit()
    body = registered(client).json()
    assert body['mode'] == 'travel_adjusted' and body['status'] == 'no_match'
    assert not body['recommendations'] and not body['environmental_discovery']


def test_provider_budget_denial_falls_back_without_call_and_public_rate_limit(service, monkeypatch):
    client, _, matrix = service
    @asynccontextmanager
    async def busy(*args):
        from fastapi import HTTPException
        raise HTTPException(429, 'provider_busy')
        yield
    monkeypatch.setattr(discovery, 'provider_budget', busy)
    body = request(client).json()
    assert body['provider_status'] == 'provider_busy' and body['environmental_discovery']
    assert not matrix.calls
    monkeypatch.setenv('HEALINGPATH_RATE_PUBLIC_DISCOVERY', '1')
    response = request(client)
    assert response.status_code == 429 and response.headers['cache-control'] == 'no-store'
    assert not matrix.calls


def test_legacy_history_snapshot_is_unchanged_after_origin_discovery(service):
    client, engine, _ = service
    register(client, engine)
    old = create(client).json(); before = read(client, old['experience_id'])
    assert registered(client, destination_region='tokyo', origin_id='tokyo-station').status_code == 200
    assert read(client, old['experience_id']) == before
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(Experience)) == 1


def test_locations_get_has_no_provider_call_and_no_origin_coordinate_echo(service):
    client, _, matrix = service
    response = client.get('/api/discovery/locations')
    assert response.status_code == 200 and response.headers['cache-control'] == 'no-store'
    body = response.json()
    assert body['active_counts'] == dict(kobe=18, osaka=6, tokyo=6)
    assert {r['origin_id'] for r in body['origins']} == {'kobe-sannomiya', 'osaka-umeda', 'tokyo-station'}
    assert all(set(r) == {'origin_id', 'region', 'label'} for r in body['origins'])
    assert not matrix.calls


def test_process_matrix_batch_limit_is_shared_across_distinct_client_ips(service, monkeypatch):
    client, _, matrix = service
    monkeypatch.setenv('HEALINGPATH_RATE_TOTAL_DISCOVERY', '1')
    assert request(client).json()['provider_status'] == 'ok'
    # Different simulated socket peers still consume the same process budget;
    # client-supplied forwarded headers do not establish a different identity.
    from fastapi.testclient import TestClient
    with TestClient(app, client=('198.51.100.25', 60000)) as other:
        second = request(other)
        assert second.status_code == 200
        assert second.json()['provider_status'] == 'quota_limited'
        assert second.json()['environmental_discovery'] and not second.json()['recommendations']
    assert len(matrix.calls) == 1


def test_existing_personalization_projection_and_engagement_remain_independent(service):
    client, engine, _ = service
    register(client, engine, initial_profile={**PROFILE, 'green_pref': .55, 'water_pref': .60, 'open_pref': .65})
    with Session(engine) as db:
        identity=db.scalar(select(User)).id
        row=db.get(PersonalizationState, identity)
        if row is None:
            row=PersonalizationState(user_id=identity);db.add(row)
        row.enabled=True;row.green_sum_units=8;row.green_count=1;row.evidence_count=1;row.revision=2
        db.commit()
    personal = client.get('/api/personalization').json()
    engagement = client.get('/api/engagement').json()
    body = registered(client).json()
    assert body['analysis']['baseline_profile'] == personal['personalized']
    assert body['profile_context']['learned_adjustments'] == personal['adjustments']
    assert body['profile_context']['base']['green_pref'] == .55
    assert body['profile_context']['request']['green_pref'] == .5750000000000001
    assert client.get('/api/personalization').json() == personal
    assert client.get('/api/engagement').json() == engagement


def test_actual_location_registry_and_arrivals_activate_all_twelve_without_legacy_mutation(setup):
    client, engine = setup
    matrix=Matrix();app.dependency_overrides[get_travel_provider]=lambda:matrix
    app.dependency_overrides[get_text_analyzer]=DisabledAnalyzer
    try:
        config=client.get('/api/discovery/locations').json()
        assert len(config['origins']) >= 13 and config['active_counts'] == dict(kobe=18, osaka=6, tokyo=6)
        for origin,region in [('tokyo-station','tokyo'),('osaka-umeda','osaka')]:
            body=request(client,origin_id=origin,destination_region=region).json()
            assert len(body['recommendations']) == 6 and body['mode'] == 'travel_adjusted'
            assert all(item['directions_url'].startswith('https://www.google.com/maps/dir/') and
                       item['arrival']['official_access_url'].startswith('https://') for item in body['recommendations'])
            # New arrivals use verified official access identities, never the
            # staged Wikidata summit/falls reference coordinates.
            assert all(target.address and target.latitude is None and target.longitude is None
                       for target in matrix.calls[-1][1])
        assert len(SAMPLE_SPOTS) == 18
        with Session(engine) as db:
            assert db.scalar(select(func.count()).select_from(Experience)) == 0
    finally:
        app.dependency_overrides.pop(get_travel_provider,None)
        app.dependency_overrides.pop(get_text_analyzer,None)


def test_discovery_request_size_guard_and_error_responses_do_not_echo_input(service):
    client, _, matrix = service
    marker='synthetic-private-input-marker'
    response=client.post('/api/discovery',content=marker*2000,headers={'Content-Type':'application/json'})
    assert response.status_code == 413 and marker not in response.text
    assert response.headers['cache-control'] == 'no-store' and not matrix.calls
