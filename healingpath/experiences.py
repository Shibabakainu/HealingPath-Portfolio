"""Owned canonical experiences; provider inputs are transient, snapshots are closed."""
import hashlib
import json
from dataclasses import asdict
from pathlib import Path
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response, Query
from pydantic import ValidationError, TypeAdapter
from sqlalchemy import select, update
from sqlalchemy.exc import SQLAlchemyError

from .auth import DB, csrf, current, fail
from .db_models import Experience, now
from .experience_lock import creation_lock
from .experience_schemas import CreateExperience, Interaction, Snapshot, SnapshotV3, ProfileSnapshotV2, TopResult, DiscoveryResult, DiscoverySnapshot, Identifier, parse_snapshot
from .discovery import DiscoveryRequest, recommend as discover
from .travel_provider import get_travel_provider
from .eligibility import CONTRACT, LEGACY_CONTRACT, eligible_results, outcome
from .personalization import profile_state, projection
from .personalization_rules import RULE
from .dataset_artifacts import CURRENT_DATASET_VERSION
from .models import CurrentState, Preferences
from .recommendation import rank_spots, calculate_user_need_vector, calculate_feasibility
from .sample_spots import SAMPLE_SPOTS
from .text_analysis import (get_text_analyzer, TextAnalyzer, resolve_analysis, AnalysisMetadata,
                            PROMPT_VERSION, SCHEMA_VERSION, MERGE_POLICY_VERSION)
from .journey import JourneyRouteRequest, route as compute_route
from .route_provider import RouteProvider, get_route_provider
from .security import provider_budget, route_budget, inflight
from .explanation import Explanation, ExplanationV2, build_explanation

router=APIRouter(prefix='/api/experiences')
ROOT=Path(__file__).resolve().parent.parent
SAMPLES={s.spot.spot_id:s for s in SAMPLE_SPOTS}
CAPABILITIES={r['spot_id']:{v['capability'] for v in r['supported']} for r in json.loads((ROOT/'data/activity_metadata.json').read_text(encoding='utf-8'))}


def artifact(*names):
    # Normalize source newlines so Windows checkout settings do not change versions.
    payload='\n'.join((ROOT/name).read_text(encoding='utf-8') for name in names)
    return 'sha256:'+hashlib.sha256(payload.encode()).hexdigest()


VERSIONS=dict(snapshot_schema='experience-v1',recommendation=artifact('healingpath/recommendation.py','healingpath/models.py'),
    ordered_dataset=CURRENT_DATASET_VERSION,
    text_prompt=PROMPT_VERSION,text_schema=SCHEMA_VERSION,text_merge=MERGE_POLICY_VERSION,
    journey_policy=artifact('healingpath/journey.py','data/journey_metadata.json'),
    activity_policy=artifact('activity.js','data/activity_metadata.json'),personalization_rule=None)


def identifier(value):
    if value is None:return None
    try:return TypeAdapter(Identifier).validate_python(value)
    except ValidationError:return None  # Invalid configuration labels must not break baseline fallback.


def owned(db, identity, experience_id):
    row=db.scalar(select(Experience).where(Experience.id==str(experience_id),Experience.user_id==identity))
    if row is None:fail(404,'experience_not_found')
    return row


def validated(row):
    try:return parse_snapshot({k:getattr(row,k) for k in Snapshot.model_fields})
    except ValidationError:fail(503,'experience_unavailable')


def detail(row):
    canonical=validated(row)
    if row.selected_result is not None:
        try:
            result_type=DiscoveryResult if isinstance(canonical,DiscoverySnapshot) else TopResult
            selected=result_type.model_validate(row.selected_result)
            if selected.spot_id!=row.selected_spot_id or selected not in canonical.top6_snapshot:raise ValueError('selection')
        except (ValidationError,ValueError):fail(503,'experience_unavailable')
    snapshot=canonical.model_dump(mode='json')
    return dict(experience_id=row.id,client_request_id=row.client_request_id,created_at=row.created_at,ended_at=row.ended_at,
        end_reason=row.end_reason,**snapshot,**{k:getattr(row,k) for k in (
        'selected_spot_id','selected_result','journey_practicality','arrival_confirmed','readiness_mode',
        'requested_duration_min','activity_duration_min','activity_family')})


