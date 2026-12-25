"""Isolated user decisions and cautious self-report invitations, never fitness."""
from uuid import uuid4
import pytest
from sqlalchemy import select,func,inspect
from sqlalchemy.orm import Session
from alembic import command
from alembic.config import Config
from test_auth import setup,register,bootstrap,PASSWORD
from test_experiences import participant,create,read,patch,select_first
from test_feedback import send
from healingpath.db_models import EngagementState,PersonalizationState,PersonalizationUpdate,Experience,Feedback
from healingpath.engagement import POLICY

def state(c):
 r=c.get('/api/engagement');assert r.status_code==200,r.text;assert r.headers['cache-control']=='no-store';return r.json()
def decide(c,action,stage=None,revision=None):
 body=dict(action=action,expected_revision=state(c)['revision'] if revision is None else revision)
 if stage is not None:body['stage']=stage
 return c.put('/api/engagement',headers=bootstrap(c),json=body)
def experience(c,arrived=True,activity=True,readiness='continue',**feedback):
 made=create(c).json();id=made['experience_id'];spot=select_first(c,id)
 from healingpath.experiences import CAPABILITIES
 family=next(iter(CAPABILITIES[spot])) if activity else None
 r=patch(c,id,dict(spot_id=spot,arrival_confirmed=arrived,readiness_mode=readiness,
  requested_duration_min=5,activity_duration_min=5 if family else None,activity_family=family));assert r.status_code==200,r.text
 r=send(c,id,dict(overall_satisfaction=5,**feedback));assert r.status_code==200,r.text
 return id
def qualifying(c,**changes):return experience(c,**{'activity_usefulness':5,'journey_burden_perception':5,**changes})

def test_default_off_no_backfill_and_owned_lifecycle(participant):
 c,e,a=participant;s=state(c);assert not s['enabled'] and s['stage']=='discover' and s['revision']==1 and s['policy_version']==POLICY
 with Session(e) as db:assert db.scalar(select(func.count()).select_from(EngagementState))==0
 assert decide(c,'choose','expand').status_code==409
 s=decide(c,'enable').json();assert s['enabled'] and s['stage']=='discover';assert decide(c,'enable').json()==s
 assert decide(c,'choose','expand').json()['stage']=='expand'
 assert decide(c,'choose','discover').json()['stage']=='discover'
 assert decide(c,'reset').json()['stage']=='discover'
 s=decide(c,'disable').json();assert not s['enabled'] and s['stage']=='discover'
 assert decide(c,'disable').json()==s
 assert state(c)['invitation'] is None

@pytest.mark.parametrize('body',[
 {'action':'choose','stage':'hiker','expected_revision':1},
 {'action':'choose','stage':1,'expected_revision':1},
 {'action':'choose','expected_revision':1},
 {'action':'enable','stage':'expand','expected_revision':1},
 {'action':'enable','expected_revision':True},
 {'action':'enable','expected_revision':0},
 {'action':'enable','expected_revision':1,'user_id':'someone-else'},
 {'action':'enable','expected_revision':1,'completed':True},
])
def test_closed_validation(participant,body):
 c,e,a=participant;assert c.put('/api/engagement',headers=bootstrap(c),json=body).status_code==422;assert not state(c)['enabled']

def test_csrf_ownership_expiry_and_replay(participant):
 c,e,a=participant
 assert c.put('/api/engagement',json=dict(action='enable',expected_revision=1)).status_code==403
 assert c.put('/api/engagement',headers={**bootstrap(c),'Origin':'https://untrusted.invalid'},json=dict(action='enable',expected_revision=1)).status_code==403
 assert c.get('/api/engagement?user_id=other').status_code==422
 first=decide(c,'enable').json();r=decide(c,'choose','explore',first['revision']);assert r.status_code==200
 assert decide(c,'choose','expand',first['revision']).status_code==409
 assert state(c)['stage']=='explore'
 username=register(c,e).json()['participant_username'];assert state(c)['enabled'] is False
 assert decide(c,'accept').status_code==409
 with Session(e) as db:assert db.scalar(select(func.count()).select_from(EngagementState))==1
 assert c.post('/api/auth/logout',headers=bootstrap(c)).status_code==200
 assert c.get('/api/engagement').status_code==401

