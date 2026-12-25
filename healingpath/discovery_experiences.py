"""Rehydrate bounded regional snapshots from server-owned catalog metadata.

No raw text, GPS coordinates or client-supplied recommendation scores are stored.
These records deliberately do not participate in the Kobe learning contract.
"""
from .auth import fail
from .discovery import CONTRACT, candidates, common, registry
from .models import CurrentState, Preferences
from .recommendation import calculate_user_need_vector
from .text_analysis import AnalysisMetadata


def response(row, snapshot):
    from .experiences import artifact, VERSIONS
    s=snapshot
    if (s.versions.discovery_catalog!=artifact('data/spots.json','data/spot_expansion_catalog.json') or
            s.versions.recommendation!=VERSIONS['recommendation']):
        fail(409,'historical_version_unavailable')
    _,origin_for,_=registry()
    origin=origin_for(s.versions.origin_id)
    if origin is None:fail(409,'historical_origin_unavailable')
    choices={c.spot_id:c for c in candidates(s.versions.destination_region)}
    groups={'recommendations':[], 'environmental_discovery':[]}
    for result in s.top6_snapshot:
        candidate=choices.get(result.spot_id)
        if candidate is None:fail(409,'historical_destination_unavailable')
        known=result.group=='recommendations' and result.travel_retained
        item={**common(candidate),**result.model_dump(exclude={'group','travel_retained'})}
        item['travel']=dict(kind='origin_transit' if known else 'unavailable',origin_id=origin.origin_id,
            mode='TRANSIT',provider='saved_estimate',duration_seconds=result.travel_time_min*60 if known else None,
            distance_meters=None,departure_time=None,reason_code=None if known else 'unverified_arrival')
        groups[result.group].append(item)
    state=CurrentState(**s.state_snapshot.effective.model_dump())
    prefs=Preferences(**s.profile_snapshot.effective.model_dump())
    baseline=s.state_snapshot.baseline.model_dump();base=s.profile_snapshot.request.model_dump()
    analysis=AnalysisMetadata(**s.analysis_snapshot.model_dump(exclude={'text_used'}),
        baseline_state=CurrentState(**baseline),effective_state=state,
        baseline_profile=Preferences(**base),effective_profile=prefs,
        actual_state_delta={k:getattr(state,k)-v for k,v in baseline.items()},
        actual_profile_delta={k:getattr(prefs,k)-v for k,v in base.items()})
    need=list(calculate_user_need_vector(state,prefs))
    adjusted,environmental=groups.values()
    def status(rows):
        return 'insufficient_need' if not any(need) else 'no_match' if not rows else 'ok' if len(rows)==6 else 'partial'
    return dict(contract=CONTRACT,experience_id=row.id,experience_persisted=True,
        restored=any(not r.travel_retained for r in s.top6_snapshot),
        origin=dict(origin_id=origin.origin_id,region=origin.region,label=origin.label.model_dump()),
        destination_region=s.versions.destination_region,
        mode='environment_only' if any(not r.travel_retained for r in s.top6_snapshot) else 'mixed' if adjusted and environmental else 'travel_adjusted' if adjusted else 'environment_only',
        status=status(adjusted),discovery_status=status(environmental),travel_mode='TRANSIT',
        max_accept_min=s.profile_snapshot.max_accept_min,provider_status='saved_snapshot',legacy_reference_used=False,
        user_need_vector=need,**groups,analysis=analysis.model_dump(mode='json'),
        profile_context=s.profile_snapshot.model_dump(mode='json'))
