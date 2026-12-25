"""Origin-aware discovery without changing the immutable experience contract.

Only verified public origin IDs and server-owned arrival targets reach Routes.
Unknown travel is a separate environmental-only projection, never zero minutes.
This flow does not create experiences, feedback, learning or activity records.
"""
import asyncio
from dataclasses import dataclass
from datetime import datetime
import math
from typing import Annotated, Literal
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import Field, StrictStr
from sqlalchemy.exc import SQLAlchemyError

from .auth import DB, csrf, fail
from .eligibility import eligible_results
from .experience_schemas import Closed, State
from .expansion_catalog import load_expansion_catalog
from .journey import DESTINATIONS
from .models import CurrentState, Preferences, Spot
from .personalization import profile_state, projection
from .recommendation import calculate_user_need_vector, cosine_similarity, rank_spots
from .sample_spots import SAMPLE_SPOTS
from .security import admission, provider_budget
from .text_analysis import MAX_TEXT_LENGTH, TextAnalyzer, get_text_analyzer, resolve_analysis
from .travel_provider import MatrixDestination, TravelUnavailable, MAX_DURATION_SECONDS, get_travel_provider

CONTRACT = 'origin-recommendations-v1'
DEMO_PREFS = dict(green_pref=.7, water_pref=.6, open_pref=.5)
REGIONS = {'kobe': {'ja': '神戸・阪神', 'en': 'Kobe / Hanshin'},
           'osaka': {'ja': '大阪', 'en': 'Osaka'}, 'tokyo': {'ja': '東京', 'en': 'Tokyo'}}
DIMENSIONS = ('greenery', 'water', 'tree_density', 'quietness', 'openness')
REASONS = {'provider_disabled', 'timeout', 'provider_error', 'quota_limited',
           'invalid_response', 'no_route', 'missing_route', 'unverified_arrival', 'provider_busy'}


class DiscoveryRequest(Closed):
    mode: Literal['demo', 'registered']
    origin_id: Annotated[StrictStr, Field(min_length=1, max_length=80)]
    destination_region: Literal['kobe', 'osaka', 'tokyo']
    state: State
    emotion_text: Annotated[StrictStr, Field(max_length=MAX_TEXT_LENGTH)] | None = None


@dataclass(frozen=True)
class Candidate:
    spot_id: str
    name: str
    description: str
    area: str
    vector: tuple
    difficulty: int
    provisional: bool
    display: dict | None
    arrival: dict
    directions_url: str
    target: MatrixDestination | None


def registry():
    # Delayed import keeps a damaged optional registry from breaking legacy API.
    try:
        from .locations import origins, origin_for, arrival_for
        return origins, origin_for, arrival_for
    except Exception:
        fail(503, 'location_registry_unavailable')


def candidates(region):
    _, _, arrival_for = registry()
    if region == 'kobe':
        result = []
        for sample in SAMPLE_SPOTS:
            spot = sample.spot
            destination = DESTINATIONS[spot.spot_id]
            arrival = destination.arrival
            target = MatrixDestination(spot.spot_id, latitude=arrival.latitude,
                longitude=arrival.longitude) if arrival else None
            label = arrival.label if arrival else spot.spot_name
            # No captured current origin appears in navigation URLs.
            query = f'{arrival.latitude},{arrival.longitude}' if arrival else spot.spot_name+' 兵庫 日本'
            external = 'https://www.google.com/maps/dir/?'+urlencode(dict(api=1, destination=query, travelmode='transit'))
            access = dict(label={'ja': label, 'en': label},
                notes={'ja': destination.access_note,
                       # Existing bilingual presentation catalog translates this
                       # exact policy text, retaining mountain/multi-stage caveats.
                       'en': destination.access_note},
                remaining_access={'ja': '現地での移動・入園・待ち時間は別途確認してください。',
                                  'en': 'Check on-site walking, admission and waiting separately.'},
                official_access_url=destination.official_access_url, internal_route_ready=False)
            result.append(Candidate(spot.spot_id, spot.spot_name, sample.description, sample.area,
                spot.vector, spot.difficulty, False, None, access, external, target))
        return result
    try:
        result = []
        for spot in load_expansion_catalog().spots:
            if spot.region != region:
                continue
            arrival = arrival_for(spot.spot_id)
            if arrival is None:
                continue  # Individual unverified entrances remain staged.
            waypoint = arrival.waypoint.model_dump(exclude_none=True)
            target = MatrixDestination(spot.spot_id, **waypoint)
            display = {locale: dict(name=getattr(spot.name, locale),
                description=getattr(spot.description, locale), area=REGIONS[region][locale]) for locale in ('ja', 'en')}
            result.append(Candidate(spot.spot_id, spot.name.ja, spot.description.ja,
                REGIONS[region]['ja'], tuple(getattr(spot, field) for field in DIMENSIONS),
                spot.difficulty, True, display,
                dict(label=arrival.label.model_dump(), notes=arrival.notes.model_dump(),
                    remaining_access=arrival.remaining_access.model_dump(),
                    official_access_url=arrival.official_access_url, internal_route_ready=False),
                arrival.external_url, target))
        return result
    except HTTPException:
        raise
    except Exception:
        fail(503, 'destination_catalog_unavailable')