def test_invitation_only_after_two_qualifying_self_reports_no_auto_promotion(participant):
 c,e,a=participant;decide(c,'enable');qualifying(c);assert state(c)['invitation'] is None
 id=qualifying(c);past=read(c,id);s=state(c)
 assert s['stage']=='discover' and s['invitation']['target_stage']=='explore' and s['qualifying_self_reports']==2
 for _ in range(3):assert state(c)==s
 accepted=decide(c,'accept').json();assert accepted['stage']=='explore' and accepted['invitation'] is None
 assert read(c,id)==past
 assert decide(c,'accept').status_code==409
 qualifying(c);qualifying(c);assert state(c)['invitation']['target_stage']=='expand'
 decline=decide(c,'decline').json();assert decline['stage']=='explore' and decline['invitation'] is None
 assert decide(c,'decline',revision=s['revision']).status_code==409

def test_old_previews_arrival_only_and_high_environment_feedback_do_not_qualify(participant):
 c,e,a=participant;qualifying(c);qualifying(c);decide(c,'enable');assert state(c)['qualifying_self_reports']==0
 experience(c,activity=False,environment_match=5,journey_burden_perception=5)
 create(c);create(c);assert state(c)['invitation'] is None
 qualifying(c,journey_burden_perception=1);qualifying(c,activity_usefulness=3)
 assert state(c)['qualifying_self_reports']==0
 decide(c,'reset');assert state(c)['invitation'] is None

def test_disabled_suppresses_evidence_and_account_delete_cascades(participant):
 c,e,a=participant;decide(c,'enable');qualifying(c);qualifying(c);decide(c,'disable')
 assert state(c)['invitation'] is None and state(c)['qualifying_self_reports']==0
 decide(c,'enable');assert state(c)['invitation'] is None
 assert c.request('DELETE','/api/auth/me',headers=bootstrap(c),json={'password':PASSWORD}).status_code==200
 with Session(e) as db:assert db.scalar(select(func.count()).select_from(EngagementState))==0

def test_scores_profile_learning_feedback_snapshots_unchanged(participant):
 c,e,a=participant;profile=c.get('/api/profile').json();before=create(c).json();past=read(c,before['experience_id'])
 decide(c,'enable');decide(c,'choose','expand');after=create(c).json()
 for key in ['recommendations','explanation','analysis','profile_context','recommendation_contract','status']:assert before[key]==after[key]
 assert c.get('/api/profile').json()==profile and read(c,before['experience_id'])==past
 assert past['versions']['snapshot_schema']=='experience-v3' and 'engagement' not in repr(past)
 with Session(e) as db:
  assert db.scalar(select(func.count()).select_from(PersonalizationState))==0
  assert db.scalar(select(func.count()).select_from(PersonalizationUpdate))==0
  assert db.scalar(select(func.count()).select_from(Feedback))==0

def test_migration_roundtrip_keeps_existing_schema_and_default(participant):
 c,e,a=participant;id=create(c).json()['experience_id'];past=read(c,id);profile=c.get('/api/profile').json()
 assert 'engagement_state' in inspect(e).get_table_names()
 command.downgrade(Config('alembic.ini'),'9d74c2e61a05');assert 'engagement_state' not in inspect(e).get_table_names()
 assert read(c,id)==past and c.get('/api/profile').json()==profile
 command.upgrade(Config('alembic.ini'),'head');assert not state(c)['enabled']

def test_concurrent_revision_and_transaction_retry(participant):
 from concurrent.futures import ThreadPoolExecutor
 from sqlalchemy import event
 from sqlalchemy.exc import OperationalError
 c,e,a=participant;s=decide(c,'enable').json();headers=bootstrap(c)
 def change(stage):return c.put('/api/engagement',headers=headers,json=dict(action='choose',stage=stage,expected_revision=s['revision']))
 with ThreadPoolExecutor(max_workers=2) as pool:results=list(pool.map(change,['explore','expand']))
 assert sorted(r.status_code for r in results)==[200,409]
 before=state(c);headers=bootstrap(c)
 def fail_commit(connection):raise OperationalError('synthetic transaction failure',{},Exception())
 event.listen(e,'commit',fail_commit)
 try:assert c.put('/api/engagement',headers=headers,json=dict(action='reset',expected_revision=before['revision'])).status_code==503
 finally:event.remove(e,'commit',fail_commit)
 assert state(c)==before
 assert decide(c,'reset',revision=before['revision']).status_code==200
