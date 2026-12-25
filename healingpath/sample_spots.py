"""Load the local, manually annotated Kobe/Hanshin prototype dataset."""

import json
from dataclasses import dataclass
from pathlib import Path

from .models import Spot

DATA_PATH = Path(__file__).resolve().parent.parent / "data" / "spots.json"


@dataclass(frozen=True)
class SampleSpot:
    """A scored spot plus research metadata not used by the algorithm."""

    spot: Spot
    description: str
    area: str
    annotation_notes: str
    source_notes: str


def load_spot_records(path: Path = DATA_PATH) -> list[dict[str, object]]:
    """Read the version-controlled local dataset without external services."""
    with path.open(encoding="utf-8") as dataset_file:
        records = json.load(dataset_file)
    if not isinstance(records, list):
        raise ValueError("The spot dataset must contain a JSON list.")
    return records


def load_sample_spots(path: Path = DATA_PATH) -> tuple[SampleSpot, ...]:
    """Convert local JSON records into the existing Spot objects for ranking."""
    sample_spots = []
    for record in load_spot_records(path):
        sample_spots.append(
            SampleSpot(
                spot=Spot(
                    spot_id=str(record["spot_id"]),
                    spot_name=str(record["spot_name"]),
                    greenery=float(record["greenery"]),
                    water=float(record["water"]),
                    tree_density=float(record["tree_density"]),
                    quietness=float(record["quietness"]),
                    openness=float(record["openness"]),
                    # Kept for compatibility: this currently means prototype travel time.
                    distance_min=float(record["travel_time_min"]),
                    difficulty=int(record["difficulty"]),
                ),
                description=str(record["description"]),
                area=str(record["area"]),
                annotation_notes=str(record["annotation_notes"]),
                source_notes=str(record["source_notes"]),
            )
        )
    return tuple(sample_spots)


SAMPLE_SPOTS = load_sample_spots()
