"""Walking-only, provider-neutral routing. No coordinates/credentials are logged."""

from .diagnostics import observe
import json
import math
import os
import re
from dataclasses import dataclass
from typing import Protocol

import httpx


WALKING_WARNING = "徒歩経路は試験提供の情報で、歩道や歩行者向け経路が明確でない場合があります。現地の案内・通行状況を確認してください。"
ROUTES_ENDPOINT = "https://routes.googleapis.com/directions/v2:computeRoutes"


class RouteUnavailable(Exception):
    def __init__(self, code="provider_error"):
        self.code = code if code in {"provider_disabled", "provider_error", "timeout", "no_route", "invalid_response"} else "provider_error"
        super().__init__(self.code)


@dataclass(frozen=True)
class RouteEstimate:
    distance_meters: int
    duration_seconds: float
    encoded_polyline: str


class RouteProvider(Protocol):
    name: str
    enabled: bool
    timeout_seconds: float

    async def route(self, origin: tuple[float, float], destination: tuple[float, float]) -> RouteEstimate: ...


def decode_polyline(encoded):
    """Validate bounded Google encoded geometry, including termination and ranges."""
    if not isinstance(encoded, str) or not 2 <= len(encoded) <= 20000:
        raise RouteUnavailable("invalid_response")
    position, latitude, longitude, points = 0, 0, 0, []
    while position < len(encoded):
        deltas = []
        for _ in range(2):
            value, shift = 0, 0
            while True:
                if position >= len(encoded) or shift > 30:
                    raise RouteUnavailable("invalid_response")
                byte = ord(encoded[position]) - 63
                position += 1
                if not 0 <= byte <= 63:
                    raise RouteUnavailable("invalid_response")
                value |= (byte & 31) << shift
                shift += 5
                if byte < 32:
                    break
            deltas.append(~(value >> 1) if value & 1 else value >> 1)
        latitude += deltas[0]
        longitude += deltas[1]
        point = (latitude / 1e5, longitude / 1e5)
        if not (-90 <= point[0] <= 90 and -180 <= point[1] <= 180):
            raise RouteUnavailable("invalid_response")
        points.append(point)
    if len(points) < 2:
        raise RouteUnavailable("invalid_response")
    return points


def validate_estimate(result):
    if not isinstance(result, RouteEstimate):
        raise RouteUnavailable("invalid_response")
    if type(result.distance_meters) is not int or not 0 <= result.distance_meters <= 40_000_000:
        raise RouteUnavailable("invalid_response")
    if type(result.duration_seconds) not in (float, int) or not math.isfinite(result.duration_seconds) or not 0 <= result.duration_seconds <= 31_536_000:
        raise RouteUnavailable("invalid_response")
    decode_polyline(result.encoded_polyline)
    return result


class DisabledRouteProvider:
    name, enabled, timeout_seconds = "disabled", False, 1

    async def route(self, origin, destination):
        raise RouteUnavailable("provider_disabled")


class GoogleRoutesProvider:
    name, enabled, timeout_seconds = "google", True, 8

    def __init__(self, api_key, transport=None):
        self._api_key = api_key
        self._transport = transport  # httpx MockTransport in tests; never a client-supplied URL.

    @observe('walking')
    async def route(self, origin, destination):
        body = {
            "origin": {"location": {"latLng": {"latitude": origin[0], "longitude": origin[1]}}},
            "destination": {"location": {"latLng": {"latitude": destination[0], "longitude": destination[1]}}},
            "travelMode": "WALK", "computeAlternativeRoutes": False,
            "polylineEncoding": "ENCODED_POLYLINE", "languageCode": "ja-JP",
        }
        try:
            async with httpx.AsyncClient(timeout=httpx.Timeout(self.timeout_seconds, connect=3), transport=self._transport, follow_redirects=False) as client:
                async with client.stream("POST", ROUTES_ENDPOINT, json=body, headers={
                    "X-Goog-Api-Key": self._api_key,
                    "X-Goog-FieldMask": "routes.distanceMeters,routes.duration,routes.polyline.encodedPolyline",
                }) as response:
                    if response.status_code != 200:
                        raise RouteUnavailable("provider_error")
                    data = b""
                    async for chunk in response.aiter_bytes():
                        data += chunk
                        if len(data) > 400000:
                            raise RouteUnavailable("invalid_response")
                    payload = json.loads(data)
            routes = payload.get("routes")
            if routes == [] or (routes is None and payload == {}):
                raise RouteUnavailable("no_route")
            route = routes[0]
            duration = route["duration"]
            if not isinstance(duration, str) or not re.fullmatch(r"\d+(?:\.\d+)?s", duration):
                raise RouteUnavailable("invalid_response")
            return validate_estimate(RouteEstimate(route["distanceMeters"], float(duration[:-1]), route["polyline"]["encodedPolyline"]))
        except httpx.TimeoutException:
            raise RouteUnavailable("timeout") from None
        except RouteUnavailable:
            raise
        except (httpx.HTTPError, ValueError, TypeError, KeyError, IndexError, AttributeError):
            raise RouteUnavailable("invalid_response") from None


def get_route_provider():
    key = os.getenv("GOOGLE_MAPS_ROUTES_API_KEY", "").strip()
    enabled = os.getenv("HEALINGPATH_ROUTES_ENABLED", "true").lower() == "true"
    return GoogleRoutesProvider(key) if key and enabled else DisabledRouteProvider()
