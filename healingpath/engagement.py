"""Explicit engagement preferences only; never alters experiences or learning."""
from typing import Literal,Annotated
from fastapi import APIRouter,Request,Response,HTTPException
from pydantic import Field,StrictInt,ValidationError,model_validator
from sqlalchemy import select,update
from sqlalchemy.exc import SQLAlchemyError
from .auth import Closed,DB,current,csrf,fail
from .db_models import User,EngagementState,Experience,Feedback,now

POLICY='user-directed-engagement-v1'
Stage=Literal['discover','explore','expand']
class State(Closed):
 enabled: bool=False
 stage: Stage='discover'
 revision: Annotated[StrictInt,Field(ge=1)]=1
 policy_version: Literal['user-directed-engagement-v1']=POLICY

def checked(row):
 state=State.model_validate({k:getattr(row,k) for k in State.model_fields}) if row else State()
 if row and (not state.enabled and state.stage!='discover' or state.enabled and row.decided_at is None):raise ValueError('state')
 return state

def invitation(db,identity,row,state):
 if not state.enabled or state.stage=='expand':return None,0
 from .experiences import validated,VERSIONS,CAPABILITIES
 rows=db.execute(select(Experience,Feedback).join(Feedback,Feedback.experience_id==Experience.id).where(
  Experience.user_id==identity,Experience.created_at>=row.decided_at,Experience.ended_at.is_not(None),
  Experience.arrival_confirmed.is_(True),Experience.readiness_mode=='continue',Experience.activity_family.is_not(None),
  Feedback.overall_satisfaction>=4,Feedback.activity_usefulness>=4,Feedback.journey_burden_perception>=4
 ).order_by(Experience.created_at.desc(),Experience.id.desc()).limit(20)).all()
 count=0
 for experience,feedback in rows:
  try:
   snap=validated(experience)
   compatible=snap.versions.snapshot_schema=='experience-v3' and snap.versions.activity_policy==VERSIONS['activity_policy']
   if not compatible:continue
   selected=next((v for v in snap.top6_snapshot if v.spot_id==experience.selected_spot_id and v.final_score>0 and v.model_dump()==experience.selected_result),None)
   if not compatible or selected is None or experience.activity_family not in CAPABILITIES.get(selected.spot_id,set()):continue
   if experience.activity_duration_min not in (5,15,30) or experience.activity_duration_min!=experience.requested_duration_min:continue
  except (ValidationError,HTTPException,ValueError,TypeError):
   # Corrupt/incompatible records cannot become evidence. No repair or backfill.
   continue
  count+=1
  if count==2:break
 target='explore' if state.stage=='discover' else 'expand'
 return (dict(target_stage=target,reason='SELF_REPORTED_EXPERIENCES',qualifying_self_reports=count) if count==2 else None),count

def project(db,identity,row):
 state=checked(row);offer,count=invitation(db,identity,row,state)
 return dict(**state.model_dump(),decided_at=row.decided_at if row else None,invitation=offer,qualifying_self_reports=count)

class Control(Closed):
 expected_revision: Annotated[StrictInt,Field(ge=1)]
 action: Literal['enable','disable','reset','choose','accept','decline']
 stage: Stage | None=None
 @model_validator(mode='after')
 def choice(self):
  if (self.action=='choose')!=(self.stage is not None):raise ValueError('stage_for_choice_only')
  return self

router=APIRouter(prefix='/api/engagement')
@router.get('')
def read(request:Request,response:Response,db:DB):
 identity=current(request,db,True).user_id
 if request.query_params:fail(422,'invalid_query')
 try:value=project(db,identity,db.get(EngagementState,identity))
 except (SQLAlchemyError,ValidationError,ValueError):db.rollback();fail(503,'engagement_unavailable')
 response.headers['Cache-Control']='no-store';return value

@router.put('')
def control(body:Control,request:Request,response:Response,db:DB):
 identity=csrf(request,db,True).user_id
 try:
  # Independent SQLite write reservation, never initializes personalization state.
  if db.execute(update(User).where(User.id==identity).values(id=User.id)).rowcount!=1:fail(401,'authentication_required')
  row=db.get(EngagementState,identity,populate_existing=True);before=checked(row)
  if before.revision!=body.expected_revision:db.rollback();fail(409,'revision_conflict')
  action=body.action;enabled=before.enabled;stage=before.stage
  if action in ('choose','accept','decline') and not enabled:db.rollback();fail(409,'engagement_disabled')
  if action=='enable':enabled=True;stage=before.stage if before.enabled else 'discover'
  elif action=='disable':enabled=False;stage='discover'
  elif action=='reset':stage='discover'
  elif action=='choose':stage=body.stage
  else:
   offer,_=invitation(db,identity,row,before)
   if offer is None:db.rollback();fail(409,'invitation_unavailable')
   if action=='accept':stage=offer['target_stage']
  changed=(enabled,stage)!=(before.enabled,before.stage) or action in ('reset','decline')
  if changed:
   if row is None:row=EngagementState(user_id=identity);db.add(row)
   row.enabled=enabled;row.stage=stage;row.revision=before.revision+1;row.policy_version=POLICY;row.decided_at=now()
   db.flush()
  db.commit();response.headers['Cache-Control']='no-store';return project(db,identity,row)
 except (SQLAlchemyError,ValidationError,ValueError):db.rollback();fail(503,'engagement_unavailable')