def recommendation_response(row):
    """Rehydrate display metadata, never rerank or reanalyse an idempotent retry."""
    s=validated(row)
    if isinstance(s,DiscoverySnapshot):
        from .discovery_experiences import response as discovery_response
        return discovery_response(row,s)
    if s.versions.ordered_dataset!=VERSIONS['ordered_dataset'] or s.versions.recommendation!=VERSIONS['recommendation']:
        fail(409,'historical_version_unavailable')
    state=CurrentState(**s.state_snapshot.effective.model_dump())
    prefs=Preferences(**s.profile_snapshot.effective.model_dump())
    baseline=s.state_snapshot.baseline.model_dump()
    base=(s.profile_snapshot.request if s.versions.snapshot_schema in ('experience-v2','experience-v3') else s.profile_snapshot.base).model_dump()
    a=s.analysis_snapshot
    analysis=AnalysisMetadata(status=a.status,steps=a.steps,reason_code=a.reason_code,
        baseline_state=CurrentState(**baseline),effective_state=state,baseline_profile=Preferences(**base),effective_profile=prefs,
        actual_state_delta={k:getattr(state,k)-v for k,v in baseline.items()},
        actual_profile_delta={k:getattr(prefs,k)-v for k,v in base.items()},
        provider=a.provider,model=a.model,prompt_version=a.prompt_version,schema_version=a.schema_version,merge_policy_version=a.merge_policy_version)
    items=[]
    for result in s.top6_snapshot:
        sample=SAMPLES[result.spot_id];spot=sample.spot
        f=calculate_feasibility(spot.distance_min,spot.difficulty,state.cognitive_fatigue,s.profile_snapshot.max_accept_min)
        items.append(dict(**result.model_dump(),spot_name=spot.spot_name,description=sample.description,area=sample.area,
            travel_time_min=spot.distance_min,difficulty=spot.difficulty,spot_vector=list(spot.vector),
            distance_factor=f.distance_factor,difficulty_penalty=f.difficulty_penalty))
    need=list(calculate_user_need_vector(state,prefs))
    revised=s.versions.snapshot_schema=='experience-v3'
    status=outcome(need,items) if revised else None
    explanation=build_explanation(need,items,s.profile_snapshot.max_accept_min,analysis,s.profile_snapshot.model_dump(),status=status)
    return dict(experience_id=row.id,recommendation_contract=CONTRACT if revised else LEGACY_CONTRACT,
        status=status if revised else 'ok',user_need_vector=need,recommendations=items,explanation=explanation.model_dump(mode='json'),
        analysis=analysis.model_dump(mode='json'),profile_context=s.profile_snapshot.model_dump(mode='json'))


def commit(db):
    try:db.commit()
    except SQLAlchemyError:
        db.rollback();fail(503,'experience_unavailable')


class CreateDiscovery(DiscoveryRequest):
    client_request_id: UUID


@router.post('/discovery')
async def create_discovery(body:CreateDiscovery,request:Request,response:Response,db:DB,
        analyzer:Annotated[TextAnalyzer,Depends(get_text_analyzer)],provider=Depends(get_travel_provider)):
    identity=csrf(request,db,True).user_id
    if body.mode!='registered':fail(422,'registered_mode_required')
    db.rollback()
    async with inflight('experiences'),creation_lock(db.get_bind(),identity):
        previous=db.scalar(select(Experience).where(Experience.user_id==identity,Experience.client_request_id==str(body.client_request_id)))
        if previous is not None:
            if not isinstance(validated(previous),DiscoverySnapshot):fail(409,'experience_contract_changed')
            response.headers['Cache-Control']='no-store'
            return recommendation_response(previous)
        value=await discover(DiscoveryRequest.model_validate(body.model_dump(exclude={'client_request_id'})),request,response,db,analyzer,provider)
        analysis=value['analysis']
        snap=DiscoverySnapshot(state_snapshot=dict(baseline=body.state.model_dump(),effective=analysis['effective_state']),
            profile_snapshot=value['profile_context'],
            analysis_snapshot=dict(text_used=analysis['status'] in ('applied','no_change'),
                **{k:analysis[k] for k in ('status','reason_code','steps','prompt_version','schema_version','merge_policy_version')},
                provider=identifier(analysis['provider']),model=identifier(analysis['model'])),
            versions={**VERSIONS,'snapshot_schema':'experience-discovery-v1','personalization_rule':RULE,
                'origin_id':body.origin_id,'destination_region':body.destination_region,
                'discovery_catalog':artifact('data/spots.json','data/spot_expansion_catalog.json')},
            top6_snapshot=[dict(group=group,travel_retained=r['travel']['provider']!='google_transit',
                **{k:(None if r['travel']['provider']=='google_transit' and k in ('feasibility','final_score','travel_time_min','distance_factor','difficulty_penalty') else r[k])
                    for k in DiscoveryResult.model_fields if k not in ('group','travel_retained')})
                for group in ('recommendations','environmental_discovery') for r in value[group]])
        if csrf(request,db,True).user_id!=identity:fail(401,'authentication_required')
        row=Experience(user_id=identity,client_request_id=str(body.client_request_id),**snap.model_dump(mode='json'))
        db.add(row);commit(db)
        response.headers['Cache-Control']='no-store'
        if any(r['travel']['provider']=='google_transit' for group in ('recommendations','environmental_discovery') for r in value[group]):
            # Keep Google content in this live response only, not in durable snapshots.
            return {**value,'experience_id':row.id,'experience_persisted':True}
        return recommendation_response(row)


