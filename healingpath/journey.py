"""Second-stage Journey practicality. Independent of ranking and text analysis."""

import asyncio
import json
import os
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, StrictStr, model_validator
from starlette.datastructures import MutableHeaders

from .route_provider import RouteProvider, RouteUnavailable, WALKING_WARNING, get_route_provider, validate_estimate


Latitude = Annotated[float, Field(strict=True, ge=-90, le=90, allow_inf_nan=False)]
Longitude = Annotated[float, Field(strict=True, ge=-180, le=180, allow_inf_nan=False)]
TravelLimit = Annotated[float, Field(strict=True, gt=0, allow_inf_nan=False)]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Origin(StrictModel):
    latitude: Latitude
    longitude: Longitude


class Arrival(Origin):
    label: Annotated[StrictStr, Field(min_length=1)]
    type: Literal["public_entrance", "station_reference", "transport_transition", "trail_transition", "experience_entry"]
    access_stage_type: Literal["experience_area", "additional_access_required", "unresolved"]


class RuntimeDestination(StrictModel):
    spot_id: StrictStr
    spot_name: Annotated[StrictStr, Field(min_length=1)]
    runtime_route_status: Literal["INTERNAL_ROUTE_READY", "EXTERNAL_NAVIGATION_FALLBACK"]
    official_access_url: StrictStr
    access_note: Annotated[StrictStr, Field(min_length=1)]
    arrival: Arrival | None = None

    @model_validator(mode="after")
    def safe_projection(self):
        if (self.runtime_route_status == "INTERNAL_ROUTE_READY") != (self.arrival is not None):
            raise ValueError("Only approved internal targets may have arrival coordinates")
        url = urlparse(self.official_access_url)
        if url.scheme != "https" or not url.netloc or url.username or url.password:
            raise ValueError("Official access URL must use HTTPS")
        return self


def load_runtime_metadata(path=None):
    path = path or Path(__file__).resolve().parent.parent / "data/journey_metadata.json"
    records = [RuntimeDestination.model_validate(r) for r in json.loads(Path(path).read_text(encoding="utf-8"))]
    if len(records) != 18 or len({r.spot_id for r in records}) != 18:
        raise ValueError("Expected 18 unique runtime destinations")
    if sum(r.arrival is not None for r in records) != 6:
        raise ValueError("Expected six approved runtime targets")
    return {r.spot_id: r for r in records}


DESTINATIONS = load_runtime_metadata()


class JourneyRouteRequest(StrictModel):
    spot_id: Annotated[StrictStr, Field(min_length=1, max_length=80)]
    origin: Origin
    mode: Literal["walking"]
    max_accept_min: TravelLimit | None = None


class Practicality(StrictModel):
    status: Literal["within_tolerance", "exceeds_tolerance", "unknown"]
    user_limit_minutes: float | None


class JourneyRouteResponse(StrictModel):
    status: Literal["ok", "fallback"]
    reason_code: str | None = None
    spot_id: str
    mode: Literal["walking"] = "walking"
    provider: Literal["google", "fake", "disabled"]
    distance_meters: int | None = None
    duration_seconds: float | None = None
    encoded_polyline: str | None = None
    arrival: Arrival | None = None
    practicality: Practicality
    official_access_url: str
    limitations: list[str]


def practicality(duration_seconds, limit):
    status = "unknown" if duration_seconds is None or limit is None else (
        "within_tolerance" if duration_seconds <= limit * 60 else "exceeds_tolerance"
    )
    return Practicality(status=status, user_limit_minutes=limit)


def get_browser_map_config():
    browser_key = os.getenv("GOOGLE_MAPS_BROWSER_API_KEY", "").strip()
    server_key = os.getenv("GOOGLE_MAPS_ROUTES_API_KEY", "").strip()
    # Misconfiguration must never expose the server credential via this endpoint.
    if not browser_key or browser_key == server_key:
        browser_key = None
    return {"browser_api_key": browser_key, "map_id": os.getenv("GOOGLE_MAPS_MAP_ID", "DEMO_MAP_ID")}


router = APIRouter(prefix="/api/journey")


