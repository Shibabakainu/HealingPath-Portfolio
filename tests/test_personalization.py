"""Isolated database/API learning, epochs, snapshots, failure recovery and privacy."""
import json
from datetime import timedelta
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select,func,event,text,inspect
from sqlalchemy.orm import Session
from sqlalchemy.exc import OperationalError,IntegrityError
from alembic import command
from alembic.config import Config
from test_auth import setup,bootstrap,register,PASSWORD
from test_experiences import participant,create,read,patch,select_first,STATE,Analyzer
from test_feedback import send,endpoint
from healingpath.api import app
from healingpath.database import get_db,make_engine
from healingpath.db_models import (PersonalizationState as PS,PersonalizationUpdate as PU,
    Experience,Feedback,Profile,AuthSession,now)
from healingpath import personalization as service
from healingpath import feedback as feedback_service
from healingpath.personalization_rules import RULE,Statistics,adjustments
from healingpath.dataset_artifacts import historical_features,CURRENT_DATASET_VERSION
from healingpath.text_analysis import get_text_analyzer


def status(c):
    r=c.get('/api/personalization');assert r.status_code==200,r.text
    assert r.headers['cache-control']=='no-store'
    return r.json()


def control(c,action,revision=None):
    if revision is None:revision=status(c)['revision']
    return c.post('/api/personalization/'+action,headers=bootstrap(c),json={'expected_revision':revision})


def arrived(c):
    r=create(c);assert r.status_code==200,r.text
    id=r.json()['experience_id'];spot=select_first(c,id)
    assert patch(c,id,dict(spot_id=spot,arrival_confirmed=True,readiness_mode='continue',requested_duration_min=5,
        activity_duration_min=None,activity_family=None)).status_code==200
    return id


def learn(c,id=None,**values):
    id=id or arrived(c)
    r=send(c,id,dict(environment_match=5,choose_similar_again=True,**values));assert r.status_code==200,r.text
    return id,r.json()['personalization_processing']


def retry(c,id):return c.post(endpoint(id)+'/process',headers=bootstrap(c),json={})


def edit(c,**changes):
    p=c.get('/api/profile').json();rev=p.pop('revision')
    return c.put('/api/profile',headers=bootstrap(c),json={**p,**changes,'expected_revision':rev})


def events(e):
    with Session(e) as db:return db.scalars(select(PU).order_by(PU.after_revision)).all()


def test_default_off_zero_and_enable_no_evidence_behavior(participant):
    c,e,a=participant;s=status(c)
    assert not s['enabled'] and s['revision']==1 and s['evidence_count']==0
    assert s['base']==dict(green_pref=.55,water_pref=.6,open_pref=.65)
    assert s['personalized']==s['base'] and set(s['adjustments'].values())=={0}
    with Session(e) as db:assert db.scalar(select(func.count()).select_from(PS))==0
    before=create(c).json();old=arrived(c)
    enabled=control(c,'enable').json();assert enabled['enabled'] and enabled['revision']==2
    assert control(c,'enable').json()==enabled
    after=create(c).json()
    assert before['recommendations']==after['recommendations'] and before['analysis']==after['analysis']
    id,result=learn(c,old);assert result['decision']['reason']=='PERSONALIZATION_DISABLED'
    assert status(c)['evidence_count']==0


def test_learning_v2_precision_canonical_engine_and_immutable_history(participant):
    c,e,a=participant;control(c,'enable');profile=c.get('/api/profile').json()
    id=arrived(c);past=read(c,id);spot=past['selected_spot_id'];_,result=learn(c,id)
    assert result['decision']['reason']=='APPLIED'
    features=historical_features(CURRENT_DATASET_VERSION,spot)
    assert result['decision']['features']==features.model_dump()
    s=status(c);assert s['evidence_count']==1
    assert c.get('/api/profile').json()==profile
    made=create(c,emotion_text='synthetic transient privacy marker').json();snap=read(c,made['experience_id'])
    p=snap['profile_snapshot']
    assert snap['versions']['snapshot_schema']=='experience-v3' and snap['versions']['personalization_rule']==RULE
    assert p['base']==s['base'] and p['request']==s['personalized'] and p['learned_adjustments']==s['adjustments']
    assert p['personalization_revision']==s['revision'] and p['reset_epochs']==s['reset_epochs']
    assert p['effective']['green_pref']==min(1,p['request']['green_pref']+.25)
    assert made['analysis']['baseline_profile']==p['request']
    assert made['analysis']['actual_profile_delta']['green_pref']==pytest.approx(.25)
    demo=c.post('/api/recommendations',json=dict(state=STATE,profile=p['request'],max_accept_min=profile['max_accept_min'],
        emotion_text='synthetic transient privacy marker')).json()
    assert made['recommendations']==demo['recommendations'][:6] and made['analysis']==demo['analysis']
    assert c.get('/api/profile').json()==profile
    control(c,'reset');edit(c,green_pref=.7)
    latest=read(c,id)
    for k in ('state_snapshot','profile_snapshot','analysis_snapshot','versions','top6_snapshot'):assert latest[k]==past[k]
    assert 'synthetic transient privacy marker'.encode() not in Path(e.url.database).read_bytes()


