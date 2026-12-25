"""Print descriptive diagnostics for the active HealingPath spot dataset."""

import json
import math
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path

DATA_PATH = Path(__file__).resolve().parent.parent / "data" / "spots.json"
DIMENSIONS = ("greenery", "water", "tree_density", "quietness", "openness")
ANNOTATION_VALUES = (0.00, 0.25, 0.50, 0.75, 1.00)


def load_records() -> list[dict[str, object]]:
    """Load and validate the active JSON dataset for diagnostic use."""
    with DATA_PATH.open(encoding="utf-8") as dataset_file:
        records = json.load(dataset_file)
    if not isinstance(records, list) or not records:
        raise ValueError("Dataset must be a non-empty JSON list.")

    for record in records:
        if not isinstance(record, dict):
            raise ValueError("Each dataset item must be a JSON object.")
        for dimension in DIMENSIONS:
            value = record.get(dimension)
            if value not in ANNOTATION_VALUES:
                raise ValueError(
                    f"Invalid {dimension!r} value for {record.get('spot_id', '<unknown>')}: {value!r}"
                )
        if not isinstance(record.get("spot_name"), str):
            raise ValueError("Each record must have a string spot_name.")
    return records


def vector_for(record: dict[str, object]) -> tuple[float, ...]:
    """Return one five-dimensional spot vector and reject a zero vector clearly."""
    vector = tuple(float(record[dimension]) for dimension in DIMENSIONS)
    if not any(vector):
        raise ValueError(f"Zero environmental vector: {record['spot_name']}")
    return vector


def cosine_similarity(left: tuple[float, ...], right: tuple[float, ...]) -> float:
    """Calculate cosine similarity after the zero-vector check in vector_for."""
    left_norm = math.sqrt(sum(value * value for value in left))
    right_norm = math.sqrt(sum(value * value for value in right))
    if left_norm == 0 or right_norm == 0:
        raise ValueError("Cannot calculate cosine similarity for a zero vector.")
    return sum(a * b for a, b in zip(left, right)) / (left_norm * right_norm)


def print_distributions(records: list[dict[str, object]]) -> None:
    print("Environmental annotation distributions")
    for dimension in DIMENSIONS:
        counts = Counter(float(record[dimension]) for record in records)
        values = ", ".join(f"{value:.2f}: {counts[value]}" for value in ANNOTATION_VALUES)
        print(f"  {dimension}: {values}")


def print_similarity_diagnostics(records: list[dict[str, object]]) -> None:
    named_vectors = [(str(record["spot_name"]), vector_for(record)) for record in records]
    pairs = [
        (cosine_similarity(left_vector, right_vector), left_name, right_name)
        for (left_name, left_vector), (right_name, right_vector) in combinations(named_vectors, 2)
    ]
    if not pairs:
        raise ValueError("At least two spot vectors are required for pairwise similarity.")

    similarities = [similarity for similarity, _, _ in pairs]
    print("\nPairwise cosine similarity")
    print(f"  spot pairs: {len(pairs)}")
    print(f"  mean: {sum(similarities) / len(similarities):.6f}")
    print(f"  minimum: {min(similarities):.6f}")
    print(f"  maximum (excluding self): {max(similarities):.6f}")
    print(f"  pairs >= 0.95: {sum(value >= 0.95 for value in similarities)}")
    print(f"  pairs >= 0.90: {sum(value >= 0.90 for value in similarities)}")
    print("  five most similar pairs:")
    for similarity, left_name, right_name in sorted(pairs, reverse=True)[:5]:
        print(f"    {similarity:.6f} | {left_name} <-> {right_name}")

    grouped = defaultdict(list)
    for name, vector in named_vectors:
        grouped[vector].append(name)
    duplicate_groups = [names for names in grouped.values() if len(names) > 1]
    print("  exact duplicate environmental vectors:")
    print(f"    groups: {len(duplicate_groups)}")
    if duplicate_groups:
        for names in duplicate_groups:
            print(f"    {', '.join(names)}")
    else:
        print("    none")


def main() -> None:
    records = load_records()
    print(f"Total spots: {len(records)}")
    print_distributions(records)
    print_similarity_diagnostics(records)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, json.JSONDecodeError) as error:
        print(f"Dataset diagnostic error: {error}")
        raise SystemExit(1)