@router.get("/config")
def config(provider: Annotated[RouteProvider, Depends(get_route_provider)],
           maps: Annotated[dict, Depends(get_browser_map_config)]):
    return JSONResponse({
        "routes_available": provider.enabled, "route_provider": provider.name,
        "maps": maps,
        "detail_destinations": detail_map_locations(),
        "map_origins": public_map_origins(),
        "destinations": [d.model_dump(exclude_none=True) for d in DESTINATIONS.values()],
    }, headers={"Cache-Control": "no-store"})


def public_map_origins():
    from .locations import origins
    return {o.origin_id:dict(latitude=o.latitude,longitude=o.longitude,label=o.label.model_dump()) for o in origins()}


def detail_map_locations():
    from .expansion_catalog import load_expansion_catalog
    path=Path(__file__).resolve().parent.parent/'data/map_locations.json'
    points={p['spot_id']:p for p in json.loads(path.read_text(encoding='utf-8'))}
    for spot in load_expansion_catalog().spots:
        location=spot.location
        points[spot.spot_id]=dict(spot_id=spot.spot_id,latitude=location.latitude,longitude=location.longitude,
            kind='facility_reference',source=location.source_url)
    for id,d in DESTINATIONS.items():
        if d.arrival:
            points[id]=dict(spot_id=id,latitude=d.arrival.latitude,longitude=d.arrival.longitude,
                kind='approved_arrival',source=d.official_access_url)
    for p in points.values():Origin(latitude=p['latitude'],longitude=p['longitude'])
    return points


@router.post("/route", response_model=JourneyRouteResponse, response_model_exclude_none=True)
async def route(request: JourneyRouteRequest, provider: Annotated[RouteProvider, Depends(get_route_provider)]):
    destination = DESTINATIONS.get(request.spot_id)
    if destination is None:
        raise HTTPException(404, detail="unknown_spot", headers={"Cache-Control": "no-store"})
    name = provider.name if provider.name in ("google", "fake", "disabled") else "disabled"
    result = dict(
        status="fallback", spot_id=destination.spot_id, provider=name,
        practicality=practicality(None, request.max_accept_min),
        official_access_url=destination.official_access_url,
        limitations=[destination.access_note, "移動時間の概算は徒歩のみです。乗車・入園・待ち時間や現地の通行状況は別途確認してください。"],
    )
    if destination.arrival is None:
        return JourneyRouteResponse(**result, reason_code="official_access_required")
    result["arrival"] = destination.arrival
    try:
        estimate = await asyncio.wait_for(provider.route(
            (request.origin.latitude, request.origin.longitude),
            (destination.arrival.latitude, destination.arrival.longitude),
        ), timeout=max(.01, min(10, provider.timeout_seconds)))
        estimate = validate_estimate(estimate)
        return JourneyRouteResponse(**{**result, "status": "ok", "distance_meters": estimate.distance_meters,
            "duration_seconds": estimate.duration_seconds, "encoded_polyline": estimate.encoded_polyline,
            "practicality": practicality(estimate.duration_seconds, request.max_accept_min),
            "limitations": result["limitations"] + [WALKING_WARNING]})
    except (asyncio.TimeoutError, TimeoutError):
        code = "timeout"
    except RouteUnavailable as error:
        code = error.code
    except Exception:
        # No exception message/raw provider body, coordinates or credentials are returned/logged.
        code = "provider_error"
    return JourneyRouteResponse(**result, reason_code=code)


class JourneyRequestGuard:
    """Small ASGI guard: bounded body, no-store even for coordinate validation errors."""
    def __init__(self, app, max_bytes=4096):
        self.app, self.max_bytes = app, max_bytes

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not scope["path"].startswith("/api/journey/"):
            return await self.app(scope, receive, send)

        async def no_store(message):
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message)["Cache-Control"] = "no-store"
            await send(message)

        if scope["method"] == "POST":
            body = bytearray()
            while True:
                message = await receive()
                if message["type"] == "http.disconnect":
                    return
                body.extend(message.get("body", b""))
                if len(body) > self.max_bytes:
                    response = JSONResponse({"detail": "journey_request_too_large"}, status_code=413)
                    return await response(scope, receive, no_store)
                if not message.get("more_body"):
                    break
            consumed = False

            async def bounded_receive():
                nonlocal consumed
                if not consumed:
                    consumed = True
                    return {"type": "http.request", "body": bytes(body), "more_body": False}
                return await receive()

            await self.app(scope, bounded_receive, no_store)
        else:
            await self.app(scope, receive, no_store)
