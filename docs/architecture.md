# Architecture and verification

```mermaid
flowchart LR
    UI[Japanese / English web UI] --> API[FastAPI]
    API --> Ref[Kobe reference]
    API --> D[Station discovery]
    D -->|Optional transit estimates| Routes[Google Routes]
    Ref --> R[Python ranking]
    D --> R
    D -->|Unknown travel| E[Environmental matches]
    API -->|Optional text signals| T[OpenAI]
    API --> S[SQLAlchemy / SQLite]
    UI -->|Explicit directions| M[Google Maps]
```

### Request boundaries

- [The launcher](../scripts/run_local.py) builds an allowlisted frontend and serves it on the same origin as the API. It runs on loopback only. The Render template is a deployment test fixture and is unnecessary for local use.
- [Authentication](../healingpath/auth.py) uses opaque sessions, CSRF tokens and origin checks. The local launcher sets a development cookie for loopback HTTP. Production expects HTTPS.
- [Experience snapshots](../healingpath/experience_schemas.py) store structured state for registered accounts. [Station snapshots](../healingpath/discovery_experiences.py) identify the departure station by ID. A browser location selected for directions is temporary. Opening external directions can send the selected origin to Google.
- [The reference catalog](../data/spots.json) retains 18 Kobe/Hanshin destinations. [Osaka and Tokyo](../data/spot_expansion_catalog.json) add six each. The [station registry](../data/origin_registry.json) and [arrival data](../data/discovery_arrivals.json) distinguish public access points from the activities inside each site.

## Optional providers

Set environment variables in your shell, then start with `python -m scripts.run_local --with-providers`. See [the example configuration](../.env.example). The launcher ignores provider keys by default and does not read dotenv files.

| Feature | Settings |
| --- | --- |
| Text interpretation | `HEALINGPATH_TEXT_ANALYSIS_ENABLED=true`, `HEALINGPATH_LLM_PROVIDER=openai`, `HEALINGPATH_LLM_MODEL`, `OPENAI_API_KEY` |
| Route estimates | `HEALINGPATH_ROUTES_ENABLED=true`, `GOOGLE_MAPS_ROUTES_API_KEY` |
| Map widget | Separate browser key `GOOGLE_MAPS_BROWSER_API_KEY`, optional `GOOGLE_MAPS_MAP_ID` |

The browser key is visible to the client. Restrict it to the intended referrer and API. Keep server keys private. External requests can incur charges and transmit inputs such as free text or routing endpoints. Use synthetic inputs for evaluation.

## Verify locally

Python 3.11, with the virtual environment activated from the repository root.

```sh
python -m pip install -r requirements-dev.txt -c deploy/requirements.lock
python -m pytest -q
```

The deployment test compares installed versions with the lock, so use a fresh environment with those constraints for exact parity. Unit and API tests use temporary databases and provider doubles.

For frontend tests use Node.js 18.17 or newer. No npm install is needed.

```sh
node --test tests/*.cjs
```

In PowerShell, expand the filenames explicitly.

```powershell
$files = Get-ChildItem tests/*.cjs | Select-Object -ExpandProperty FullName
node --test $files
```

### Optional browser acceptance

The browser scripts use a temporary Chrome profile and assume a standard Windows Chrome installation. From the repository root, start the following servers in two separate terminals with the virtual environment active.

```sh
python -m scripts.serve_frontend
```

```sh
python -m uvicorn --app-dir tests origin_browser_api:app --host 127.0.0.1 --port 8001 --no-access-log --no-proxy-headers
```

Run these in a third terminal, then stop both test servers with Ctrl+C.

```sh
node scripts/verify_username_ui.cjs
node scripts/verify_acceptance_a4.cjs
```

The test API exposes synthetic controls for local use only. The browser checks include username registration, guest and registered journeys, location permission handling, route links, reload and logout. Google Maps and geolocation use test doubles. These checks do not verify live provider responses.