router = APIRouter(prefix='/api/discovery')


@router.get('/locations')
def locations(response: Response):
    origins, _, _ = registry()
    try:
        public = [dict(origin_id=origin.origin_id, region=origin.region,
                       label=origin.label.model_dump()) for origin in origins()]
        counts = {region: len(candidates(region)) for region in REGIONS}
    except HTTPException:
        raise
    except Exception:
        fail(503, 'location_registry_unavailable')
    response.headers['Cache-Control'] = 'no-store'
    return dict(contract=CONTRACT, origins=public,
        regions=[dict(region=key, label=value) for key, value in REGIONS.items()], active_counts=counts)


@router.get('/catalog')
def public_catalog(response:Response):
    response.headers['Cache-Control']='no-store'
    return {'spots':[dict(**common(c),region=region) for region in REGIONS for c in candidates(region)]}


def finite_estimates(matrix, requested):
    """Defend again at the adapter boundary, including injected/future providers."""
    estimates, failures = {}, {}
    raw = getattr(matrix, 'estimates', {})
    errors = getattr(matrix, 'failures', {})
    departure = getattr(matrix, 'departure_time', '')
    try:
        time = datetime.fromisoformat(departure.replace('Z', '+00:00'))
        if time.utcoffset() is None or time.utcoffset().total_seconds() != 0:
            raise ValueError('UTC departure required')
    except (ValueError, TypeError, AttributeError):
        return {}, {key: 'invalid_response' for key in requested}, None
    if not isinstance(raw, dict) or not isinstance(errors, dict):
        return {}, {key: 'invalid_response' for key in requested}, departure
    for key in requested:
        item = raw.get(key)
        seconds = getattr(item, 'duration_seconds', None)
        distance = getattr(item, 'distance_meters', None)
        if (type(seconds) in (int, float) and math.isfinite(seconds) and 0 < seconds <= MAX_DURATION_SECONDS and
                (distance is None or type(distance) is int and 0 <= distance <= 40_000_000)):
            estimates[key] = item
        else:
            reason = errors.get(key, 'invalid_response' if item is not None else 'missing_route')
            failures[key] = reason if reason in REASONS else 'provider_error'
    return estimates, failures, departure


async def travel(origin, choices, provider, request, identity, need):
    requested = tuple(candidate.target for candidate in choices if candidate.target is not None)
    if not any(need) or not requested:
        return {}, {}, None, 'not_requested'
    if not provider.enabled:
        return {}, {target.spot_id: 'provider_disabled' for target in requested}, None, 'provider_disabled'
    if len(requested) > 18:
        fail(503, 'candidate_limit_exceeded')
    try:
        if admission.rate([('TOTAL_DISCOVERY', 'process')]):
            return {}, {target.spot_id: 'quota_limited' for target in requested}, None, 'quota_limited'
        async with provider_budget('routes', request, identity):
            matrix = await asyncio.wait_for(provider.durations((origin.latitude, origin.longitude), requested),
                timeout=max(.01, min(10, provider.timeout_seconds)))
        estimates, failures, departure = finite_estimates(matrix, {target.spot_id for target in requested})
        status = 'ok' if estimates and not failures else 'partial' if estimates else next(iter(failures.values()), 'no_route')
        return estimates, failures, departure, status
    except HTTPException as error:
        if error.status_code != 429:
            raise
        reason = 'provider_busy' if error.detail == 'provider_busy' else 'quota_limited'
    except (asyncio.TimeoutError, TimeoutError):
        reason = 'timeout'
    except TravelUnavailable as error:
        reason = error.code if error.code in REASONS else 'provider_error'
    except Exception:
        reason = 'provider_error'
    return {}, {target.spot_id: reason for target in requested}, None, reason


def common(candidate):
    return dict(spot_id=candidate.spot_id, spot_name=candidate.name, description=candidate.description,
        area=candidate.area, display=candidate.display, provisional=candidate.provisional,
        spot_vector=list(candidate.vector), difficulty=candidate.difficulty, arrival=candidate.arrival,
        directions_url=candidate.directions_url)


