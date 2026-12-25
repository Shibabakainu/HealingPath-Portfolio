"""Offline provider and production API tests. Origins are synthetic test inputs only."""

import asyncio
import json

import httpx
import pytest
from fastapi.testclient import TestClient

from healingpath.api import app
from healingpath.journey import DESTINATIONS, RuntimeDestination, get_browser_map_config, load_runtime_metadata
from healingpath.route_provider import (
    DisabledRouteProvider, GoogleRoutesProvider, RouteEstimate, RouteUnavailable,
    decode_polyline, get_route_provider,
)
from scripts.analyze_journey_metadata import CANDIDATE_PATH, read_json
from scripts.build_journey_metadata import OUTPUT, project_records


def encode_path(points):
    result, previous = [], (0, 0)
    for point in points:
        current = tuple(round(v * 1e5) for v in point)
        for value, old in zip(current, previous):
            delta = value - old
            value = ~(delta << 1) if delta < 0 else delta << 1
            while value >= 32:
                result.append(chr((32 | (value & 31)) + 63))
                value >>= 5
            result.append(chr(value + 63))
        previous = current
    return "".join(result)


INTERNAL = [d.spot_id for d in DESTINATIONS.values() if d.arrival]
FALLBACK = [d.spot_id for d in DESTINATIONS.values() if not d.arrival]
BODY = {"spot_id": "suma-rikyu-park", "origin": {"latitude": 34.65, "longitude": 135.11}, "mode": "walking", "max_accept_min": 10}
POLYLINE = encode_path([(34.65, 135.11), (34.65159, 135.11668)])


class FakeRoutes:
    name, enabled, timeout_seconds = "fake", True, 1

    def __init__(self):
        self.calls = []
        self.duration = 600
        self.failure = None
        self.delay = 0

    async def route(self, origin, destination):
        self.calls.append((origin, destination))
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.failure:
            raise self.failure
        return RouteEstimate(1200, self.duration, encode_path([origin, destination]))


@pytest.fixture
def setup_route():
    fake = FakeRoutes()
    app.dependency_overrides[get_route_provider] = lambda: fake
    try:
        yield TestClient(app), fake
    finally:
        app.dependency_overrides.pop(get_route_provider, None)


def test_runtime_projection_exactly_matches_approved_decisions():
    source = read_json(CANDIDATE_PATH)
    assert read_json(OUTPUT) == project_records(source)
    assert len(INTERNAL) == 6 and len(FALLBACK) == 12
    source_by_id = {r["spot_id"]: r for r in source}
    for runtime in read_json(OUTPUT):
        research = source_by_id[runtime["spot_id"]]
        assert research["runtime_policy_review_status"] == "RESEARCHER_APPROVED"
        if runtime["spot_id"] in INTERNAL:
            assert research["review_status"] == "RESEARCHER_APPROVED"
            for key in ("label", "latitude", "longitude", "type", "access_stage_type"):
                assert runtime["arrival"][key] == research["arrival_point"][key]
        else:
            assert "arrival" not in runtime
            assert not any(key in json.dumps(runtime) for key in ('"latitude"', '"longitude"'))


def test_runtime_loader_rejects_fallback_coordinate_injection():
    row = next(r for r in read_json(OUTPUT) if r["spot_id"] in FALLBACK)
    row["arrival"] = read_json(OUTPUT)[2]["arrival"]
    with pytest.raises(ValueError):
        RuntimeDestination.model_validate(row)


@pytest.mark.parametrize("spot_id", INTERNAL)
def test_six_internal_targets_resolve_destination_on_server(setup_route, spot_id):
    client, fake = setup_route
    response = client.post('/api/journey/route', json={**BODY, "spot_id": spot_id})
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok" and body["provider"] == "fake"
    assert body["mode"] == "walking" and "origin" not in body
    target = DESTINATIONS[spot_id].arrival
    assert fake.calls == [((34.65, 135.11), (target.latitude, target.longitude))]
    assert response.headers["cache-control"] == "no-store"
    assert "歩道" in body["limitations"][-1]


@pytest.mark.parametrize("spot_id", FALLBACK)
def test_twelve_fallback_destinations_never_call_provider(setup_route, spot_id):
    client, fake = setup_route
    response = client.post('/api/journey/route', json={**BODY, "spot_id": spot_id})
    assert response.json()["reason_code"] == "official_access_required"
    assert response.json()["status"] == "fallback"
    assert "arrival" not in response.json() and "encoded_polyline" not in response.json()
    assert fake.calls == []


