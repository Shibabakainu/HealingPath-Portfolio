"""Offline Google TRANSIT contract tests. Every HTTP request uses MockTransport."""
import asyncio
from datetime import datetime, timedelta, timezone
import json

import httpx
import pytest

from healingpath.travel_provider import (
    DisabledTravelProvider, GoogleTransitProvider, MATRIX_ENDPOINT, MATRIX_FIELDS,
    MAX_DESTINATIONS, MAX_RESPONSE_BYTES, MatrixDestination, TransitEstimate,
    TravelUnavailable, get_travel_provider,
)

ORIGIN = (35.681236, 139.767125)  # Synthetic public station-area test point, not participant GPS.
DESTINATIONS = (
    MatrixDestination('park-one', 35.68, 139.7),
    MatrixDestination('park-two', address='Verified park gate, Tokyo, Japan'),
    MatrixDestination('park-three', 35.7, 139.8),
)
NOW = datetime(2026, 11, 9, 12, 30, tzinfo=timezone(timedelta(hours=9)))


def element(index=0, duration='1234.5s', **changes):
    return {'originIndex': 0, 'destinationIndex': index, 'status': {},
            'condition': 'ROUTE_EXISTS', 'duration': duration,
            'distanceMeters': 2000, **changes}


def provider(payload=None, status=200, handler=None):
    # Raw encoding deliberately permits malformed NaN/Infinity fixtures so the
    # adapter, rather than httpx's outgoing JSON encoder, validates them.
    handler = handler or (lambda request: httpx.Response(status, content=json.dumps(payload).encode(), headers={'Content-Type': 'application/json'}))
    return GoogleTransitProvider('synthetic-server-credential', transport=httpx.MockTransport(handler), clock=lambda: NOW)


def run(p, destinations=DESTINATIONS):
    return asyncio.run(p.durations(ORIGIN, destinations))


def test_exact_server_request_transit_masks_utc_departure_address_and_one_call():
    requests = []
    def handler(request):
        requests.append(request)
        assert request.method == 'POST' and str(request.url) == MATRIX_ENDPOINT
        assert request.headers['X-Goog-FieldMask'] == MATRIX_FIELDS
        assert request.headers['X-Goog-Api-Key'] == 'synthetic-server-credential'
        assert not request.url.query
        body = json.loads(request.content)
        assert body == {
            'origins': [{'waypoint': {'location': {'latLng': {'latitude': ORIGIN[0], 'longitude': ORIGIN[1]}}}}],
            'destinations': [{'waypoint': {'location': {'latLng': {'latitude': 35.68, 'longitude': 139.7}}}},
                             {'waypoint': {'address': 'Verified park gate, Tokyo, Japan'}},
                             {'waypoint': {'location': {'latLng': {'latitude': 35.7, 'longitude': 139.8}}}}],
            'travelMode': 'TRANSIT', 'departureTime': '2026-11-09T03:30:00Z',
            'languageCode': 'ja-JP', 'regionCode': 'jp',
        }
        assert not any(key in body for key in ('routingPreference', 'computeAlternativeRoutes', 'arrivalTime'))
        return httpx.Response(200, json=[element(2), element(0), element(1)])
    result = run(provider(handler=handler))
    assert len(requests) == 1 and result.departure_time == '2026-11-09T03:30:00Z'
    assert set(result.estimates) == {d.spot_id for d in DESTINATIONS} and not result.failures
    assert all(e.duration_seconds == 1234.5 and e.distance_meters == 2000 for e in result.estimates.values())


def test_partial_routes_remain_distinct_from_missing_and_quota_failures():
    result = run(provider([element(0), {'destinationIndex': 1, 'status': {}, 'condition': 'ROUTE_NOT_FOUND'}]))
    assert set(result.estimates) == {'park-one'}
    assert result.failures == {'park-two': 'no_route', 'park-three': 'missing_route'}
    result = run(provider([element(0), element(1, status={'code': 8, 'message': 'private provider detail'}), element(2, status={'code': 7})]))
    assert result.failures == {'park-two': 'quota_limited', 'park-three': 'provider_error'}
    assert 'private provider detail' not in repr(result)


def test_empty_matrix_is_unknown_not_zero_duration():
    result = run(provider([]))
    assert not result.estimates
    assert result.failures == {d.spot_id: 'missing_route' for d in DESTINATIONS}


@pytest.mark.parametrize('duration', ['0s', '-1s', 'NaNs', 'Infinitys', '1e3s', '1234', '', 12, True, None, '31536001s', '0.1234567891s'])
def test_invalid_duration_is_per_element_failure_and_never_numeric_zero(duration):
    result = run(provider([element(0, duration), element(1)]))
    assert result.failures['park-one'] == 'invalid_response'
    assert 'park-one' not in result.estimates and result.estimates['park-two'].duration_seconds == 1234.5


@pytest.mark.parametrize('changes', [
    {'distanceMeters': -1}, {'distanceMeters': 40_000_001}, {'distanceMeters': True},
    {'distanceMeters': float('nan')}, {'distanceMeters': float('inf')}, {'distanceMeters': '2000'},
    {'condition': 'UNSPECIFIED'}, {'condition': None}, {'status': None}, {'status': []},
    {'status': {'code': True}}, {'status': {'code': '0'}},
])
def test_invalid_element_does_not_discard_other_valid_routes(changes):
    result = run(provider([element(0, **changes), element(1)]))
    assert result.failures['park-one'] == 'invalid_response' and set(result.estimates) == {'park-two'}


