"""Exact explanation values from stateless results and owned immutable snapshots."""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session
from test_auth import setup, bootstrap
from test_experiences import participant, create, read
from test_personalization import control, learn, edit
from healingpath.api import app
from healingpath import experiences
from healingpath.db_models import Experience
from healingpath.explanation import ExplanationV2
from healingpath.models import CurrentState, Preferences
from healingpath.recommendation import rank_spots, calculate_user_need_vector
from healingpath.sample_spots import SAMPLE_SPOTS
from healingpath.text_analysis import DisabledAnalyzer, get_text_analyzer


def endpoint(id): return '/api/experiences/'+id+'/explanation'


@pytest.mark.parametrize('state,profile,limit', [
    (dict(stress_level=7,cognitive_fatigue=6,social_need=0),dict(green_pref=.7,water_pref=.6,open_pref=.4),60),
    (dict(stress_level=0,cognitive_fatigue=0,social_need=5),dict(green_pref=0,water_pref=0,open_pref=0),1),
    (dict(stress_level=10,cognitive_fatigue=10,social_need=-5),dict(green_pref=.55,water_pref=.6,open_pref=.65),120),
])
def test_demo_exact_engine_values_without_persistence(state,profile,limit):
    app.dependency_overrides[get_text_analyzer]=lambda:DisabledAnalyzer()
    try:
        with TestClient(app) as c:
            response=c.post('/api/recommendations',json=dict(state=state,profile=profile,max_accept_min=limit))
        assert response.status_code==200
        data=response.json();ex=data['explanation']
        ExplanationV2.model_validate(ex)
        expected=[r for r in rank_spots(CurrentState(**state),Preferences(**profile),[s.spot for s in SAMPLE_SPOTS],limit) if r.final_score > 0][:6]
        assert ex['need_vector']==data['user_need_vector']==list(calculate_user_need_vector(CurrentState(**state),Preferences(**profile)))
        assert len(ex['spots'])==len(data['recommendations'])==len(expected)
        assert ex['personalization'] is None and ex['text']['status']=='not_requested'
        assert ex['max_accept_min']==limit and ex['fatigue_used']==state['cognitive_fatigue']
        for a,b,item in zip(ex['spots'],expected,data['recommendations']):
            assert a['spot_id']==b.spot_id
            assert a['spot_vector']==list(b.spot_vector)
            assert a['reference_travel_min']==item['travel_time_min']
            for key in ('match_score','distance_factor','difficulty_penalty','feasibility','final_score'):
                assert a[key]==getattr(b,key)==item[key]
        assert response.headers['cache-control']=='no-store'
    finally:app.dependency_overrides.pop(get_text_analyzer,None)


def test_registered_immutable_profile_text_and_provider_free_read(participant,monkeypatch):
    c,e,a=participant
    first=create(c,emotion_text='synthetic explanation marker').json();id=first['experience_id']
    snapshot=read(c,id);ex=first['explanation']
    assert ex['text']['status']=='applied' and ex['personalization'] is None
    assert ex['need_vector']==list(calculate_user_need_vector(CurrentState(**snapshot['state_snapshot']['effective']),Preferences(**snapshot['profile_snapshot']['effective'])))
    assert ex['need_vector'][0]==.6*.4+.4*.8  # .55 base + .25 temporary, no quantization
    assert edit(c,green_pref=.1,water_pref=.9,max_accept_min=10).status_code==200
    def forbidden(*args,**kwargs):raise AssertionError('No new provider or ranking for explanation')
    monkeypatch.setattr(experiences,'resolve_analysis',forbidden)
    monkeypatch.setattr(experiences,'rank_spots',forbidden)
    monkeypatch.setattr(experiences,'compute_route',forbidden)
    for _ in range(2):
        r=c.get(endpoint(id));assert r.status_code==200 and r.json()==ex
        assert r.headers['cache-control']=='no-store'
    assert read(c,id)==snapshot and a.calls==1
    assert 'synthetic explanation marker' not in str(ex)


def test_personalization_snapshot_stays_canonical(participant):
    c,e,a=participant
    assert control(c,'enable').status_code==200
    learn(c)
    first=create(c,emotion_text='synthetic').json();ctx=first['profile_context'];ex=first['explanation']
    assert any(ctx['learned_adjustments'].values())
    assert ex['personalization']==dict(base=ctx['base'],adjustment=ctx['learned_adjustments'],personalized=ctx['request'])
    assert ctx['effective']['green_pref']==min(1,ctx['request']['green_pref']+.25)
    assert control(c,'reset').status_code==200
    assert c.get(endpoint(first['experience_id'])).json()==ex


def test_legacy_v1_snapshot_supported_without_rewriting(participant):
    c,e,a=participant;first=create(c).json();id=first['experience_id']
    with Session(e) as db:
        row=db.get(Experience,id)
        row.versions={**row.versions,'snapshot_schema':'experience-v1','personalization_rule':None}
        row.versions={k:v for k,v in row.versions.items() if k!='recommendation_contract'}
        p=dict(row.profile_snapshot)
        for key in ('personalization_enabled','personalization_rule','reset_epochs','learned_adjustments'):p.pop(key)
        p['personalization_revision']=None;row.profile_snapshot=p;db.commit()
    before=read(c,id)
    legacy={k:v for k,v in first['explanation'].items() if k!='status'}
    legacy['version']='recommendation-explanation-v1'
    assert c.get(endpoint(id)).json()==legacy
    assert read(c,id)==before


@pytest.mark.parametrize('key',['ordered_dataset','recommendation'])
def test_unknown_historical_artifact_never_substitutes_current(participant,key):
    c,e,a=participant;id=create(c).json()['experience_id']
    with Session(e) as db:
        row=db.get(Experience,id);row.versions={**row.versions,key:'unknown-version'};db.commit()
    r=c.get(endpoint(id))
    assert r.status_code==409 and r.json()['detail']=='historical_version_unavailable'
    assert a.calls==0


def test_explanation_owner_and_session_boundary(participant):
    c,e,a=participant;id=create(c).json()['experience_id']
    with TestClient(app) as other:assert other.get(endpoint(id)).status_code==401
    from test_auth import register
    with TestClient(app) as other:
        register(other,e)
        assert other.get(endpoint(id)).status_code==404


@pytest.mark.parametrize('status',['applied','no_change','fallback'])
def test_demo_text_status_uses_actual_bounded_analysis(status):
    from healingpath.text_analysis import zero_steps, AnalysisUnavailable
    class SyntheticAnalyzer:
        provider,model,timeout_seconds='fake','explanation-test',1
        async def analyze(self,text):
            if status=='fallback':raise AnalysisUnavailable('provider_error')
            return zero_steps().model_copy(update={'green_pref_step':1 if status=='applied' else 0})
    app.dependency_overrides[get_text_analyzer]=SyntheticAnalyzer
    try:
        with TestClient(app) as c:
            r=c.post('/api/recommendations',json=dict(state=dict(stress_level=5,cognitive_fatigue=4,social_need=0),
                profile=dict(green_pref=.55,water_pref=.6,open_pref=.65),max_accept_min=60,emotion_text='synthetic'))
        assert r.status_code==200
        body=r.json();ex=body['explanation'];analysis=body['analysis']
        assert ex['text']=={'status':status}
        assert ex['need_vector']==list(calculate_user_need_vector(CurrentState(**analysis['effective_state']),Preferences(**analysis['effective_profile'])))
        assert ex['personalization'] is None and 'synthetic' not in str(ex)
    finally:app.dependency_overrides.pop(get_text_analyzer,None)