@pytest.mark.parametrize('step',[-1,1])
def test_learned_inputs_then_temporary_steps_never_mutate_persistence(participant,step):
    from healingpath.text_analysis import zero_steps
    c,e,a=participant;control(c,'enable');learn(c)
    before=status(c);profile=c.get('/api/profile').json()
    class Steps(Analyzer):
        async def analyze(self,text):
            return zero_steps().model_copy(update={d+'_pref_step':step for d in ('green','water','open')})
    app.dependency_overrides[get_text_analyzer]=Steps
    result=create(c,emotion_text='synthetic bounded supplement')
    assert result.status_code==200,result.text
    p=read(c,result.json()['experience_id'])['profile_snapshot']
    assert p['base']==dict(green_pref=.55,water_pref=.6,open_pref=.65)
    for key,value in before['personalized'].items():
        assert p['request'][key]==value and p['effective'][key]==max(0,min(1,value+step*.25))
    assert status(c)==before and c.get('/api/profile').json()==profile


@pytest.mark.parametrize('rating,again,reason',[(None,None,'MISSING_ENVIRONMENT_FEEDBACK'),(3,True,'NEUTRAL_FEEDBACK'),
    (5,False,'CONFLICTING_ANSWERS'),(1,True,'CONFLICTING_ANSWERS'),(4,None,'APPLIED'),(2,False,'APPLIED')])
def test_evidence_classification(participant,rating,again,reason):
    c,e,a=participant;control(c,'enable');id=arrived(c)
    r=send(c,id,dict(overall_satisfaction=4,environment_match=rating,choose_similar_again=again))
    result=r.json()['personalization_processing'];assert result['decision']['reason']==reason
    assert status(c)['evidence_count']==(1 if reason=='APPLIED' else 0)
    assert retry(c,id).json()==result and len(events(e))==2


def test_controls_clear_epochs_keep_base_and_lifetime(participant):
    c,e,a=participant;control(c,'enable');learn(c);profile=c.get('/api/profile').json()
    s=status(c);control(c,'disable');disabled=status(c)
    assert not disabled['enabled'] and disabled['evidence_count']==s['evidence_count']==1
    assert set(disabled['dimension_counts'].values())=={0} and set(disabled['adjustments'].values())=={0}
    assert disabled['personalized']==disabled['base']
    assert all(v==disabled['revision'] for v in disabled['reset_epochs'].values())
    assert control(c,'disable').json()==disabled
    control(c,'enable');enabled=status(c)
    assert enabled['enabled'] and enabled['evidence_count']==1
    assert control(c,'reset').json()['enabled']
    assert c.get('/api/profile').json()==profile
    assert [v.event_kind for v in events(e)]==['USER_ENABLE','FEEDBACK','USER_DISABLE','USER_ENABLE','USER_RESET']
    assert control(c,'reset',1).status_code==409


@pytest.mark.parametrize('dimension',['green','water','open'])
def test_profile_edits_only_changed_dimension_atomic_and_stale_epoch(participant,dimension):
    c,e,a=participant;control(c,'enable');learn(c);pending=arrived(c);before=status(c)
    assert edit(c,**{dimension+'_pref':.45}).status_code==200
    after=status(c);assert after['revision']==before['revision']+1 and after['evidence_count']==before['evidence_count']
    for d in ('green','water','open'):
        if d==dimension:
            assert after['dimension_counts'][d]==0 and after['adjustments'][d+'_pref']==0
            assert after['reset_epochs'][d]==after['revision']
        else:
            assert after['dimension_counts'][d]==before['dimension_counts'][d]
            assert after['reset_epochs'][d]==before['reset_epochs'][d]
    # A -> B -> A must still exclude the changed dimension of old feedback.
    assert edit(c,**{dimension+'_pref':before['base'][dimension+'_pref']}).status_code==200
    _,result=learn(c,pending)
    assert dimension not in result['decision']['eligible_dimensions']
    assert status(c)['dimension_counts'][dimension]==0
    manual=[v for v in events(e) if v.event_kind=='MANUAL_PROFILE_EDIT']
    assert len(manual)==2 and manual[0].decision_context['eligible_dimensions']==[dimension]