@router.get('/{experience_id}/explanation', response_model=ExplanationV2 | Explanation)
def explain(experience_id:UUID,request:Request,response:Response,db:DB):
    """Owned snapshot only; unknown dataset/engine versions fail closed."""
    identity=current(request,db,True).user_id
    response.headers['Cache-Control']='no-store'
    return recommendation_response(owned(db,identity,experience_id))['explanation']


@router.get('/{experience_id}/recommendations')
def restore_recommendations(experience_id:UUID,request:Request,response:Response,db:DB):
    response.headers['Cache-Control']='no-store'
    return recommendation_response(owned(db,current(request,db,True).user_id,experience_id))


@router.post('')
async def create(body:CreateExperience,request:Request,response:Response,db:DB,
                 analyzer:Annotated[TextAnalyzer,Depends(get_text_analyzer)]):
    identity=csrf(request,db,True).user_id
    db.rollback()  # Release auth read transaction before waiting on the local lock.
    async with inflight('experiences'),creation_lock(db.get_bind(),identity):
        previous=db.scalar(select(Experience).where(Experience.user_id==identity,Experience.client_request_id==str(body.client_request_id)))
        if previous is not None:
            response.headers['Cache-Control']='no-store'
            return recommendation_response(previous)
        # Validate and copy the exact profile revision before any external call.
        canonical,learning=profile_state(db,identity)
        personalization=projection(canonical,learning)
        prefs=personalization['personalized']
        try:
            context=ProfileSnapshotV2(base=personalization['base'],request=prefs,effective=prefs,max_accept_min=canonical['max_accept_min'],
                transport_mode=canonical['transport_mode'],profile_revision=canonical['revision'],
                personalization_revision=learning.revision,personalization_enabled=learning.enabled,personalization_rule=RULE,
                reset_epochs=personalization['reset_epochs'],learned_adjustments=personalization['adjustments'])
        except ValidationError:fail(409,'profile_required')
        db.rollback()
        if body.emotion_text and body.emotion_text.strip() and analyzer.provider:
            async with provider_budget('text',request,identity):
                analysis=await resolve_analysis(body.emotion_text,CurrentState(**body.current_state.model_dump()),Preferences(**prefs),analyzer)
        else:analysis=await resolve_analysis(body.emotion_text,CurrentState(**body.current_state.model_dump()),Preferences(**prefs),analyzer)
        try:
            results=rank_spots(analysis.effective_state,analysis.effective_profile,[s.spot for s in SAMPLE_SPOTS],context.max_accept_min)
            if not results:raise ValueError('missing_scored_candidates')
            need=calculate_user_need_vector(analysis.effective_state,analysis.effective_profile)
            _,results=eligible_results(need,results)
            snap=SnapshotV3(state_snapshot=dict(baseline=body.current_state.model_dump(),effective=asdict(analysis.effective_state)),
                profile_snapshot={**context.model_dump(), 'effective':asdict(analysis.effective_profile)},
                analysis_snapshot=dict(text_used=analysis.status in ('applied','no_change'),status=analysis.status,
                    reason_code=analysis.reason_code,steps=analysis.steps,provider=identifier(analysis.provider),model=identifier(analysis.model),
                    prompt_version=analysis.prompt_version,schema_version=analysis.schema_version,merge_policy_version=analysis.merge_policy_version),
                versions={**VERSIONS,'snapshot_schema':'experience-v3','personalization_rule':RULE,'recommendation_contract':CONTRACT},top6_snapshot=[{k:getattr(r,k) for k in ('spot_id','rank','match_score','feasibility','final_score')} for r in results])
        except Exception:fail(503,'experience_unavailable')
        # Session could have expired/revoked during the provider wait. Revalidate it.
        if csrf(request,db,True).user_id!=identity:fail(401,'authentication_required')
        experience=Experience(user_id=identity,client_request_id=str(body.client_request_id),**snap.model_dump(mode='json'))
        db.add(experience);commit(db)
        response.headers['Cache-Control']='no-store'
        return recommendation_response(experience)


@router.get('')
def history(request:Request,response:Response,db:DB,limit:Annotated[int,Query(ge=1,le=50)]=20,offset:Annotated[int,Query(ge=0,le=10000)]=0):
    identity=current(request,db,True).user_id
    # Reject owner filters instead of giving them misleading meaning.
    if set(request.query_params)-{'limit','offset'}:fail(422,'invalid_query')
    rows=db.scalars(select(Experience).where(Experience.user_id==identity).order_by(Experience.created_at.desc(),Experience.id.desc()).limit(limit).offset(offset)).all()
    response.headers['Cache-Control']='no-store'
    return {'experiences':[detail(row) for row in rows],'limit':limit,'offset':offset}


