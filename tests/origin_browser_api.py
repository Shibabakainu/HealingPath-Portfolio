"""Offline-only regional provider harness; never deploy or select via runtime flags."""
from datetime import datetime, timezone
from auth_browser_api import app
from healingpath.travel_provider import get_travel_provider, TransitEstimate, TransitMatrix, TravelUnavailable
from healingpath.security import admission


class BrowserTransit:
    name, enabled, timeout_seconds = 'fake', True, .5
    calls, elements, scenario = 0, 0, 'success'

    async def durations(self, origin, destinations):
        self.calls += 1
        self.elements += len(destinations)
        if self.scenario in ('timeout', 'quota_limited', 'provider_error'):
            raise TravelUnavailable(self.scenario)
        if self.scenario == 'unavailable':
            raise TravelUnavailable('provider_disabled')
        estimates, failures = {}, {}
        for index, destination in enumerate(destinations):
            if self.scenario == 'partial' and index % 2:
                failures[destination.spot_id] = 'no_route'
            else:
                # Different public registry origins produce different deterministic
                # durations, not a claimed geographic/service-time measurement.
                minutes = (10 if origin[1] < 136 else 25 if origin[1] < 139.7 else 40)+index
                if self.scenario == 'long':
                    minutes = 600+index
                estimates[destination.spot_id] = TransitEstimate(minutes*60, 1000+index*100)
        return TransitMatrix(estimates, failures,
            datetime.now(timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z'))


fake = BrowserTransit()
app.dependency_overrides[get_travel_provider] = lambda: fake


@app.get('/api/test-transit')
def identity():
    return dict(provider='offline-transit', calls=fake.calls, elements=fake.elements, scenario=fake.scenario)


@app.post('/api/test-transit')
def configure(body: dict):
    assert body.get('scenario', 'success') in ('success', 'partial', 'unavailable', 'timeout', 'quota_limited', 'provider_error', 'long', 'disabled')
    fake.scenario = body.get('scenario', 'success')
    fake.enabled = fake.scenario != 'disabled'
    admission.reset()  # Isolated test fixture only; not a production endpoint.
    return identity()