def test_travel_transport_unchanged_saves_do_not_reset(participant):
    c,e,a=participant;control(c,'enable');learn(c);before=status(c)
    assert edit(c).status_code==200
    assert edit(c,max_accept_min=70,transport_mode='public_transport').status_code==200
    assert status(c)==before
    assert len(events(e))==2


@pytest.mark.parametrize('action',['reset','disable_enable'])
def test_old_pending_feedback_cannot_repopulate_reset(participant,action):
    c,e,a=participant;control(c,'enable');id=arrived(c)
    if action=='reset':control(c,'reset')
    else:control(c,'disable');control(c,'enable')
    _,result=learn(c,id)
    assert result['decision']['reason']=='STALE_RESET_EPOCH' and status(c)['evidence_count']==0


def test_profile_stale_update_no_partial_reset(participant):
    c,e,a=participant;control(c,'enable');learn(c)
    p=c.get('/api/profile').json();before=status(c);rev=p.pop('revision')
    assert edit(c,water_pref=.8).status_code==200
    after=status(c)
    assert c.put('/api/profile',headers=bootstrap(c),json={**p,'green_pref':.1,'expected_revision':rev}).status_code==409
    assert status(c)==after and after['reset_epochs']['green']==before['reset_epochs']['green']


def test_processing_failure_feedback_durable_and_retry_atomic(participant):
    c,e,a=participant;control(c,'enable');id=arrived(c);before=status(c)
    def failure(db):
        if any(isinstance(v,PU) for v in db.new):raise OperationalError('synthetic learning failure',None,None)
    event.listen(Session,'before_commit',failure)
    try:
        r=send(c,id,{'environment_match':5,'choose_similar_again':True})
        assert r.status_code==200 and r.json()['personalization_processing']['status']=='pending'
        assert retry(c,id).status_code==503
        assert c.get(endpoint(id)).json()['feedback']['id']==r.json()['id']
        assert status(c)==before
        with Session(e) as db:
            assert db.scalar(select(func.count()).select_from(Feedback))==1
            assert db.scalar(select(func.count()).select_from(PU))==1
        assert read(c,id)['ended_at'] is not None
    finally:event.remove(Session,'before_commit',failure)
    processed=retry(c,id);assert processed.status_code==200
    assert processed.json()['decision']['reason']=='APPLIED'
    after=status(c)
    assert retry(c,id).json()==processed.json() and status(c)==after
    assert send(c,id,{'environment_match':5,'choose_similar_again':True}).json()['personalization_processing']==processed.json()
    assert status(c)==after and len(events(e))==2


def test_profile_edit_reset_rollback_on_audit_failure(participant):
    c,e,a=participant;control(c,'enable');learn(c);p=c.get('/api/profile').json();s=status(c)
    def failure(db):
        if any(isinstance(v,PU) for v in db.new):raise OperationalError('synthetic audit failure',None,None)
    event.listen(Session,'before_commit',failure)
    try:
        r=edit(c,green_pref=.1)
        assert r.status_code==503 and r.json()=={'detail':'profile_unavailable'}
    finally:event.remove(Session,'before_commit',failure)
    assert c.get('/api/profile').json()==p and status(c)==s


