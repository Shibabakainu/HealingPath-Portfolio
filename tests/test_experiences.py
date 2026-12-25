"""Canonical synthetic experience cycles, isolated migrated databases only."""
import asyncio
import json
from uuid import uuid4
from concurrent.futures import ThreadPoolExecutor
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text, event, func
from sqlalchemy.orm import Session
from sqlalchemy.exc import OperationalError
from alembic import command
from alembic.config import Config

from test_auth import setup, register, bootstrap, PROFILE, PASSWORD
from healingpath.api import app
from healingpath.database import get_db, make_engine
from healingpath.db_models import Experience, Profile
from healingpath import experiences as service
from healingpath.text_analysis import get_text_analyzer, zero_steps, AnalysisUnavailable
from healingpath.route_provider import get_route_provider, RouteEstimate

STATE=dict(stress_level=5,cognitive_fatigue=4,social_need=-1)


class Analyzer:
    provider,model,timeout_seconds='fake','experience-test',1
    calls=0
    async def analyze(self,text):
        self.calls+=1
        await asyncio.sleep(.05)
        return zero_steps().model_copy(update={'green_pref_step':1})


@pytest.fixture
def participant(setup):
    c,e=setup
    register(c,e,initial_profile={**PROFILE,'green_pref':.55,'water_pref':.6,'open_pref':.65,'transport_mode':'walk'})
    a=Analyzer();app.dependency_overrides[get_text_analyzer]=lambda:a
    try:yield c,e,a
    finally:app.dependency_overrides.pop(get_text_analyzer,None);app.dependency_overrides.pop(get_route_provider,None)


def create(c,**changes):
    return c.post('/api/experiences',headers=bootstrap(c),json={**dict(client_request_id=str(uuid4()),current_state=STATE),**changes})


def read(c,id):return c.get('/api/experiences/'+id).json()
def patch(c,id,body):return c.patch('/api/experiences/'+id,headers=bootstrap(c),json=body)
def select_first(c,id):
    spot=read(c,id)['top6_snapshot'][0]['spot_id']
    assert patch(c,id,{'selected_spot_id':spot}).status_code==200
    return spot


def test_canonical_creation_retry_privacy_and_replay(participant,caplog,monkeypatch):
    from pathlib import Path
    import logging
    c,e,a=participant;request_id=str(uuid4());secret='synthetic emotion text PRIVACY_MARKER'
    caplog.set_level(logging.INFO,logger='sqlalchemy.engine.Engine')
    invocations=[];original=service.rank_spots
    def counted(*args):invocations.append(1);return original(*args)
    monkeypatch.setattr(service,'rank_spots',counted)
    first=create(c,client_request_id=request_id,emotion_text=secret)
    assert first.status_code==200,first.text
    body=first.json();id=body['experience_id'];saved=read(c,id)
    assert saved['profile_snapshot']['base']==dict(green_pref=.55,water_pref=.6,open_pref=.65)
    assert saved['profile_snapshot']['effective']['green_pref']==.8
    assert saved['state_snapshot']=={'baseline':STATE,'effective':STATE}
    assert saved['analysis_snapshot']['text_used'] and saved['analysis_snapshot']['steps']['green_pref_step']==1
    assert saved['profile_snapshot']['profile_revision']==1 and saved['versions']['snapshot_schema']=='experience-v3'
    assert all(saved['versions'][k] for k in saved['versions'] if k!='personalization_rule')
    assert [r['rank'] for r in saved['top6_snapshot']]==list(range(1,7))
    assert saved['top6_snapshot']==[{k:r[k] for k in ('spot_id','rank','match_score','feasibility','final_score')} for r in body['recommendations']]
    second=create(c,client_request_id=request_id,emotion_text='different retry data is ignored')
    assert second.json()==body and a.calls==1 and len(invocations)==1
    with Session(e) as db:
        rows=db.scalars(select(Experience)).all();assert len(rows)==1
        assert secret not in repr(vars(rows[0]))
    assert secret not in c.get('/api/experiences').text and secret not in caplog.text
    assert secret.encode() not in Path(e.url.database).read_bytes()
    from healingpath.models import CurrentState, Preferences
    from healingpath.recommendation import rank_spots
    from healingpath.sample_spots import SAMPLE_SPOTS
    replay=rank_spots(CurrentState(**saved['state_snapshot']['effective']),Preferences(**saved['profile_snapshot']['effective']),[s.spot for s in SAMPLE_SPOTS],saved['profile_snapshot']['max_accept_min'])[:6]
    assert [r.final_score for r in replay]==[r['final_score'] for r in saved['top6_snapshot']]
    assert first.headers['cache-control']=='no-store'


