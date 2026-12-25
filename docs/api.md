# Local API examples

Start the local launcher as described in the [README](../README.md). Run this Python example in a second terminal with the same environment.

```python
import httpx

state = {"stress_level": 7, "cognitive_fatigue": 5, "social_need": -2}
with httpx.Client(base_url="http://127.0.0.1:8000") as client:
    reference = client.post("/api/recommendations", json={
        "state": state,
        "profile": {"green_pref": 0.75, "water_pref": 0.5, "open_pref": 0.25},
        "max_accept_min": 60,
    }).raise_for_status().json()
    for spot in reference["recommendations"][:3]:
        print(spot["spot_id"], round(spot["final_score"], 3))

    discovery = client.post("/api/discovery", json={
        "mode": "demo", "origin_id": "shinjuku",
        "destination_region": "tokyo", "state": state,
    }).raise_for_status().json()
    print(discovery["mode"])
```

With the default launcher, the output is

```text
sorakuen-garden 0.772
shukugawa-riverside-greenway 0.582
okusuma-park 0.54
environment_only
```

The second request uses the demo profile and a selected public station. Inspect `environmental_discovery` for the places returned without estimates. See [the calculation](recommendation.md) for the first request.

| Method and path | Purpose |
| --- | --- |
| GET /api/health · GET /api/ready | Process and database checks |
| GET /api/discovery/locations | Station presets and regions |
| GET /api/journey/config | Supported access points and map configuration |
| GET /api/auth/csrf | Bootstrap the browser session |
| POST /api/auth/register · POST /api/auth/login | Username and password authentication |
| GET /api/profile · PUT /api/profile | Read or revise personal preferences |
| POST /api/experiences · POST /api/experiences/discovery | Save a reference or station experience |
| GET /api/experiences | List experiences for the signed-in user |
| POST /api/experiences/{id}/feedback | Submit supported feedback |
| GET /api/personalization | View consent and learned adjustments |

For account requests, use the [browser client](../auth-client.js) to handle the session cookie, origin and CSRF token. The [auth tests](../tests/test_auth.py) demonstrate the same flow with synthetic users.
