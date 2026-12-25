"""Synthetic feedback only; no participant data or live providers."""
from concurrent.futures import ThreadPoolExecutor
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select,func,delete,text
from sqlalchemy.orm import Session
from alembic import command
from alembic.config import Config
from test_experiences import participant,create,patch,read,select_first
from test_auth import setup,bootstrap,register,PASSWORD
from healingpath.api import app
from healingpath.db_models import Feedback,Experience

def endpoint(id):return '/api/experiences/'+id+'/feedback'
def send(c,id,body):return c.post(endpoint(id),headers=bootstrap(c),json=body)
def selected(c):
    id=create(c).json()['experience_id'];select_first(c,id);return id

def test_partial_retry_immutable_and_cascade(participant):
    c,e,a=participant;id=selected(c);before=read(c,id)
    r=send(c,id,{'recommendation_suitability':4,'choose_similar_again':None})
    assert r.status_code==200,r.text
    assert r.json()['questionnaire_version']=='experience-feedback-v1' and r.headers['cache-control']=='no-store'
    assert send(c,id,{'recommendation_suitability':4}).json()==r.json()
    assert send(c,id,{'recommendation_suitability':3}).status_code==409
    after=read(c,id);assert after['end_reason']=='reflection'
    for key in ('state_snapshot','profile_snapshot','analysis_snapshot','versions','top6_snapshot'):assert after[key]==before[key]
    assert c.get(endpoint(id)).json()['feedback']==r.json()
    assert c.put(endpoint(id),json={}).status_code==405
    assert c.request('DELETE','/api/auth/me',headers=bootstrap(c),json={'password':PASSWORD}).status_code==200
    with Session(e) as db:assert db.scalar(select(func.count()).select_from(Feedback))==0

@pytest.mark.parametrize('body',[{}, {'overall_satisfaction':None},{'overall_satisfaction':0},{'overall_satisfaction':6},{'overall_satisfaction':-1},{'overall_satisfaction':1.5},{'overall_satisfaction':'4'},{'overall_satisfaction':True},{'choose_similar_again':1},{'choose_similar_again':'true'},{'comment':'private'},{'user_id':'x'},{'spot_id':'x'},{'questionnaire_version':'x'},{'green_pref':.9}])
def test_validation(participant,body):
    c,e,a=participant;id=selected(c)
    assert send(c,id,body).status_code==422
    assert c.get(endpoint(id)).json()['feedback'] is None

@pytest.mark.parametrize('field',['environment_match','journey_burden_perception','activity_usefulness','choose_similar_again'])
def test_not_applicable_without_context(participant,field):
    c,e,a=participant;id=selected(c)
    assert send(c,id,{field:True if field=='choose_similar_again' else 4}).status_code==422
    assert read(c,id)['ended_at'] is None

def test_full_context_and_stop_reason(participant):
    from healingpath.experiences import CAPABILITIES
    c,e,a=participant;id=selected(c);spot=read(c,id)['selected_spot_id'];family=next(iter(CAPABILITIES[spot]))
    assert patch(c,id,dict(spot_id=spot,arrival_confirmed=True,readiness_mode='continue',requested_duration_min=15,activity_duration_min=15,activity_family=family)).status_code==200
    patch(c,id,{'end_reason':'stop_for_today'})
    values=dict(recommendation_suitability=4,environment_match=5,journey_burden_perception=1,activity_usefulness=3,overall_satisfaction=4,choose_similar_again=False)
    profile=c.get('/api/profile').json()
    assert send(c,id,values).status_code==200
    assert c.get('/api/profile').json()==profile
    assert read(c,id)['end_reason']=='stop_for_today'
    with Session(e) as db:
        row=db.scalar(select(Feedback));assert row.choose_similar_again is False
        assert not any(k in vars(row) for k in ('latitude','longitude','emotion_text','encoded_polyline','spot_id'))
        db.execute(delete(Experience).where(Experience.id==id));db.commit()
        assert db.scalar(select(func.count()).select_from(Feedback))==0

def test_owner_csrf_and_no_selection(participant):
    c,e,a=participant;id=selected(c);other=TestClient(app)
    try:
        assert other.get(endpoint(id)).status_code==401
        register(other,e)
        assert other.get(endpoint(id)).status_code==404
        assert send(other,id,{'overall_satisfaction':4}).status_code==404
        assert c.post(endpoint(id),json={'overall_satisfaction':4}).status_code==403
        assert c.post(endpoint(id),headers={**bootstrap(c),'Origin':'https://invalid.test'},json={'overall_satisfaction':4}).status_code==403
        empty=create(c).json()['experience_id'];assert send(c,empty,{'overall_satisfaction':4}).status_code==409
    finally:other.close()

def test_concurrent_feedback_has_one_record(participant):
    c,e,a=participant;id=selected(c);clients=[TestClient(app),TestClient(app)]
    for client in clients:client.cookies.update(c.cookies)
    headers=[bootstrap(client) for client in clients]
    try:
        def attempt(i):return clients[i].post(endpoint(id),headers=headers[i],json={'overall_satisfaction':4})
        with ThreadPoolExecutor(2) as pool:responses=list(pool.map(attempt,[0,1]))
        assert [r.status_code for r in responses]==[200,200] and responses[0].json()==responses[1].json()
        with Session(e) as db:assert db.scalar(select(func.count()).select_from(Feedback))==1
    finally:
        for client in clients:client.close()

def test_upgrade_phase45e(tmp_path,monkeypatch):
    from healingpath.database import make_engine
    url='sqlite:///'+str(tmp_path/'upgrade.db');monkeypatch.setenv('HEALINGPATH_DATABASE_URL',url)
    cfg=Config('alembic.ini');command.upgrade(cfg,'7c31e5a90b42');e=make_engine(url)
    with e.begin() as db:db.execute(text("INSERT INTO users VALUES ('synthetic','p-test','test-hash',CURRENT_TIMESTAMP,'test',CURRENT_TIMESTAMP)"))
    command.upgrade(cfg,'head')
    with e.connect() as db:
        assert db.scalar(text('SELECT count(*) FROM users'))==1
        assert db.scalar(text('SELECT count(*) FROM feedback'))==0
    e.dispose()

def test_database_constraints(participant):
    from sqlalchemy.exc import IntegrityError
    c,e,a=participant;id=selected(c);send(c,id,{'overall_satisfaction':4})
    with Session(e) as db:
        for values in [dict(experience_id=id,overall_satisfaction=4),dict(experience_id='missing',overall_satisfaction=4)]:
            db.add(Feedback(questionnaire_version='experience-feedback-v1',**values))
            with pytest.raises(IntegrityError):db.commit()
            db.rollback()

def test_commit_failure_rolls_back_feedback_and_end(participant,monkeypatch):
    from sqlalchemy import event
    from sqlalchemy.exc import OperationalError
    c,e,a=participant;id=selected(c)
    def failure(db):
        if any(isinstance(v,Feedback) for v in db.new):raise OperationalError('synthetic failure',None,None)
    event.listen(Session,'before_commit',failure)
    try:
        assert send(c,id,{'overall_satisfaction':4}).status_code==503
        assert read(c,id)['ended_at'] is None
        assert c.get(endpoint(id)).json()['feedback'] is None
    finally:event.remove(Session,'before_commit',failure)
