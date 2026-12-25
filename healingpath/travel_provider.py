"""Bounded server-side TRANSIT duration matrix; no routes, keys or locations logged.

Only the discovery service supplies verified registry origins and arrival targets.
This module is not a generic routing endpoint. It shares the existing Routes API
server credential/enable flag, while leaving the walking Journey provider intact.
"""
from .diagnostics import observe
import asyncio
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import math
import os
import re
from typing import Protocol

import httpx


MATRIX_ENDPOINT = 'https://routes.googleapis.com/distanceMatrix/v2:computeRouteMatrix'
MATRIX_FIELDS = 'originIndex,destinationIndex,status,condition,duration,distanceMeters'
MAX_DESTINATIONS = 18  # One selected region, one origin; below Google's 100 TRANSIT elements.
MAX_RESPONSE_BYTES = 128_000
MAX_DURATION_SECONDS = 31_536_000


class TravelUnavailable(Exception):
    """Safe, bounded reason only; never retain provider body or HTTP request."""
    def __init__(self, code='provider_error'):
        self.code = code if code in {
            'provider_disabled', 'timeout', 'provider_error', 'quota_limited', 'invalid_response',
        } else 'provider_error'
        super().__init__(self.code)


def _coordinate_pair(value):
    if not isinstance(value, (tuple, list)) or len(value) != 2:
        raise ValueError('Expected a coordinate pair')
    for component, limit in zip(value, (90, 180)):
        if type(component) not in (int, float) or not math.isfinite(component) or not -limit <= component <= limit:
            raise ValueError('Invalid coordinate pair')
    return tuple(value)


@dataclass(frozen=True)
class MatrixDestination:
    spot_id: str
    latitude: float | None = None
    longitude: float | None = None
    address: str | None = None

    def __post_init__(self):
        if not isinstance(self.spot_id, str) or not re.fullmatch(r'[a-z0-9][a-z0-9-]{0,79}', self.spot_id):
            raise ValueError('Invalid destination ID')
        if self.address is not None:
            if self.latitude is not None or self.longitude is not None:
                raise ValueError('Choose an address or coordinates, not both')
            if not isinstance(self.address, str) or not 1 <= len(self.address.strip()) <= 512 or any(ord(c) < 32 for c in self.address):
                raise ValueError('Invalid verified destination address')
        else:
            _coordinate_pair((self.latitude, self.longitude))

    def waypoint(self):
        if self.address is not None:
            return {'address': self.address}
        return {'location': {'latLng': {'latitude': self.latitude, 'longitude': self.longitude}}}


@dataclass(frozen=True)
class TransitEstimate:
    duration_seconds: float
    distance_meters: int | None = None

    def __post_init__(self):
        if type(self.duration_seconds) not in (float, int) or not math.isfinite(self.duration_seconds) or not 0 < self.duration_seconds <= MAX_DURATION_SECONDS:
            raise ValueError('Invalid transit duration')
        if self.distance_meters is not None and (type(self.distance_meters) is not int or not 0 <= self.distance_meters <= 40_000_000):
            raise ValueError('Invalid transit distance')


@dataclass(frozen=True)
class TransitMatrix:
    estimates: dict[str, TransitEstimate]
    failures: dict[str, str]
    departure_time: str


class TravelProvider(Protocol):
    name: str
    enabled: bool
    timeout_seconds: float

    async def durations(self, origin: tuple[float, float], destinations: tuple[MatrixDestination, ...]) -> TransitMatrix: ...


def _validate_inputs(origin, destinations):
    origin = _coordinate_pair(origin)
    if not isinstance(destinations, (tuple, list)) or not 1 <= len(destinations) <= MAX_DESTINATIONS:
        raise ValueError('Expected one to eighteen verified destinations')
    if any(not isinstance(d, MatrixDestination) for d in destinations) or len({d.spot_id for d in destinations}) != len(destinations):
        raise ValueError('Expected unique verified destinations')
    return origin