@router.post('')
async def recommend(body: DiscoveryRequest, request: Request, response: Response, db: DB,
                    analyzer: Annotated[TextAnalyzer, Depends(get_text_analyzer)],
                    provider=Depends(get_travel_provider)):
    _, origin_for, _ = registry()
    origin = origin_for(body.origin_id)
    if origin is None:
        fail(422, 'invalid_origin')
    choices = candidates(body.destination_region)
    identity, context = None, None
    if body.mode == 'registered':
        identity = csrf(request, db, True).user_id
        try:
            canonical, learning = profile_state(db, identity)
            personal = projection(canonical, learning)
        except (SQLAlchemyError, ValueError):
            db.rollback()
            fail(503, 'profile_unavailable')
        profile, limit = personal['personalized'], canonical['max_accept_min']
        context = dict(base=personal['base'], request=profile,
            reset_epochs=personal['reset_epochs'], personalization_rule='environment-feedback-aggregate-v1',
            personalization_enabled=personal['enabled'], learned_adjustments=personal['adjustments'],
            personalization_revision=personal['revision'], profile_revision=canonical['revision'],
            max_accept_min=limit, transport_mode=canonical['transport_mode'])
        db.rollback()  # Never hold SQLite reads while awaiting providers.
    else:
        profile, limit = DEMO_PREFS, 60.
    state, prefs = CurrentState(**body.state.model_dump()), Preferences(**profile)
    if body.emotion_text and body.emotion_text.strip() and analyzer.provider:
        async with provider_budget('text', request, identity):
            analysis = await resolve_analysis(body.emotion_text, state, prefs, analyzer)
    else:
        analysis = await resolve_analysis(body.emotion_text, state, prefs, analyzer)
    need = calculate_user_need_vector(analysis.effective_state, analysis.effective_profile)
    estimates, failures, departure, provider_status = await travel(origin, choices, provider, request, identity, need)
    # A revoked/expired registered session must not continue with old profile data.
    if identity is not None and csrf(request, db, True).user_id != identity:
        fail(401, 'authentication_required')
    by_id = {candidate.spot_id: candidate for candidate in choices}
    scored = [Spot(candidate.spot_id, candidate.name, *candidate.vector,
              estimates[candidate.spot_id].duration_seconds / 60, candidate.difficulty)
              for candidate in choices if candidate.spot_id in estimates]
    status, ranked = eligible_results(need,
        rank_spots(analysis.effective_state, analysis.effective_profile, scored, limit))
    name = provider.name if provider.name in ('google_transit', 'fake', 'disabled') else 'unknown'
    recommendations = []
    for result in ranked:
        item = common(by_id[result.spot_id])
        estimate = estimates[result.spot_id]
        item.update(**{field: getattr(result, field) for field in ('rank', 'match_score', 'distance_factor',
            'difficulty_penalty', 'feasibility', 'final_score')}, travel_time_min=estimate.duration_seconds/60,
            travel=dict(kind='origin_transit', origin_id=origin.origin_id, mode='TRANSIT', provider=name,
                duration_seconds=estimate.duration_seconds, distance_meters=estimate.distance_meters,
                departure_time=departure, reason_code=None))
        recommendations.append(item)
    unavailable = [(candidate, cosine_similarity(need, candidate.vector)) for candidate in choices
                   if candidate.spot_id not in estimates]
    unavailable = sorted(unavailable, key=lambda entry: entry[1], reverse=True)
    discovery = []
    for candidate, match in unavailable:
        if match <= 0 or len(discovery) == 6:
            continue
        reason = failures.get(candidate.spot_id, 'unverified_arrival')
        discovery.append(dict(**common(candidate), rank=len(discovery)+1, match_score=match,
            travel_time_min=None, distance_factor=None, difficulty_penalty=None, feasibility=None, final_score=None,
            travel=dict(kind='unavailable', origin_id=origin.origin_id, mode='TRANSIT', provider=name,
                duration_seconds=None, distance_meters=None, departure_time=None, reason_code=reason)))
    if context is not None:
        context['effective'] = vars(analysis.effective_profile)
    mode = 'mixed' if estimates and discovery else 'travel_adjusted' if estimates else 'environment_only'
    discovery_status = ('insufficient_need' if not any(need) else 'no_match' if not discovery
                        else 'ok' if len(discovery) == 6 else 'partial')
    response.headers['Cache-Control'] = 'no-store'
    return dict(contract=CONTRACT, origin=dict(origin_id=origin.origin_id, region=origin.region,
        label=origin.label.model_dump()), destination_region=body.destination_region, mode=mode, status=status,
        travel_mode='TRANSIT', max_accept_min=limit, provider_status=provider_status,
        legacy_reference_used=False, user_need_vector=list(need), recommendations=recommendations,
        environmental_discovery=discovery, discovery_status=discovery_status,
        analysis=analysis.model_dump(mode='json'), profile_context=context,
        experience_persisted=False)
