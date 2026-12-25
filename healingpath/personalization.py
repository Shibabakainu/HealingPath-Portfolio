"""Owned aggregate learning. Short SQLite write transactions serialize user changes.

Feedback persistence precedes this processor; processing never inserts Feedback.
No external provider calls or unbounded participant content enter this module.
"""
from uuid import UUID
from fastapi import APIRouter, Request, Response
from pydantic import ValidationError
from sqlalchemy import select, update
from sqlalchemy.exc import SQLAlchemyError
from .auth import DB, Closed, csrf, current, fail, safe_profile
from .db_models import User, Profile, Experience, Feedback, PersonalizationState, PersonalizationUpdate, now
from .personalization_rules import (RULE, DIMENSIONS, Positive, Statistics, Decision,
    adjustments, personalized, aggregate)
from .dataset_artifacts import historical_features


def statistics(row):
    if row is None:return Statistics()
    return Statistics.model_validate({k:getattr(row,k) for k in Statistics.model_fields})


def lock_state(db, identity):
    # This no-op write acquires SQLite's database write reservation before any
    # aggregate/profile reads, including lazy initialization on existing accounts.
    result=db.execute(update(User).where(User.id==identity).values(id=User.id))
    if result.rowcount!=1:fail(401,'authentication_required')
    row=db.get(PersonalizationState,identity,populate_existing=True)
    if row is None:
        row=PersonalizationState(user_id=identity);db.add(row);db.flush()
    try:statistics(row)  # Fail closed on damaged aggregate state.
    except ValidationError:fail(503,'personalization_unavailable')
    return row


def profile_state(db, identity):
    # One SQL statement: canonical profile and aggregate cannot straddle a writer.
    pair=db.execute(select(Profile,PersonalizationState).outerjoin(PersonalizationState,
        Profile.user_id==PersonalizationState.user_id).where(Profile.user_id==identity)
        .execution_options(populate_existing=True)).first()
    if pair is None:fail(409,'profile_required')
    try:return safe_profile(pair[0]),statistics(pair[1])
    except (ValidationError,ValueError):fail(503,'personalization_unavailable')


def projection(profile,state):
    base={d+'_pref':profile[d+'_pref'] for d in DIMENSIONS}
    return dict(enabled=state.enabled,base=base,adjustments=adjustments(state),
        personalized=personalized(base,state),evidence_count=state.evidence_count,
        dimension_counts={d:getattr(state,d+'_count') for d in DIMENSIONS},
        revision=state.revision,rule_version=state.rule_version,
        reset_epochs={d:getattr(state,d+'_epoch') for d in DIMENSIONS})


def record(db,row,before,after,kind,decision,feedback_id=None):
    # Revalidate closed audit structures before touching persistent state.
    after=Statistics.model_validate({**after.model_dump(),'revision':before.revision+1})
    decision=Decision.model_validate(decision)
    for k,v in after.model_dump().items():setattr(row,k,v)
    row.updated_at=now()
    event=PersonalizationUpdate(user_id=row.user_id,source_feedback_id=feedback_id,
        rule_version=RULE,event_kind=kind,before_revision=before.revision,after_revision=after.revision,
        before_snapshot=before.model_dump(),after_snapshot=after.model_dump(),decision_context=decision.model_dump())
    db.add(event)
    return event


def cleared(before,dimensions,enabled=None):
    data=before.model_dump()
    for d in dimensions:
        data[d+'_sum_units']=0;data[d+'_count']=0;data[d+'_epoch']=before.revision+1
    data['revision']=before.revision+1
    if enabled is not None:data['enabled']=enabled
    return Statistics.model_validate(data)


def manual_profile_reset(db,row,old,new,profile_revision):
    changed=[d for d in DIMENSIONS if old[d+'_pref']!=new[d+'_pref']]
    if changed:
        before=statistics(row)
        record(db,row,before,cleared(before,changed),'MANUAL_PROFILE_EDIT',
            dict(reason='MANUAL_PROFILE_EDIT',eligible_dimensions=changed,profile_revision=profile_revision))


def processing_result(event):
    before=Statistics.model_validate(event.before_snapshot)
    after=Statistics.model_validate(event.after_snapshot)
    decision=Decision.model_validate(event.decision_context)
    if before.revision!=event.before_revision or after.revision!=event.after_revision:raise ValueError('invalid_audit')
    return dict(status='processed',rule_version=RULE,decision=decision.model_dump(),revision=after.revision)


def processing_status(db,feedback_id):
    event=db.scalar(select(PersonalizationUpdate).where(PersonalizationUpdate.source_feedback_id==feedback_id,
        PersonalizationUpdate.rule_version==RULE))
    return processing_result(event) if event else dict(status='pending',rule_version=RULE)