@pytest.mark.parametrize("coordinate,value", [("latitude", 91), ("latitude", -91), ("longitude", 181), ("longitude", -181), ("latitude", True), ("longitude", "135.1"), ("latitude", None), ("latitude", float('nan')), ("latitude", float('inf')), ("longitude", -float('inf'))])
def test_invalid_coordinates_are_rejected_without_echo_or_provider(setup_route, coordinate, value):
    client, fake = setup_route
    body = {**BODY, "origin": {**BODY["origin"], coordinate: value}}
    response = client.post('/api/journey/route', content=json.dumps(body), headers={"Content-Type": "application/json"})
    assert response.status_code == 422 and fake.calls == []
    assert "input" not in response.text and "ctx" not in response.text
    assert response.headers["cache-control"] == "no-store"


@pytest.mark.parametrize("mode", ['transit', 'driving', 'bicycling', 'WALK', None])
def test_unsupported_modes_do_not_substitute_walking(setup_route, mode):
    client, fake = setup_route
    assert client.post('/api/journey/route', json={**BODY, "mode": mode}).status_code == 422
    assert fake.calls == []


@pytest.mark.parametrize("extra", [{"destination": {"latitude": 35, "longitude": 136}}, {"provider_url": "https://invalid.test"}, {"encoded_polyline": "??"}])
def test_client_cannot_override_destination_or_provider(setup_route, extra):
    client, fake = setup_route
    assert client.post('/api/journey/route', json={**BODY, **extra}).status_code == 422
    assert fake.calls == []


def test_unknown_spot_and_oversized_malformed_bodies(setup_route):
    client, fake = setup_route
    assert client.post('/api/journey/route', json={**BODY, "spot_id": "not-a-spot"}).status_code == 404
    for content, status in [('x' * 4097, 413), ('{malformed', 422)]:
        response = client.post('/api/journey/route', content=content, headers={"Content-Type": "application/json"})
        assert response.status_code == status and response.headers['cache-control'] == 'no-store'
    assert fake.calls == []


@pytest.mark.parametrize("duration,limit,status", [(599.9, 10, 'within_tolerance'), (600, 10, 'within_tolerance'), (600.1, 10, 'exceeds_tolerance'), (600, None, 'unknown'), (600, 1, 'exceeds_tolerance')])
def test_practicality_uses_exact_minutes_without_engine_multiplier(setup_route, duration, limit, status):
    client, fake = setup_route
    fake.duration = duration
    body = client.post('/api/journey/route', json={**BODY, 'max_accept_min': limit}).json()
    assert body['practicality']['status'] == status
    assert body['practicality'].get('user_limit_minutes') == limit


@pytest.mark.parametrize("limit", [0, -1, True, '10', float('inf'), float('nan')])
def test_bad_limits_are_rejected(setup_route, limit):
    client, fake = setup_route
    assert client.post('/api/journey/route', content=json.dumps({**BODY, 'max_accept_min': limit}), headers={'Content-Type':'application/json'}).status_code == 422
    assert fake.calls == []


@pytest.mark.parametrize('failure', [RouteUnavailable('no_route'), RouteUnavailable('provider_error'), RouteUnavailable('invalid_response'), RouteUnavailable('timeout'), RuntimeError('private-provider-detail')])
def test_provider_failure_is_sanitized_and_keeps_destination(setup_route, failure):
    client, fake = setup_route
    fake.failure = failure
    body = client.post('/api/journey/route', json=BODY).json()
    assert body['status'] == 'fallback' and body['spot_id'] == BODY['spot_id']
    assert body['official_access_url'].startswith('https://') and body['arrival']['label']
    assert 'private-provider-detail' not in json.dumps(body)
    assert 'distance_meters' not in body and 'encoded_polyline' not in body


def test_timeout_and_disabled_provider(setup_route):
    client, fake = setup_route
    fake.timeout_seconds = .01
    fake.delay = .1
    assert client.post('/api/journey/route', json=BODY).json()['reason_code'] == 'timeout'
    app.dependency_overrides[get_route_provider] = DisabledRouteProvider
    assert client.post('/api/journey/route', json=BODY).json()['reason_code'] == 'provider_disabled'