@pytest.mark.parametrize('same',[True,False])
def test_concurrent_processing_serialized_no_lost_updates(participant,same):
    c,e,a=participant;control(c,'enable');ids=[arrived(c),arrived(c)]
    # Save once, then deliberately exercise two concurrent retries after pending.
    original=feedback_service.process_feedback
    feedback_service.process_feedback=lambda *args:(_ for _ in ()).throw(RuntimeError('synthetic pending'))
    try:
        for id in ids:send(c,id,{'environment_match':5,'choose_similar_again':True})
    finally:feedback_service.process_feedback=original
    clients=[TestClient(app),TestClient(app)]
    for client in clients:client.cookies.update(c.cookies)
    headers=[bootstrap(client) for client in clients]
    try:
        def attempt(i):return clients[i].post(endpoint(ids[0] if same else ids[i])+'/process',headers=headers[i],json={})
        with ThreadPoolExecutor(2) as pool:results=list(pool.map(attempt,[0,1]))
        assert [r.status_code for r in results]==[200,200]
        assert status(c)['evidence_count']==(1 if same else 2)
        assert len(events(e))==(2 if same else 3)
        if same:assert results[0].json()==results[1].json()
    finally:
        for client in clients:client.close()


def test_concurrent_control_one_revision_winner(participant):
    c,e,a=participant;clients=[TestClient(app),TestClient(app)]
    for client in clients:client.cookies.update(c.cookies)
    headers=[bootstrap(client) for client in clients]
    try:
        def attempt(i):return clients[i].post('/api/personalization/enable',headers=headers[i],json={'expected_revision':1}).status_code
        with ThreadPoolExecutor(2) as pool:results=list(pool.map(attempt,[0,1]))
        assert sorted(results)==[200,409] and len(events(e))==1
    finally:
        for client in clients:client.close()


@pytest.mark.parametrize('same',[True,False])
def test_concurrent_feedback_submission_processes_once(participant,same):
    c,e,a=participant;control(c,'enable');ids=[arrived(c),arrived(c)]
    clients=[TestClient(app),TestClient(app)]
    for client in clients:client.cookies.update(c.cookies)
    headers=[bootstrap(client) for client in clients]
    try:
        def attempt(i):return clients[i].post(endpoint(ids[0] if same else ids[i]),headers=headers[i],
            json={'environment_match':5,'choose_similar_again':True})
        with ThreadPoolExecutor(2) as pool:results=list(pool.map(attempt,[0,1]))
        assert [r.status_code for r in results]==[200,200]
        assert all(r.json()['personalization_processing']['status']=='processed' for r in results)
        expected=1 if same else 2
        assert status(c)['evidence_count']==expected and len(events(e))==expected+1
        with Session(e) as db:assert db.scalar(select(func.count()).select_from(Feedback))==expected
        if same:assert results[0].json()==results[1].json()
    finally:
        for client in clients:client.close()


@pytest.mark.parametrize('field,value',[('personalization_rule',None),('personalization_revision',None),
    ('reset_epochs',{'green':999,'water':1,'open':1}),('learned_adjustments',dict(green_pref=.3,water_pref=0,open_pref=0)),
    ('request',dict(green_pref=.9,water_pref=.6,open_pref=.65)),('raw_text','forbidden')])
def test_closed_v2_corrupt_provenance_rejected(participant,field,value):
    c,e,a=participant;id=create(c).json()['experience_id']
    with Session(e) as db:
        row=db.get(Experience,id);row.profile_snapshot={**row.profile_snapshot,field:value};db.commit()
    r=c.get('/api/experiences/'+id)
    assert r.status_code==503 and r.json()=={'detail':'experience_unavailable'}


def test_disable_immediate_application_stops_and_no_replay(participant):
    c,e,a=participant;control(c,'enable');learn(c);old=arrived(c)
    control(c,'disable')
    made=create(c).json();p=made['profile_context']
    assert not p['personalization_enabled'] and p['request']==p['base']
    assert set(p['learned_adjustments'].values())=={0}
    _,result=learn(c,old)
    assert result['decision']['reason']=='PERSONALIZATION_DISABLED'
    control(c,'enable');before=status(c)
    assert retry(c,old).json()==result and status(c)==before


def test_control_failure_no_partial_state_or_audit(participant):
    c,e,a=participant;control(c,'enable');learn(c);before=status(c)
    def failure(db):
        if any(isinstance(v,PU) for v in db.new):raise OperationalError('synthetic control failure',None,None)
    event.listen(Session,'before_commit',failure)
    try:
        r=control(c,'reset')
        assert r.status_code==503 and r.json()=={'detail':'personalization_unavailable'}
    finally:event.remove(Session,'before_commit',failure)
    assert status(c)==before and len(events(e))==2


