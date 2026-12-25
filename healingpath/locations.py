"""Trusted public station presets and documented transit access targets.

These points are not participant locations. New arrival records intentionally
use official, specific access names as address waypoints rather than recycling
the expansion catalog's unreviewed facility/summit coordinates. They do not
grant internal walking-route readiness or change existing Journey policy.
"""
import json
from pathlib import Path
from typing import Annotated, Literal
from urllib.parse import urlencode

from pydantic import Field, model_validator

from .expansion_catalog import Bilingual, Https, Record

DATA = Path(__file__).resolve().parent.parent / 'data'
Region = Literal['kobe', 'osaka', 'tokyo']


class Origin(Record):
    origin_id: Annotated[str, Field(pattern=r'^[a-z][a-z0-9-]+$')]
    label: Bilingual
    region: Region
    region_label: Bilingual
    latitude: Annotated[float, Field(ge=-90, le=90, allow_inf_nan=False)]
    longitude: Annotated[float, Field(ge=-180, le=180, allow_inf_nan=False)]
    kind: Literal['public_station_reference']
    official_url: Https
    coordinate_source_url: Https
    coordinate_source_revision: Annotated[int, Field(gt=0)]
    coordinate_precision_degrees: Annotated[float, Field(gt=0, allow_inf_nan=False)] | None
    checked_on: Literal['2026-11-09']

    @model_validator(mode='after')
    def regional_coordinate(self):
        tokyo = self.region == 'tokyo'
        if not ((35.5 <= self.latitude <= 36 and 138.9 <= self.longitude <= 140) if tokyo else
                (34.3 <= self.latitude <= 35.2 and 134.9 <= self.longitude <= 135.9)):
            raise ValueError('Station coordinate is outside its stated region')
        return self


class AddressWaypoint(Record):
    # Server-owned data only. No arbitrary user-text geocoding is provided.
    address: Annotated[str, Field(min_length=5, max_length=240)]


class Arrival(Record):
    spot_id: Annotated[str, Field(pattern=r'^(tokyo|osaka)-[a-z0-9-]+$')]
    label: Bilingual
    region: Literal['tokyo', 'osaka']
    kind: Literal['public_entrance', 'station_access', 'bus_stop_access']
    waypoint: AddressWaypoint
    official_access_url: Https
    notes: Bilingual
    remaining_access: Bilingual
    checked_on: Literal['2026-11-09']
    verification: Literal['OFFICIAL_ACCESS_IDENTITY']
    internal_route_ready: Literal[False]

    @model_validator(mode='after')
    def identity(self):
        if not self.spot_id.startswith(self.region+'-'):
            raise ValueError('Arrival ID and region disagree')
        return self

    @property
    def external_url(self) -> str:
        """External directions identify only the approved public access target."""
        return 'https://www.google.com/maps/dir/?'+urlencode({
            'api': '1', 'destination': self.waypoint.address, 'travelmode': 'transit',
        })


class OriginRegistry(Record):
    schema_version: Literal['public-origin-registry-v1']
    origins: Annotated[list[Origin], Field(min_length=13)]

    @model_validator(mode='after')
    def unique(self):
        if len({o.origin_id for o in self.origins}) != len(self.origins):
            raise ValueError('Duplicate origin ID')
        return self


class ArrivalRegistry(Record):
    schema_version: Literal['transit-access-targets-v1']
    arrivals: list[Arrival]

    @model_validator(mode='after')
    def unique(self):
        if len({a.spot_id for a in self.arrivals}) != len(self.arrivals):
            raise ValueError('Duplicate arrival spot ID')
        return self


def load_origins(path: Path = DATA/'origin_registry.json') -> dict[str, Origin]:
    parsed = OriginRegistry.model_validate(json.loads(path.read_text(encoding='utf-8')))
    return {o.origin_id: o for o in parsed.origins}


def load_arrivals(path: Path = DATA/'discovery_arrivals.json') -> dict[str, Arrival]:
    parsed = ArrivalRegistry.model_validate(json.loads(path.read_text(encoding='utf-8')))
    return {a.spot_id: a for a in parsed.arrivals}


ORIGINS = load_origins()
ARRIVALS = load_arrivals()


def origins() -> tuple[Origin, ...]:
    return tuple(ORIGINS.values())


def origin_for(origin_id: str) -> Origin | None:
    return ORIGINS.get(origin_id)


def arrival_for(spot_id: str) -> Arrival | None:
    return ARRIVALS.get(spot_id)
