"""Immutable feedback commits first; optional aggregate learning commits separately."""
from typing import Annotated
from uuid import UUID
from fastapi import APIRouter,Request,Response
from pydantic import BaseModel,ConfigDict,Field,StrictInt,StrictBool,model_validator
from sqlalchemy import select,update,func
from .auth import DB,current,csrf,fail
from .db_models import Feedback,Experience,now
from .experiences import owned,commit
from .personalization import processing_status,process_feedback
from .personalization_rules import RULE

VERSION='experience-feedback-v1'
Rating=Annotated[StrictInt,Field(ge=1,le=5)]
class FeedbackInput(BaseModel):
    model_config=ConfigDict(extra='forbid')
    recommendation_suitability: Rating | None = None
    environment_match: Rating | None = None
    journey_burden_perception: Rating | None = None
    activity_usefulness: Rating | None = None
    overall_satisfaction: Rating | None = None
    choose_similar_again: StrictBool | None = None

    @model_validator(mode='after')
    def nonempty(self):
        if all(v is None for v in self.model_dump().values()):raise ValueError('empty_feedback')
        return self

def applicability(row):
    arrived=row.arrival_confirmed is True
    return dict(recommendation_suitability=True,overall_satisfaction=True,
        environment_match=arrived,choose_similar_again=arrived,
        journey_burden_perception=arrived or row.journey_practicality!='unknown',
        activity_usefulness=arrived and row.activity_family is not None)

def canonical(row,db,processing=True):
    if row is None:return None
    values=FeedbackInput.model_validate({k:getattr(row,k) for k in FeedbackInput.model_fields}).model_dump()
    return dict(id=row.id,experience_id=row.experience_id,created_at=row.created_at,questionnaire_version=row.questionnaire_version,
        **values,personalization_processing=processing_status(db,row.id) if processing else dict(status='pending',rule_version=RULE))


def finish(db,identity,feedback):
    # Copy the durable canonical feedback before a separate learning transaction.
    saved=canonical(feedback,db,False);feedback_id=feedback.id
    db.rollback()
    try:saved['personalization_processing']=process_feedback(db,identity,feedback_id)
    except Exception:
        db.rollback();saved['personalization_processing']=dict(status='pending',rule_version=RULE)
    return saved

router=APIRouter(prefix='/api/experiences')
@router.get('/{experience_id}/feedback')
def read(experience_id:UUID,request:Request,response:Response,db:DB):
    row=owned(db,current(request,db,True).user_id,experience_id)
    feedback=db.scalar(select(Feedback).where(Feedback.experience_id==row.id))
    response.headers['Cache-Control']='no-store'
    return dict(feedback=canonical(feedback,db),applicability=applicability(row),selected=bool(row.selected_spot_id))

@router.post('/{experience_id}/feedback')
def submit(experience_id:UUID,body:FeedbackInput,request:Request,response:Response,db:DB):
    identity=csrf(request,db,True).user_id
    row=owned(db,identity,experience_id)
    # Acquire SQLite's write lock before reading feedback/context. This also freezes
    # an open selection, atomically with insertion. Invalid requests roll back.
    db.execute(update(Experience).where(Experience.id==row.id,Experience.user_id==identity).values(
        ended_at=func.coalesce(Experience.ended_at,now()),end_reason=func.coalesce(Experience.end_reason,'reflection')))
    db.refresh(row)
    existing=db.scalar(select(Feedback).where(Feedback.experience_id==row.id))
    values=body.model_dump()
    if existing:
        if any(getattr(existing,k)!=v for k,v in values.items()):fail(409,'feedback_locked')
        commit(db);response.headers['Cache-Control']='no-store';return finish(db,identity,existing)
    if not row.selected_spot_id:fail(409,'selection_required')
    allowed=applicability(row)
    if any(v is not None and not allowed[k] for k,v in values.items()):fail(422,'feedback_not_applicable')
    feedback=Feedback(experience_id=row.id,questionnaire_version=VERSION,**values)
    db.add(feedback);commit(db);response.headers['Cache-Control']='no-store'
    return finish(db,identity,feedback)