@pytest.mark.parametrize('field,value',[('profile',{'green_pref':1}),('max_accept_min',999),('user_id','other'),('versions',{}),('current_state',dict(STATE,stress_level=True)),('emotion_text','x'*1001)])
def test_closed_creation_validation(participant,field,value):
    c,e,a=participant
    assert create(c,**{field:value}).status_code==422
    assert a.calls==0
    with Session(e) as db:assert db.scalar(select(func.count()).select_from(Experience))==0


def test_auth_csrf_origin_and_owner_history(participant):
    c,e,a=participant;id=create(c).json()['experience_id'];key=read(c,id)['client_request_id']
    other=TestClient(app)
    try:
        assert other.get('/api/experiences').status_code==401
        assert other.post('/api/experiences',headers=bootstrap(other),json=dict(client_request_id=key,current_state=STATE)).status_code==401
        register(other,e)
        assert other.get('/api/experiences/'+id).status_code==404
        assert patch(other,id,{'end_reason':'logout'}).status_code==404
        assert other.post('/api/experiences/'+id+'/journey',headers=bootstrap(other),json=dict(spot_id='suma-rikyu-park',origin={'latitude':34.694,'longitude':135.195},mode='walking')).status_code==404
        assert other.get('/api/experiences').json()['experiences']==[]
        second=create(other,client_request_id=key).json()['experience_id'];assert second!=id
        assert create(c,client_request_id=key).json()['experience_id']==id
        assert create(other,client_request_id=key).json()['experience_id']==second
        assert c.post('/api/experiences',json=dict(client_request_id=str(uuid4()),current_state=STATE)).status_code==403
        assert c.patch('/api/experiences/'+id,headers={**bootstrap(c),'Origin':'https://untrusted.invalid'},json={'end_reason':'logout'}).status_code==403
        assert c.post('/api/experiences/'+id+'/journey',json=dict(spot_id='suma-rikyu-park',origin={'latitude':34.694,'longitude':135.195},mode='walking')).status_code==403
        assert c.get('/api/experiences?user_id=other').status_code==422
        assert c.get('/api/experiences?limit=51').status_code==422
        assert c.get('/api/experiences?offset=-1').status_code==422
    finally:other.close()


def test_concurrent_duplicate_does_not_repeat_analyzer(participant):
    c,e,a=participant;key=str(uuid4());clients=[TestClient(app),TestClient(app)]
    for client in clients:client.cookies.update(c.cookies)
    headers=[bootstrap(client) for client in clients]
    def submit(i):return clients[i].post('/api/experiences',headers=headers[i],json=dict(client_request_id=key,current_state=STATE,emotion_text='synthetic concurrent text'))
    try:
        with ThreadPoolExecutor(2) as pool:rows=list(pool.map(submit,[0,1]))
        assert [r.status_code for r in rows]==[200,200]
        assert rows[0].json()==rows[1].json() and a.calls==1
        with Session(e) as db:assert db.scalar(select(func.count()).select_from(Experience))==1
    finally:
        for client in clients:client.close()


def test_profile_changes_do_not_mutate_history(participant):
    c,e,a=participant;id=create(c).json()['experience_id'];before=read(c,id)
    assert c.put('/api/profile',headers=bootstrap(c),json={**PROFILE,'green_pref':.65,'expected_revision':1}).status_code==200
    newer=create(c).json()['experience_id']
    assert read(c,id)==before
    assert read(c,newer)['profile_snapshot']['profile_revision']==2
    assert read(c,newer)['profile_snapshot']['base']['green_pref']==.65
    assert c.get('/api/experiences?limit=1').json()['experiences'][0]['experience_id']==newer
    assert c.get('/api/experiences?limit=1&offset=1').json()['experiences'][0]['experience_id']==id


