# HealingPath

[Live demo](https://healing-path.onrender.com/) · [日本語](README.ja.md) · [How ranking works](docs/recommendation.md) · [API examples](docs/api.md)

**A bilingual nature recommender for days when energy, time and preferences change.** I built HealingPath as a master's research project at Kobe Institute of Computing. It covers 30 places across Kobe/Hanshin, Osaka and Tokyo, with 13 departure stations.

[![HealingPath homepage with the guest entry point](screenshots/home-en.png)](https://healing-path.onrender.com/)

## Try a short visit

Choose **Discover nature** to start without an account. Pick a departure station, set your stress, fatigue and preference for company, then inspect a suggested place. Check the access point and choose a 5, 15 or 30 minute activity. You can stop at any time.

| Check in | Follow an activity | Reflect |
| --- | --- | --- |
| [![Current state](screenshots/check-in.png)](screenshots/check-in.png) | [![Activity checklist](screenshots/activity-checklist.png)](screenshots/activity-checklist.png) | [![Reflection](screenshots/reflection.png)](screenshots/reflection.png) |

Register with a username to try saved profiles and experience history. Guest reflections stay outside the account database. Feedback can adjust preferences with consent in the supported Kobe reference flow. Station-based experiences have separate history records and do not train that preference model.

## What changes the ranking?

For one example check-in, Okusuma Park scores **0.982** on environmental similarity, slightly ahead of Sorakuen Garden at **0.975**. Once the reference journey time and difficulty are included, Sorakuen ranks first. [Reproduce the calculation](docs/recommendation.md) and see why an unavailable travel time is handled separately.

| Engineering decision | Implementation |
| --- | --- |
| Explain each result with a deterministic score | [Python ranking](healingpath/recommendation.py) · [Explanations](healingpath/explanation.py) |
| Keep the original research comparison reproducible while supporting other origins | [Station discovery](healingpath/discovery.py) · [Location registry](healingpath/locations.py) |
| Separate explicit device location from the station used for ranking | [Access map](access-map.js) · [Directions](directions.js) |
| Restore the journey across browser navigation while discarding GPS state | [Navigation](navigation-state.js) · [Experience snapshots](healingpath/experiences.py) |
| Keep voluntary feedback separate from profile edits | [Personalization](healingpath/personalization.py) · [Rules](healingpath/personalization_rules.py) |

## Run locally

Use Python 3.11 and Git. The default launcher needs no API keys or Node.js. Activate the virtual environment with the command for your shell.

```sh
git clone https://github.com/Shibabakainu/HealingPath-Portfolio.git
cd HealingPath-Portfolio
python -m venv .venv
```

| Windows PowerShell | macOS / Linux |
| --- | --- |
| `.\.venv\Scripts\Activate.ps1` | `source .venv/bin/activate` |

```sh
python -m pip install -r requirements.txt
python -m scripts.run_local
```

Open **[127.0.0.1:8000](http://127.0.0.1:8000/)**. The launcher rebuilds the approved frontend in `build/public`, initializes a new local SQLite file at `runtime/portfolio.sqlite3` on first use and preserves it on restart. Stop with Ctrl+C.

With providers off, the research reference uses its fixed estimates. Station searches show environmental matches with unverified travel times. Embedded Google Maps, live routing and text analysis require [optional configuration](docs/architecture.md#optional-providers).

## Architecture and tests

FastAPI and Pydantic serve the API. SQLAlchemy and Alembic manage SQLite. The responsive Japanese and English interfaces use HTML, CSS and vanilla JavaScript. See the [architecture and test guide](docs/architecture.md).

```sh
python -m pip install -r requirements-dev.txt -c deploy/requirements.lock
python -m pytest -q
```

The repository contains the runnable application, location catalogs and synthetic test fixtures. It contains no participant database or survey responses. The hosted demo is maintained separately.

## Research scope

HealingPath explores whether people can find a suitable nature experience at their own pace. Environmental annotations and heuristic weights are provisional. Software tests establish implementation behavior only. The prototype offers no clinical assessment or treatment. Check current access conditions with the relevant site operator.

[Image credits and licenses](docs/spot_image_sources.md) · [Location evidence](docs/journey_metadata_review.md) · [OpenStreetMap contributors](https://www.openstreetmap.org/copyright)