def _parse_matrix(payload, destinations, departure):
    if not isinstance(payload, list) or len(payload) > len(destinations):
        raise TravelUnavailable('invalid_response')
    estimates, failures, seen = {}, {d.spot_id: 'missing_route' for d in destinations}, set()
    for element in payload:
        if not isinstance(element, dict):
            raise TravelUnavailable('invalid_response')
        # Protobuf JSON may omit scalar fields equal to their default zero.
        origin_index, index = element.get('originIndex', 0), element.get('destinationIndex', 0)
        if type(origin_index) is not int or origin_index != 0 or type(index) is not int or not 0 <= index < len(destinations):
            raise TravelUnavailable('invalid_response')
        id = destinations[index].spot_id
        if index in seen:
            estimates.pop(id, None)
            failures[id] = 'invalid_response'
            continue
        seen.add(index)
        status = element.get('status', {})
        if not isinstance(status, dict) or type(status.get('code', 0)) is not int:
            failures[id] = 'invalid_response'
            continue
        if status.get('code', 0) != 0:
            failures[id] = 'quota_limited' if status['code'] == 8 else 'provider_error'
            continue
        if element.get('condition') == 'ROUTE_NOT_FOUND':
            failures[id] = 'no_route'
            continue
        duration = element.get('duration')
        if element.get('condition') != 'ROUTE_EXISTS' or not isinstance(duration, str) or not re.fullmatch(r'\d+(?:\.\d{1,9})?s', duration):
            failures[id] = 'invalid_response'
            continue
        try:
            estimates[id] = TransitEstimate(float(duration[:-1]), element.get('distanceMeters'))
        except (ValueError, OverflowError):
            failures[id] = 'invalid_response'
            continue
        failures.pop(id, None)
    return TransitMatrix(estimates, failures, departure)


class DisabledTravelProvider:
    name, enabled, timeout_seconds = 'disabled', False, 1

    async def durations(self, origin, destinations):
        raise TravelUnavailable('provider_disabled')


class GoogleTransitProvider:
    name, enabled, timeout_seconds = 'google_transit', True, 8

    def __init__(self, api_key, transport=None, clock=None):
        if not isinstance(api_key, str) or not api_key.strip():
            raise ValueError('A server Routes credential is required')
        self._api_key = api_key
        self._transport = transport  # Existing httpx MockTransport, never a client-supplied endpoint.
        self._clock = clock or (lambda: datetime.now(timezone.utc))

    @observe('transit')
    async def durations(self, origin, destinations):
        origin = _validate_inputs(origin, destinations)
        now = self._clock()
        if not isinstance(now, datetime) or now.tzinfo is None:
            raise ValueError('An aware server departure time is required')
        departure = now.astimezone(timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z')
        body = {
            'origins': [{'waypoint': {'location': {'latLng': {'latitude': origin[0], 'longitude': origin[1]}}}}],
            'destinations': [{'waypoint': d.waypoint()} for d in destinations],
            'travelMode': 'TRANSIT', 'departureTime': departure,
            'languageCode': 'ja-JP', 'regionCode': 'jp',
        }
        try:
            # HTTP per-operation deadlines plus an absolute total bound, including streaming.
            async with asyncio.timeout(self.timeout_seconds):
                async with httpx.AsyncClient(timeout=httpx.Timeout(self.timeout_seconds, connect=3), transport=self._transport, follow_redirects=False) as client:
                    async with client.stream('POST', MATRIX_ENDPOINT, json=body, headers={
                        'X-Goog-Api-Key': self._api_key, 'X-Goog-FieldMask': MATRIX_FIELDS,
                    }) as response:
                        if response.status_code != 200:
                            raise TravelUnavailable('quota_limited' if response.status_code == 429 else 'provider_error')
                        data = bytearray()
                        async for chunk in response.aiter_bytes():
                            if len(data)+len(chunk) > MAX_RESPONSE_BYTES:
                                raise TravelUnavailable('invalid_response')
                            data.extend(chunk)
                        payload = json.loads(data)
            return _parse_matrix(payload, destinations, departure)
        except (httpx.TimeoutException, TimeoutError):
            raise TravelUnavailable('timeout') from None
        except TravelUnavailable:
            raise
        except httpx.HTTPError:
            raise TravelUnavailable('provider_error') from None
        except (ValueError, TypeError, KeyError, IndexError, AttributeError):
            raise TravelUnavailable('invalid_response') from None


def get_travel_provider():
    key = os.getenv('GOOGLE_MAPS_ROUTES_API_KEY', '').strip()
    enabled = os.getenv('HEALINGPATH_ROUTES_ENABLED', 'true').lower() == 'true'
    return GoogleTransitProvider(key) if key and enabled else DisabledTravelProvider()