def test_profile_copy_transaction_released_during_provider(participant):
    c,e,a=participant
    sessions=[]
    def dependency():
        with Session(e,expire_on_commit=False) as db:
            sessions.append(db);yield db
    app.dependency_overrides[get_db]=dependency
    class Concurrent(Analyzer):
        async def analyze(self,text):
            assert not sessions[-1].in_transaction()
            # A separate writer succeeds while the provider is running.
            with Session(e) as db:
                p=db.scalar(select(Profile));p.green_pref=.1;p.revision=2;db.commit()
            return await super().analyze(text)
    app.dependency_overrides[get_text_analyzer]=Concurrent
    id=create(c,emotion_text='synthetic').json()['experience_id']
    saved=read(c,id)
    assert saved['profile_snapshot']['base']['green_pref']==.55
    assert saved['profile_snapshot']['profile_revision']==1
    assert c.get('/api/profile').json()['revision']==2


def test_selection_canonical_change_and_finalization(participant):
    c,e,a=participant;id=create(c).json()['experience_id'];saved=read(c,id)
    first=select_first(c,id)
    assert read(c,id)['selected_result']==saved['top6_snapshot'][0]
    assert patch(c,id,{'selected_spot_id':'not-exposed'}).status_code==422
    assert patch(c,id,{'selected_result':{'rank':1}}).status_code==422
    assert patch(c,id,{'state_snapshot':{}}).status_code==422
    second=saved['top6_snapshot'][1]['spot_id'];assert patch(c,id,{'selected_spot_id':second}).status_code==200
    assert read(c,id)['selected_result']==saved['top6_snapshot'][1]
    assert patch(c,id,{'end_reason':'reflection'}).json()['ended_at']
    assert patch(c,id,{'selected_spot_id':first}).status_code==409
    assert patch(c,id,{'end_reason':'reflection'}).status_code==200


def activity(spot,**changes):return dict(spot_id=spot,arrival_confirmed=True,readiness_mode='short',requested_duration_min=15,activity_duration_min=5,activity_family='greenery_observation',**changes)


@pytest.mark.parametrize('changes',[
    {'readiness_mode':'diagnosis'}, {'requested_duration_min':10}, {'activity_duration_min':15},
    {'activity_family':'invented'}, {'arrival_confirmed':False}, {'spot_id':'another'},
    {'activity_duration_min':True}, {'requested_duration_min':True}, {'journey_practicality':'within_tolerance'}])
def test_activity_validation(participant,changes):
    c,e,a=participant;id=create(c).json()['experience_id'];spot=select_first(c,id)
    body={**activity(spot),**changes};assert patch(c,id,body).status_code in (422,409)


def test_activity_supported_short_duration_and_selection_reset(participant):
    c,e,a=participant;id=create(c).json()['experience_id'];spot=select_first(c,id)
    family=next(iter(service.CAPABILITIES[spot]))
    result=patch(c,id,{**activity(spot),'activity_family':family})
    assert result.status_code==200,result.text
    assert result.json()['requested_duration_min']==15 and result.json()['activity_duration_min']==5
    unsupported=next((v for v in ('water_observation','seated_rest','short_low_effort_walk') if v not in service.CAPABILITIES[spot]),None)
    if unsupported:assert patch(c,id,{**activity(spot),'activity_family':unsupported}).status_code==422
    second=read(c,id)['top6_snapshot'][1]['spot_id'];patch(c,id,{'selected_spot_id':second})
    assert read(c,id)['activity_family'] is None and read(c,id)['arrival_confirmed'] is None
    stop={**activity(second),'activity_family':None,'activity_duration_min':None,'arrival_confirmed':False,'readiness_mode':'stop'}
    stopped=patch(c,id,stop).json();assert stopped['end_reason']=='stop_for_today' and stopped['ended_at']