def test_new_storage_and_logs_exclude_sensitive_payloads(participant,caplog):
    from healingpath.personalization_rules import Decision
    c,e,a=participant;control(c,'enable');id,_=learn(c)
    forbidden={'emotion_text','latitude','longitude','encoded_polyline','coordinates','password','session_token','invitation_token'}
    assert forbidden.isdisjoint(PS.__table__.columns.keys()) and forbidden.isdisjoint(PU.__table__.columns.keys())
    for row in events(e):
        Statistics.model_validate(row.before_snapshot);Statistics.model_validate(row.after_snapshot)
        Decision.model_validate(row.decision_context)
        assert forbidden.isdisjoint(row.before_snapshot) and forbidden.isdisjoint(row.after_snapshot)
        assert forbidden.isdisjoint(row.decision_context)
    assert not any(v in caplog.text for v in ('X-CSRF-Token',PASSWORD))


def test_unknown_historical_artifact_no_substitution(participant):
    c,e,a=participant;control(c,'enable');id=arrived(c)
    with Session(e) as db:
        row=db.get(Experience,id);row.versions={**row.versions,'ordered_dataset':'sha256:unavailable'};db.commit()
    _,result=learn(c,id)
    assert result['decision']['reason']=='HISTORICAL_DATASET_UNAVAILABLE'
    assert result['decision']['features'] is None and status(c)['evidence_count']==0


def test_v1_history_reader_and_feedback_excluded(participant):
    c,e,a=participant;id=arrived(c)
    # A genuine closed v1 shape; no fields silently added to the historical data.
    with Session(e) as db:
        row=db.get(Experience,id)
        fields={'base','request','effective','max_accept_min','transport_mode','profile_revision'}
        row.profile_snapshot={**{k:v for k,v in row.profile_snapshot.items() if k in fields},'personalization_revision':None}
        row.versions={**{k:v for k,v in row.versions.items() if k!='recommendation_contract'},'snapshot_schema':'experience-v1','personalization_rule':None};db.commit()
    assert read(c,id)['versions']['snapshot_schema']=='experience-v1'
    control(c,'enable');_,result=learn(c,id)
    assert result['decision']['reason']=='INCOMPATIBLE_EXPERIENCE_VERSION' and status(c)['evidence_count']==0
    assert c.get('/api/experiences').json()['experiences'][0]['versions']['snapshot_schema']=='experience-v1'


def test_arrival_required_and_no_replay(participant):
    c,e,a=participant;control(c,'enable');id=create(c).json()['experience_id'];select_first(c,id)
    r=send(c,id,{'overall_satisfaction':5})
    assert r.json()['personalization_processing']['decision']['reason']=='ARRIVAL_NOT_CONFIRMED'
    assert status(c)['evidence_count']==0


def test_api_auth_csrf_ownership_expiry_cascade(participant):
    c,e,a=participant;control(c,'enable');id,_=learn(c);own=status(c)
    other=TestClient(app)
    try:
        assert other.get('/api/personalization').status_code==401
        assert other.post('/api/personalization/enable',headers=bootstrap(other),json={'expected_revision':1}).status_code==401
        register(other,e)
        assert retry(other,id).status_code==404 and status(other)['base']!=own['base']
        assert control(other,'enable').status_code==200 and status(c)==own
        assert c.post('/api/personalization/reset',json={'expected_revision':own['revision']}).status_code==403
        assert c.post('/api/personalization/reset',headers={**bootstrap(c),'Origin':'https://invalid.test'},json={'expected_revision':own['revision']}).status_code==403
        assert c.post(endpoint(id)+'/process',json={}).status_code==403
        assert c.request('DELETE','/api/auth/me',headers=bootstrap(c),json={'password':PASSWORD}).status_code==200
        with Session(e) as db:
            assert db.scalar(select(func.count()).select_from(Feedback))==0
            assert db.scalar(select(func.count()).select_from(PU))==1  # Other user's enable only.
            assert db.scalar(select(func.count()).select_from(PS))==1
        with Session(e) as db:
            for row in db.scalars(select(AuthSession)):row.expires_at=now()-timedelta(seconds=1)
            db.commit()
        assert other.get('/api/personalization').status_code==401
        assert control(other,'reset',2).status_code==401
    finally:other.close()


@pytest.mark.parametrize('body',[{}, {'expected_revision':0},{'expected_revision':True},{'expected_revision':'1'},
    {'expected_revision':1,'user_id':'foreign'},{'expected_revision':1,'green_pref':.8}])
def test_closed_control_validation(participant,body):
    c,e,a=participant
    assert c.post('/api/personalization/enable',headers=bootstrap(c),json=body).status_code==422
    assert status(c)['revision']==1


