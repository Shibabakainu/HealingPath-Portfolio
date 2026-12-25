"""Offline production-page harness; never enabled by production environment flags.

python -B -m uvicorn --app-dir tests journey_browser_api:app --port 8000 --no-access-log
All origins are synthetic. The harness retains counters only, never coordinates.
"""
import asyncio

from pydantic import BaseModel
from text_browser_api import app
from healingpath.journey import get_browser_map_config
from healingpath.route_provider import RouteEstimate, RouteUnavailable, get_route_provider


def encode(points):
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
    return ''.join(result)


class BrowserRoutes:
    name, enabled, timeout_seconds = 'fake', True, .8
    calls, scenario, duration, map_key = 0, 'success', 600, True

    async def route(self, origin, destination):
        self.calls += 1
        scenario, duration = self.scenario, self.duration
        if scenario == 'delayed':
            await asyncio.sleep(.5)
        if scenario == 'timeout':
            await asyncio.sleep(2)
        if scenario in ('no_route', 'provider_error'):
            raise RouteUnavailable(scenario)
        if scenario == 'malformed':
            return RouteEstimate(-1, float('nan'), 'bad')
        return RouteEstimate(1200, duration, encode([origin, destination]))


fake = BrowserRoutes()
app.dependency_overrides[get_route_provider] = lambda: fake
app.dependency_overrides[get_browser_map_config] = lambda: {
    'browser_api_key': 'offline-browser-fixture' if fake.map_key else None,
    'map_id': 'DEMO_MAP_ID',
}


class Scenario(BaseModel):
    scenario: str = 'success'
    duration: float = 600
    enabled: bool = True
    map_key: bool = True


@app.post('/api/test-journey')
def configure(value: Scenario):
    assert value.scenario in ('success', 'delayed', 'timeout', 'no_route', 'provider_error', 'malformed')
    fake.scenario, fake.duration, fake.enabled, fake.map_key = value.scenario, value.duration, value.enabled, value.map_key
    return {'provider': 'offline-journey', 'calls': fake.calls}


@app.get('/api/test-journey')
def identity():
    return {'provider': 'offline-journey', 'calls': fake.calls}