@pytest.mark.parametrize('duration,status',[(60,'within_tolerance'),(1800,'within_tolerance'),(1800.01,'exceeds_tolerance'),(3600,'exceeds_tolerance')])
def test_linked_journey_server_derived_no_location_storage(participant,duration,status):
    c,e,a=participant;id=create(c).json()['experience_id'];spot=select_first(c,id)
    from healingpath.journey import DESTINATIONS
    # Choose an internal spot from the exposed six (fixture state exposes at least one).
    spot=next(r['spot_id'] for r in read(c,id)['top6_snapshot'] if DESTINATIONS[r['spot_id']].arrival)
    patch(c,id,{'selected_spot_id':spot})
    class Routes:
        name,enabled,timeout_seconds='fake',True,1
        calls=0
        async def route(self,origin,destination):self.calls+=1;return RouteEstimate(1200,duration,'_p~iF~ps|U_ulLnnqC_mqNvxq`@')
    p=Routes();app.dependency_overrides[get_route_provider]=lambda:p
    # Synthetic public test coordinates, transmitted transiently only.
    body=dict(spot_id=spot,origin=dict(latitude=34.694,longitude=135.195),mode='walking',max_accept_min=.001)
    r=c.post('/api/experiences/'+id+'/journey',headers=bootstrap(c),json=body)
    assert r.status_code==200,r.text
    assert r.json()['practicality']['status']==status and p.calls==1
    assert r.json()['practicality']['user_limit_minutes']==30
    saved=read(c,id);assert saved['journey_practicality']==status
    encoded=json.dumps(saved)
    for token in ('latitude','longitude','accuracy','encoded_polyline','34.694','135.195','duration_seconds','distance_meters'):assert token not in encoded
    with Session(e) as db:assert 'latitude' not in repr(vars(db.get(Experience,id)))
    patch(c,id,{'selected_spot_id':read(c,id)['top6_snapshot'][0]['spot_id']})
    if read(c,id)['selected_spot_id']!=spot:assert c.post('/api/experiences/'+id+'/journey',headers=bootstrap(c),json=body).status_code==409


def test_fallback_no_provider_and_demo_no_db(participant):
    c,e,a=participant;id=create(c).json()['experience_id']
    from healingpath.journey import DESTINATIONS
    spot=next(r['spot_id'] for r in read(c,id)['top6_snapshot'] if not DESTINATIONS[r['spot_id']].arrival)
    patch(c,id,{'selected_spot_id':spot})
    class Never:
        name,enabled,timeout_seconds='fake',True,1
        calls=0
        async def route(self,*args):self.calls+=1;raise AssertionError('fallback must not route')
    provider=Never();app.dependency_overrides[get_route_provider]=lambda:provider
    r=c.post('/api/experiences/'+id+'/journey',headers=bootstrap(c),json=dict(spot_id=spot,origin={'latitude':34.694,'longitude':135.195},mode='walking'))
    assert r.json()['status']=='fallback' and read(c,id)['journey_practicality']=='unknown' and provider.calls==0
    def no_db():raise AssertionError('demo must not access DB')
    app.dependency_overrides[get_db]=no_db
    try:
        assert c.post('/api/recommendations',json={'state':STATE,'profile':dict(green_pref=.55,water_pref=.6,open_pref=.65),'max_accept_min':30}).status_code==200
        assert c.post('/api/journey/route',json=dict(spot_id=spot,origin={'latitude':34.694,'longitude':135.195},mode='walking')).status_code==200
    finally:
        # setup fixture's dependency is restored by its own teardown; this test is last DB access.
        app.dependency_overrides.pop(get_db,None)
        def db():
            with Session(e,expire_on_commit=False) as session:yield session
        app.dependency_overrides[get_db]=db


def test_analysis_failure_recorded_no_raw_text(participant):
    c,e,a=participant
    class Fails(Analyzer):
        async def analyze(self,text):raise AnalysisUnavailable('provider_error')
    app.dependency_overrides[get_text_analyzer]=Fails
    id=create(c,emotion_text='synthetic fallback text').json()['experience_id'];saved=read(c,id)
    assert saved['analysis_snapshot']['status']=='fallback' and not saved['analysis_snapshot']['text_used']
    assert saved['analysis_snapshot']['steps']==zero_steps().model_dump()
    assert saved['profile_snapshot']['effective']==saved['profile_snapshot']['base']


def test_invalid_provider_label_does_not_break_analysis_fallback(participant):
    c,e,a=participant
    class Fails(Analyzer):
        model='invalid free form configuration label'
        async def analyze(self,text):raise AnalysisUnavailable('provider_error')
    app.dependency_overrides[get_text_analyzer]=Fails
    r=create(c,emotion_text='synthetic fallback')
    assert r.status_code==200
    saved=read(c,r.json()['experience_id'])
    assert saved['analysis_snapshot']['status']=='fallback' and saved['analysis_snapshot']['model'] is None