def test_proto_zero_indices_and_optional_distance_supported():
    row = element()
    for key in ('originIndex', 'destinationIndex', 'distanceMeters', 'status'):
        row.pop(key)
    result = run(provider([row]))
    assert result.estimates['park-one'] == TransitEstimate(1234.5, None)


def test_duplicate_index_cannot_overwrite_valid_result():
    result = run(provider([element(0), element(0, duration='999s'), element(1)]))
    assert 'park-one' not in result.estimates and result.failures['park-one'] == 'invalid_response'
    assert result.estimates['park-two'].duration_seconds == 1234.5


@pytest.mark.parametrize('payload', [None, {}, {'routes': []}, True, ['wrong-type'],
    [element(3)], [element(-1)], [element(True)], [element(0, originIndex=1)],
    [element(0, originIndex=True)], [element(0)]*4])
def test_unmappable_or_invalid_top_level_responses_are_sanitized(payload):
    with pytest.raises(TravelUnavailable) as error:
        run(provider(payload))
    assert error.value.code == 'invalid_response' and str(error.value) == 'invalid_response'


@pytest.mark.parametrize('status,reason', [(401, 'provider_error'), (403, 'provider_error'), (429, 'quota_limited'), (503, 'provider_error'), (307, 'provider_error')])
def test_http_failure_never_retries_or_returns_body_headers_or_credentials(status, reason):
    requests = []
    def handler(request):
        requests.append(request)
        return httpx.Response(status, text='private response detail', headers={'Location': 'https://untrusted.invalid/'})
    with pytest.raises(TravelUnavailable) as error:
        run(provider(handler=handler))
    assert error.value.code == reason and str(error.value) == reason and len(requests) == 1


def test_body_size_json_and_transport_errors_are_bounded_and_sanitized():
    cases = [
        (lambda request: httpx.Response(200, content=b'['+b' '*MAX_RESPONSE_BYTES+b']'), 'invalid_response'),
        (lambda request: httpx.Response(200, content=b'not JSON'), 'invalid_response'),
    ]
    def timeout(request):
        raise httpx.ReadTimeout('private timeout details', request=request)
    def failed(request):
        raise httpx.ConnectError('private transport details', request=request)
    cases += [(timeout, 'timeout'), (failed, 'provider_error')]
    for handler, reason in cases:
        with pytest.raises(TravelUnavailable) as error:
            run(provider(handler=handler))
        assert error.value.code == reason and str(error.value) == reason


def test_absolute_timeout_cancels_transport_without_retry():
    calls, cancelled = [], []
    async def slow(request):
        calls.append(request)
        try:
            await asyncio.sleep(1)
        except asyncio.CancelledError:
            cancelled.append(True)
            raise
        return httpx.Response(200, json=[])
    p = provider(handler=slow)
    p.timeout_seconds = .02
    with pytest.raises(TravelUnavailable) as error:
        run(p)
    assert error.value.code == 'timeout' and len(calls) == len(cancelled) == 1


def test_one_region_element_cap_and_duplicates_rejected_before_http():
    calls = []
    def handler(request):
        calls.append(request)
        return httpx.Response(200, json=[])
    p = provider(handler=handler)
    destinations = tuple(MatrixDestination(f'park-{i}', 35.7, 139.7) for i in range(MAX_DESTINATIONS))
    run(p, destinations)
    assert len(calls) == 1 and len(json.loads(calls[0].content)['destinations']) == 18
    for values in ([], [destinations[0], destinations[0]], (*destinations, MatrixDestination('extra', 35.7, 139.7)), [object()]):
        with pytest.raises(ValueError):
            run(p, values)
    assert len(calls) == 1


@pytest.mark.parametrize('origin', [(float('nan'), 139), (35, float('inf')), (True, 139), (91, 139), (35, 181), ('35', 139), (35,), None])
def test_invalid_origins_rejected_before_http(origin):
    calls = []
    p = provider(handler=lambda request: calls.append(request))
    with pytest.raises(ValueError):
        asyncio.run(p.durations(origin, DESTINATIONS))
    assert not calls


@pytest.mark.parametrize('kwargs', [
    {'latitude': 35}, {'address': ''}, {'address': ' '}, {'address': 'x'*513},
    {'address': 'line\nbreak'}, {'address': True}, {'latitude': True, 'longitude': 139},
    {'latitude': float('inf'), 'longitude': 139}, {'latitude': 35, 'longitude': 181},
    {'latitude': 35, 'longitude': 139, 'address': 'address'},
])
def test_destinations_require_one_valid_coordinate_pair_or_verified_address(kwargs):
    with pytest.raises(ValueError):
        MatrixDestination('park-one', **kwargs)


def test_factory_reuses_existing_server_only_configuration(monkeypatch):
    monkeypatch.delenv('GOOGLE_MAPS_ROUTES_API_KEY', raising=False)
    monkeypatch.setenv('GOOGLE_MAPS_BROWSER_API_KEY', 'synthetic-browser-credential')
    monkeypatch.setenv('HEALINGPATH_ROUTES_ENABLED', 'true')
    assert isinstance(get_travel_provider(), DisabledTravelProvider)
    monkeypatch.setenv('GOOGLE_MAPS_ROUTES_API_KEY', 'synthetic-server-credential')
    assert isinstance(get_travel_provider(), GoogleTransitProvider)
    monkeypatch.setenv('HEALINGPATH_ROUTES_ENABLED', 'false')
    assert isinstance(get_travel_provider(), DisabledTravelProvider)
    with pytest.raises(TravelUnavailable) as error:
        run(get_travel_provider())
    assert error.value.code == 'provider_disabled'