def test_demo_has_no_database_or_personalization_calls(participant):
    c,e,a=participant
    def no_db():raise AssertionError('demo accessed DB')
    previous=app.dependency_overrides[get_db];app.dependency_overrides[get_db]=no_db
    try:
        body=dict(state=STATE,profile=dict(green_pref=.7,water_pref=.6,open_pref=.5),max_accept_min=60)
        first=c.post('/api/recommendations',json=body);second=c.post('/api/recommendations',json=body)
        assert first.status_code==200 and first.json()==second.json()
    finally:app.dependency_overrides[get_db]=previous
    assert events(e)==[]


def test_no_db_transaction_during_analysis_and_consistent_profile_snapshot(participant):
    c,e,a=participant;control(c,'enable');before=status(c)
    other=TestClient(app);other.cookies.update(c.cookies)
    class Updates(Analyzer):
        async def analyze(self,text):
            # A separate writer can edit and reset while the provider is waiting.
            # The in-flight experience retains its single consistent earlier read.
            assert edit(other,green_pref=.45).status_code==200
            return await super().analyze(text)
    app.dependency_overrides[get_text_analyzer]=Updates
    try:result=create(c,emotion_text='synthetic transaction check')
    finally:other.close()
    assert result.status_code==200,result.text
    p=read(c,result.json()['experience_id'])['profile_snapshot']
    assert p['base']==before['base'] and p['personalization_revision']==before['revision'] and p['profile_revision']==1
    assert p['reset_epochs']==before['reset_epochs'] and status(c)['base']['green_pref']==.45


def test_database_constraints_and_audit_uniqueness(participant):
    c,e,a=participant;control(c,'enable');id,_=learn(c)
    with Session(e) as db:
        row=db.scalar(select(PS))
        for column,value in [('green_count',-1),('green_sum_units',999),('green_sum_units',1.5),('green_epoch',999),('revision',0),('rule_version','unknown')]:
            setattr(row,column,value)
            with pytest.raises(IntegrityError):db.commit()
            db.rollback()
        audit=db.scalar(select(PU).where(PU.source_feedback_id.is_not(None)))
        values={k:getattr(audit,k) for k in ('user_id','source_feedback_id','rule_version','event_kind','before_revision','after_revision','before_snapshot','after_snapshot','decision_context')}
        db.add(PU(**values))
        with pytest.raises(IntegrityError):db.commit()
        db.rollback()


def test_existing_database_upgrade_preserves_feedback_and_downgrade(tmp_path,monkeypatch):
    url='sqlite:///'+str(tmp_path/'upgrade.db');monkeypatch.setenv('HEALINGPATH_DATABASE_URL',url)
    cfg=Config('alembic.ini');command.upgrade(cfg,'8b62f0a41d93');e=make_engine(url)
    with e.begin() as db:
        db.execute(text("INSERT INTO users VALUES ('synthetic','p-test','test-hash',CURRENT_TIMESTAMP,'test',CURRENT_TIMESTAMP)"))
        db.execute(text("INSERT INTO experience_sessions (id,user_id,client_request_id,created_at,state_snapshot,profile_snapshot,analysis_snapshot,versions,top6_snapshot,journey_practicality) VALUES ('synthetic-experience','synthetic','synthetic-request',CURRENT_TIMESTAMP,'{}','{}','{}','{}','[]','unknown')"))
        db.execute(text("INSERT INTO feedback (id,experience_id,created_at,questionnaire_version,overall_satisfaction) VALUES ('synthetic-feedback','synthetic-experience',CURRENT_TIMESTAMP,'experience-feedback-v1',4)"))
    command.upgrade(cfg,'head')
    with e.connect() as db:
        assert db.scalar(text('SELECT version_num FROM alembic_version'))=='a18e6b42c901'
        assert db.scalar(text('SELECT count(*) FROM feedback'))==1
        assert db.scalar(text('SELECT count(*) FROM personalization_state'))==0
        assert db.scalar(text('SELECT count(*) FROM personalization_updates'))==0
    command.downgrade(cfg,'8b62f0a41d93')
    with e.connect() as db:
        assert 'personalization_state' not in inspect(db).get_table_names()
        assert db.scalar(text('SELECT count(*) FROM feedback'))==1
    command.upgrade(cfg,'head');e.dispose()