def process_feedback(db,identity,feedback_id):
    from .experiences import validated
    state_row=lock_state(db,identity)
    pair=db.execute(select(Feedback,Experience).join(Experience,Feedback.experience_id==Experience.id)
        .where(Feedback.id==str(feedback_id),Experience.user_id==identity)).first()
    if pair is None:fail(404,'feedback_not_found')
    feedback,experience=pair
    prior=db.scalar(select(PersonalizationUpdate).where(PersonalizationUpdate.source_feedback_id==feedback.id,
        PersonalizationUpdate.rule_version==RULE))
    if prior:
        result=processing_result(prior);db.rollback();return result
    before=statistics(state_row);after=before
    snap=validated(experience);p=snap.profile_snapshot
    reason=None;features=None;eligible=[];corroboration=None
    source=getattr(p,'personalization_revision',None)
    if snap.versions.snapshot_schema not in ('experience-v2','experience-v3') or p.personalization_rule!=RULE or source>before.revision:
        reason='INCOMPATIBLE_EXPERIENCE_VERSION'
    elif not before.enabled or not p.personalization_enabled:reason='PERSONALIZATION_DISABLED'
    elif not experience.selected_spot_id or not experience.ended_at or experience.arrival_confirmed is not True:
        reason='ARRIVAL_NOT_CONFIRMED'
    elif (experience.selected_result is None or not any(r.model_dump()==experience.selected_result and
          r.spot_id==experience.selected_spot_id for r in snap.top6_snapshot)):
        reason='INCOMPATIBLE_EXPERIENCE_VERSION'
    else:
        features=historical_features(snap.versions.ordered_dataset,experience.selected_spot_id)
        if features is None:reason='HISTORICAL_DATASET_UNAVAILABLE'
        else:
            eligible=[d for d in DIMENSIONS if source>=getattr(before,d+'_epoch') and
                getattr(p.reset_epochs,d)==getattr(before,d+'_epoch')]
            if not eligible:reason='STALE_RESET_EPOCH'
            elif feedback.environment_match is None:reason='MISSING_ENVIRONMENT_FEEDBACK'
            elif feedback.environment_match==3:reason='NEUTRAL_FEEDBACK'
            else:
                again=feedback.choose_similar_again
                corroboration='MISSING' if again is None else ('CONSISTENT' if (feedback.environment_match>3)==again else 'CONFLICTING')
                if corroboration=='CONFLICTING':reason='CONFLICTING_ANSWERS'
                else:
                    after,accepted=aggregate(before,features,feedback.environment_match,again,eligible)
                    reason='APPLIED' if accepted else 'NEUTRAL_FEATURES'
    event=record(db,state_row,before,after,'FEEDBACK',dict(reason=reason,eligible_dimensions=eligible,
        features=features,corroboration=corroboration,source_revision=source),feedback.id)
    result=processing_result(event)
    db.commit()  # State and audit event either both persist, or neither does.
    return result


class Control(Closed):expected_revision: Positive
class Retry(Closed):pass
router=APIRouter()


@router.get('/api/personalization')
def read(request:Request,response:Response,db:DB):
    identity=current(request,db,True).user_id
    try:profile,state=profile_state(db,identity)
    except SQLAlchemyError:
        db.rollback();fail(503,'personalization_unavailable')
    response.headers['Cache-Control']='no-store'
    return projection(profile,state)


def _control(action,body,request,response,db):
    identity=csrf(request,db,True).user_id
    row=lock_state(db,identity);before=statistics(row)
    if before.revision!=body.expected_revision:db.rollback();fail(409,'revision_conflict')
    # Repeated enable/disable at the current revision is a no-op, not a reset.
    if action=='reset' or before.enabled!=(action=='enable'):
        after=cleared(before,DIMENSIONS,before.enabled if action=='reset' else action=='enable')
        reason='USER_'+action.upper()
        record(db,row,before,after,reason,dict(reason=reason,eligible_dimensions=list(DIMENSIONS)))
    db.commit()
    profile,state=profile_state(db,identity);response.headers['Cache-Control']='no-store'
    return projection(profile,state)


def control(action,body,request,response,db):
    try:return _control(action,body,request,response,db)
    except (SQLAlchemyError,ValidationError):
        db.rollback();fail(503,'personalization_unavailable')


@router.post('/api/personalization/enable')
def enable(body:Control,request:Request,response:Response,db:DB):return control('enable',body,request,response,db)
@router.post('/api/personalization/disable')
def disable(body:Control,request:Request,response:Response,db:DB):return control('disable',body,request,response,db)
@router.post('/api/personalization/reset')
def reset(body:Control,request:Request,response:Response,db:DB):return control('reset',body,request,response,db)


@router.post('/api/experiences/{experience_id}/feedback/process')
def retry(experience_id:UUID,body:Retry,request:Request,response:Response,db:DB):
    identity=csrf(request,db,True).user_id
    feedback_id=db.scalar(select(Feedback.id).join(Experience,Feedback.experience_id==Experience.id)
        .where(Experience.id==str(experience_id),Experience.user_id==identity))
    if feedback_id is None:fail(404,'feedback_not_found')
    # Feedback already exists; failure is explicit and safe to retry.
    try:result=process_feedback(db,identity,feedback_id)
    except Exception:
        db.rollback();fail(503,'personalization_processing_pending')
    response.headers['Cache-Control']='no-store';return result
