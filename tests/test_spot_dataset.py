from healingpath.sample_spots import SAMPLE_SPOTS, load_spot_records


ANNOTATION_DIMENSIONS = ("greenery", "water", "tree_density", "quietness", "openness")
ALLOWED_ANNOTATION_VALUES = {0.00, 0.25, 0.50, 0.75, 1.00}


def test_kobe_hanshin_dataset_loads_with_at_least_fifteen_spots() -> None:
    records = load_spot_records()

    assert len(records) >= 15
    assert len(SAMPLE_SPOTS) == len(records)


def test_spot_ids_are_unique_and_required_text_fields_exist() -> None:
    records = load_spot_records()
    spot_ids = [record["spot_id"] for record in records]

    assert len(spot_ids) == len(set(spot_ids))
    for record in records:
        for field in ("spot_name", "description", "area", "annotation_notes", "source_notes"):
            assert isinstance(record[field], str)
            assert record[field].strip()


def test_environmental_annotations_use_the_protocol_scale() -> None:
    for record in load_spot_records():
        for dimension in ANNOTATION_DIMENSIONS:
            assert record[dimension] in ALLOWED_ANNOTATION_VALUES
            assert 0 <= record[dimension] <= 1


def test_travel_time_and_difficulty_are_valid_for_each_spot() -> None:
    for record in load_spot_records():
        assert record["travel_time_min"] >= 0
        assert 1 <= record["difficulty"] <= 10