def test_commit_failure_no_partial_success(participant,monkeypatch):
    c,e,a=participant
    def fail_commit(db):
        if any(isinstance(v,Experience) for v in db.new):raise OperationalError('synthetic commit failure',None,None)
    event.listen(Session,'before_commit',fail_commit)
    try:
        assert create(c).status_code==503
        with Session(e) as db:assert db.scalar(select(func.count()).select_from(Experience))==0
    finally:event.remove(Session,'before_commit',fail_commit)


def test_invalid_recommendation_no_partial_snapshot(participant,monkeypatch):
    c,e,a=participant
    monkeypatch.setattr(service,'rank_spots',lambda *args:[])
    assert create(c).status_code==503
    with Session(e) as db:assert db.scalar(select(func.count()).select_from(Experience))==0


def test_corrupt_snapshot_read_rejected(participant):
    c,e,a=participant;id=create(c).json()['experience_id']
    with Session(e) as db:
        row=db.get(Experience,id);row.state_snapshot={'arbitrary':'not allowed'};db.commit()
    assert c.get('/api/experiences/'+id).status_code==503


def test_session_revoked_during_analysis_does_not_persist(participant):
    from healingpath.db_models import AuthSession
    from sqlalchemy import delete
    c,e,a=participant
    class Revokes(Analyzer):
        async def analyze(self,text):
            with Session(e) as db:db.execute(delete(AuthSession));db.commit()
            return await super().analyze(text)
    app.dependency_overrides[get_text_analyzer]=Revokes
    assert create(c,emotion_text='synthetic expiry').status_code==401
    with Session(e) as db:assert db.scalar(select(func.count()).select_from(Experience))==0


def test_same_inputs_demo_and_registered_semantics(participant):
    c,e,a=participant
    registered=create(c).json()
    demo=c.post('/api/recommendations',json=dict(state=STATE,profile={'green_pref':.55,'water_pref':.6,'open_pref':.65},max_accept_min=30)).json()
    assert registered['recommendations']==demo['recommendations'][:6]
    assert registered['analysis']==demo['analysis']


def test_account_deletion_cascades_experiences(participant):
    c,e,a=participant;create(c)
    assert c.request('DELETE','/api/auth/me',headers=bootstrap(c),json={'password':PASSWORD}).status_code==200
    with Session(e) as db:assert db.scalar(select(func.count()).select_from(Experience))==0


def test_upgrade_existing_foundation(tmp_path,monkeypatch):
    url='sqlite:///'+str(tmp_path/'upgrade.db');monkeypatch.setenv('HEALINGPATH_DATABASE_URL',url)
    cfg=Config('alembic.ini');command.upgrade(cfg,'3f9bb9e825e0')
    e=make_engine(url)
    with e.begin() as db:db.execute(text("INSERT INTO users VALUES ('synthetic-id','p-synthetic','synthetic-hash',CURRENT_TIMESTAMP,'test',CURRENT_TIMESTAMP)"))
    command.upgrade(cfg,'head')
    with e.connect() as db:
        assert db.scalar(text('SELECT count(*) FROM users'))==1
        assert db.scalar(text('SELECT count(*) FROM experience_sessions'))==0
    e.dispose()


def test_creation_lock_spans_processes(tmp_path):
    """A second OS process cannot enter while another worker owns this DB lock."""
    import subprocess
    import sys
    from healingpath.experience_lock import creation_lock
    url='sqlite:///'+str(tmp_path/'lock-test.db');e=make_engine(url)
    code='''
import asyncio,sys
from healingpath.database import make_engine
from healingpath.experience_lock import creation_lock
async def main():
 print('ready',flush=True)
 async with creation_lock(make_engine(sys.argv[1]),'synthetic-user'):print('entered',flush=True)
asyncio.run(main())
'''
    async def exercise():
        async with creation_lock(e,'synthetic-user'):
            child=subprocess.Popen([sys.executable,'-B','-u','-c',code,url],stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
            assert await asyncio.to_thread(child.stdout.readline)=='ready\n'
            await asyncio.sleep(.15)
            assert child.poll() is None
        stdout,stderr=await asyncio.to_thread(child.communicate,timeout=10)
        assert child.returncode==0 and stdout=='entered\n'
    try:asyncio.run(exercise())
    finally:e.dispose()