@router.get('/{experience_id}')
def read(experience_id:UUID,request:Request,response:Response,db:DB):
    row=owned(db,current(request,db,True).user_id,experience_id)
    response.headers['Cache-Control']='no-store';return detail(row)


@router.patch('/{experience_id}')
def interact(experience_id:UUID,body:Interaction,request:Request,response:Response,db:DB):
    identity=csrf(request,db,True).user_id;row=owned(db,identity,experience_id)
    fields=body.model_fields_set
    if row.ended_at:
        if fields=={'end_reason'} and body.end_reason==row.end_reason:
            response.headers['Cache-Control']='no-store';return detail(row)
        fail(409,'experience_ended')
    values={}
    condition=[Experience.id==row.id,Experience.user_id==identity,Experience.ended_at.is_(None)]
    if fields=={'selected_spot_id'} and body.selected_spot_id:
        selected=next((r for r in validated(row).top6_snapshot if r.spot_id==body.selected_spot_id),None)
        if selected is None:fail(422,'selection_not_exposed')
        values=dict(selected_spot_id=selected.spot_id,selected_result=selected.model_dump(),journey_practicality='unknown',
            arrival_confirmed=None,readiness_mode=None,requested_duration_min=None,activity_duration_min=None,activity_family=None)
        if row.selected_spot_id==selected.spot_id:
            response.headers['Cache-Control']='no-store';return detail(row)
    elif fields=={'end_reason'} and body.end_reason:
        values=dict(end_reason=body.end_reason,ended_at=now())
    elif fields=={'spot_id','arrival_confirmed','readiness_mode','requested_duration_min','activity_duration_min','activity_family'}:
        if not row.selected_spot_id or body.spot_id!=row.selected_spot_id:fail(409,'selection_changed')
        if body.arrival_confirmed is None or body.readiness_mode is None or body.requested_duration_min not in (5,15,30):fail(422,'invalid_interaction')
        if body.activity_family:
            capabilities=CAPABILITIES.get(row.selected_spot_id,set())
            if isinstance(validated(row),DiscoverySnapshot) and row.selected_spot_id not in CAPABILITIES:
                capabilities={'independent_pause'}
            if not body.arrival_confirmed or body.readiness_mode=='stop' or body.activity_family not in capabilities:fail(422,'unsupported_activity')
            if body.activity_duration_min!=(5 if body.readiness_mode=='short' else body.requested_duration_min):fail(422,'invalid_duration')
        elif body.activity_duration_min is not None:fail(422,'invalid_duration')
        values={k:getattr(body,k) for k in fields-{'spot_id'}}
        condition.append(Experience.selected_spot_id==body.spot_id)
        if body.readiness_mode=='stop':values.update(end_reason='stop_for_today',ended_at=now())
    else:fail(422,'invalid_interaction')
    changed=db.execute(update(Experience).where(*condition).values(**values))
    if changed.rowcount!=1:db.rollback();fail(409,'experience_changed')
    commit(db);db.expire_all();response.headers['Cache-Control']='no-store';return detail(owned(db,identity,experience_id))


@router.post('/{experience_id}/journey')
async def journey(experience_id:UUID,body:JourneyRouteRequest,request:Request,response:Response,db:DB,
                  provider:Annotated[RouteProvider,Depends(get_route_provider)]):
    identity=csrf(request,db,True).user_id;row=owned(db,identity,experience_id)
    if row.ended_at or row.selected_spot_id!=body.spot_id:fail(409,'selection_changed')
    if isinstance(validated(row),DiscoverySnapshot):fail(409,'external_directions_required')
    limit=validated(row).profile_snapshot.max_accept_min
    db.rollback()
    async with route_budget(request,provider,body.spot_id,identity):
        result=await compute_route(body.model_copy(update={'max_accept_min':limit}),provider)
    if csrf(request,db,True).user_id!=identity:fail(401,'authentication_required')
    changed=db.execute(update(Experience).where(Experience.id==str(experience_id),Experience.user_id==identity,
        Experience.selected_spot_id==body.spot_id,Experience.ended_at.is_(None)).values(journey_practicality=result.practicality.status,
        arrival_confirmed=None,readiness_mode=None,requested_duration_min=None,activity_duration_min=None,activity_family=None))
    if changed.rowcount!=1:db.rollback();fail(409,'selection_changed')
    commit(db);response.headers['Cache-Control']='no-store';return result