def test_separate_browser_key_config_never_exposes_server_key(setup_route, monkeypatch):
    client, _ = setup_route
    monkeypatch.setenv('GOOGLE_MAPS_ROUTES_API_KEY', 'server-test-credential')
    monkeypatch.setenv('GOOGLE_MAPS_BROWSER_API_KEY', 'browser-public-test')
    body = client.get('/api/journey/config').json()
    assert body['maps']['browser_api_key'] == 'browser-public-test'
    assert 'server-test-credential' not in json.dumps(body)
    monkeypatch.setenv('GOOGLE_MAPS_BROWSER_API_KEY', 'server-test-credential')
    response = client.get('/api/journey/config')
    assert response.json()['maps']['browser_api_key'] is None
    assert 'server-test-credential' not in response.text
    assert response.headers['cache-control'] == 'no-store'


def test_disabled_factory_and_narrow_cors(monkeypatch):
    monkeypatch.delenv('GOOGLE_MAPS_ROUTES_API_KEY', raising=False)
    assert isinstance(get_route_provider(), DisabledRouteProvider)
    client = TestClient(app)
    for origin, allowed in [('http://127.0.0.1:5500', True), ('https://unlisted.example', False)]:
        response = client.options('/api/journey/route', headers={'Origin':origin,'Access-Control-Request-Method':'POST','Access-Control-Request-Headers':'Content-Type'})
        assert ('access-control-allow-origin' in response.headers) is allowed


GOOD_GOOGLE = {'routes':[{'distanceMeters':1200,'duration':'600.25s','polyline':{'encodedPolyline':POLYLINE},'privateField':'server-test-credential'}]}


def test_google_success_uses_fixed_endpoint_walking_mask_and_sanitizes():
    def handler(request):
        assert str(request.url) == 'https://routes.googleapis.com/directions/v2:computeRoutes'
        assert request.headers['X-Goog-Api-Key'] == 'server-test-credential'
        assert request.headers['X-Goog-FieldMask'] == 'routes.distanceMeters,routes.duration,routes.polyline.encodedPolyline'
        assert json.loads(request.content)['travelMode'] == 'WALK'
        return httpx.Response(200, json=GOOD_GOOGLE)
    provider = GoogleRoutesProvider('server-test-credential', transport=httpx.MockTransport(handler))
    result = asyncio.run(provider.route((34.65,135.11),(34.65159,135.11668)))
    assert result == RouteEstimate(1200,600.25,POLYLINE)
    assert 'server-test-credential' not in repr(result)


@pytest.mark.parametrize('payload', [None, {'routes':[]}, {'routes':[{}]}, {'routes':[{'duration':'NaNs','distanceMeters':1,'polyline':{'encodedPolyline':POLYLINE}}]}, {'routes':[{'duration':'1s','distanceMeters':True,'polyline':{'encodedPolyline':POLYLINE}}]}, {'routes':[{'duration':'1s','distanceMeters':1,'polyline':{'encodedPolyline':'not a polyline'}}]}, {'routes':[{'duration':'1s','distanceMeters':1,'polyline':{'encodedPolyline':'~'*100}}]}])
def test_google_malformed_data_and_no_route_are_rejected(payload):
    provider = GoogleRoutesProvider('never-return-this', transport=httpx.MockTransport(lambda r:httpx.Response(200,json=payload)))
    with pytest.raises(RouteUnavailable):
        asyncio.run(provider.route((34.65,135.11),(34.65159,135.11668)))


@pytest.mark.parametrize('status', [400,403,429,500])
def test_google_http_errors_never_forward_provider_body(status):
    provider = GoogleRoutesProvider('never-return-this', transport=httpx.MockTransport(lambda r:httpx.Response(status,text='private provider error')))
    with pytest.raises(RouteUnavailable) as error:
        asyncio.run(provider.route((34.65,135.11),(34.65159,135.11668)))
    assert str(error.value) == 'provider_error'


def test_google_timeout():
    def timeout(request):
        raise httpx.ReadTimeout('private detail')
    provider = GoogleRoutesProvider('never-return-this', transport=httpx.MockTransport(timeout))
    with pytest.raises(RouteUnavailable) as error:
        asyncio.run(provider.route((34.65,135.11),(34.65159,135.11668)))
    assert str(error.value) == 'timeout'


def test_routing_does_not_mutate_recommendations(setup_route):
    client, _ = setup_route
    request = {'state':{'stress_level':7,'cognitive_fatigue':6,'social_need':0},'profile':{'green_pref':.7,'water_pref':.6,'open_pref':.5},'max_accept_min':60}
    before = client.post('/api/recommendations', json=request).json()
    client.post('/api/journey/route', json=BODY)
    assert client.post('/api/recommendations', json=request).json() == before
