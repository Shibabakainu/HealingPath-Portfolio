"""Validated, provisional destinations. Deliberately not a scoring dataset.

There is no conversion to Spot: origin-aware travel and entrance review must
precede activation. Unknown fields (including legacy travel times) are rejected.
"""
import json
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

DATA_PATH = Path(__file__).resolve().parent.parent / 'data' / 'spot_expansion_catalog.json'
Text = Annotated[str, Field(min_length=1)]
Https = Annotated[str, Field(pattern=r'^https://[^\s]+$')]


class Record(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True, frozen=True)


class Bilingual(Record):
    ja: Text
    en: Text


class Reference(Record):
    title: Text
    url: Https
    checked_on: Annotated[str, Field(pattern=r'^\d{4}-\d{2}-\d{2}$')]


class Location(Record):
    latitude: Annotated[float, Field(ge=-90, le=90, allow_inf_nan=False)]
    longitude: Annotated[float, Field(ge=-180, le=180, allow_inf_nan=False)]
    kind: Literal['FACILITY_REFERENCE_NOT_ENTRANCE']
    identity: Text
    wikidata_id: Annotated[str, Field(pattern=r'^Q[1-9][0-9]*$')]
    source_url: Https
    source_revision: Annotated[int, Field(gt=0)]
    source_precision_degrees: Annotated[float, Field(gt=0, allow_inf_nan=False)]
    notes: Bilingual


class ExpansionSpot(Record):
    spot_id: Annotated[str, Field(pattern=r'^(tokyo|osaka)-[a-z0-9-]+$')]
    name: Bilingual
    description: Bilingual
    region: Literal['tokyo', 'osaka']
    prefecture: Literal['JP-13', 'JP-27']
    location: Location
    greenery: float
    water: float
    tree_density: float
    quietness: float
    openness: float
    difficulty: Annotated[int, Field(ge=1, le=10)]
    difficulty_notes: Bilingual
    annotation_notes: Bilingual
    access_caveats: Bilingual
    references: Annotated[list[Reference], Field(min_length=1)]
    researcher_review: Literal['PROVISIONAL']
    activation_status: Literal['STAGED_ORIGIN_REQUIRED']
    canonical_ranking_active: Literal[False]
    internal_route_ready: Literal[False]

    @field_validator('greenery', 'water', 'tree_density', 'quietness', 'openness', mode='before')
    @classmethod
    def quarter_scale(cls, value):
        if type(value) not in (int, float) or value not in (0, .25, .5, .75, 1):
            raise ValueError('Environmental annotations must use the quarter scale')
        return value

    @model_validator(mode='after')
    def regional_identity(self):
        tokyo = self.region == 'tokyo'
        if self.prefecture != ('JP-13' if tokyo else 'JP-27') or not self.spot_id.startswith(self.region+'-'):
            raise ValueError('Region, prefecture and stable ID disagree')
        lat, lon = self.location.latitude, self.location.longitude
        # Broad regional sanity check; this does not approve a routing entrance.
        if not ((35.5 <= lat <= 36 and 138.9 <= lon <= 140) if tokyo else
                (34.3 <= lat <= 35.2 and 135.1 <= lon <= 135.9)):
            raise ValueError('Reference point outside the stated region')
        if self.location.source_url != 'https://www.wikidata.org/wiki/'+self.location.wikidata_id:
            raise ValueError('Location source must identify the recorded entity')
        return self


class ExpansionCatalog(Record):
    schema_version: Literal['staged-destinations-v1']
    reference_conditions: Bilingual
    annotation_method: Bilingual
    spots: Annotated[list[ExpansionSpot], Field(min_length=1)]

    @model_validator(mode='after')
    def unique_ids(self):
        ids = [spot.spot_id for spot in self.spots]
        if len(ids) != len(set(ids)):
            raise ValueError('Duplicate expansion spot ID')
        return self


def load_expansion_catalog(path: Path = DATA_PATH) -> ExpansionCatalog:
    """Read in file order, without network access or active-dataset mutation."""
    return ExpansionCatalog.model_validate(json.loads(path.read_text(encoding='utf-8')))
