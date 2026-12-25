"""Metadata review/policy checks only; no live routes or automatic approval."""

from copy import deepcopy

import pytest

from scripts.analyze_journey_metadata import (
    CANDIDATE_PATH, SPOTS_PATH, REVIEW_PATH, CAPABILITIES,
    ARRIVAL_TYPES, read_json, source_register, validate_records,
)


@pytest.fixture
def baseline():
    return read_json(CANDIDATE_PATH), read_json(SPOTS_PATH), REVIEW_PATH.read_text(encoding="utf-8")


def test_candidate_has_exact_scoring_join_and_controlled_capabilities(baseline):
    records, spots, review = baseline
    report = validate_records(records, spots, review)
    assert report["record_count"] == report["unique_ids"] == 18
    assert sum(report["capability_status_counts"].values()) == 18 * len(CAPABILITIES)
    assert report["draft_structure"] == "VALID_METADATA_POLICIES"
    assert report["runtime_ready"] is False
    assert not report["geographic_flags"]


def test_explicit_unresolved_points_are_valid_drafts_not_routing_ready(baseline):
    records, spots, review = baseline
    report = validate_records(records, spots, review)
    assert report["unresolved_coordinate_ids"]
    for record in records:
        if record["spot_id"] in report["unresolved_coordinate_ids"]:
            assert record["arrival_point"]["latitude"] is None
            assert record["arrival_point"]["longitude"] is None
            assert record["confidence"] == "LOW"


@pytest.mark.parametrize("value", [True, "34.7", float("nan"), float("inf"), -float("inf"), 91, -91, None])
def test_numeric_point_rejects_invalid_latitude_or_half_null_pair(baseline, value):
    records, spots, review = baseline
    record = next(r for r in records if r["arrival_point"]["latitude"] is not None)
    record["arrival_point"]["latitude"] = value
    with pytest.raises(ValueError):
        validate_records(records, spots, review)


@pytest.mark.parametrize("mutation", [
    "missing_record", "duplicate_id", "unknown_id", "name_mismatch", "approved",
    "arrival_approved", "extra_user_location", "extra_route_duration", "bad_date",
    "missing_source", "missing_coordinate_evidence", "extra_capability", "invalid_status",
    "unsupported_without_evidence", "supported_without_subarea", "unknown_coordinate_status",
    "missing_required_field", "invalid_arrival_type", "swapped_coordinates",
])
def test_malformed_or_out_of_scope_drafts_fail(baseline, mutation):
    records, spots, review = baseline
    r = records[0]
    a = r["arrival_point"]
    c = r["activity_capabilities"]["water_observation"]
    numeric = next(item["arrival_point"] for item in records if item["arrival_point"]["latitude"] is not None)
    if mutation == "missing_record":
        records.pop()
    elif mutation == "duplicate_id":
        records[-1]["spot_id"] = r["spot_id"]
    elif mutation == "unknown_id":
        r["spot_id"] = "not-in-scoring-dataset"
    elif mutation == "name_mismatch":
        r["spot_name"] = "Different place"
    elif mutation == "approved":
        r["review_status"] = "RESEARCHER_APPROVED"
    elif mutation == "arrival_approved":
        a["review_status"] = "FINAL"
    elif mutation == "extra_user_location":
        r["user_location"] = {"latitude": 34.7, "longitude": 135.2}
    elif mutation == "extra_route_duration":
        a["route_duration"] = 12
    elif mutation == "bad_date":
        r["evidence_checked_date"] = "2026-02-30"
    elif mutation == "missing_source":
        c["source_ids"] = ["S99"]
    elif mutation == "missing_coordinate_evidence":
        numeric["coordinate_evidence"]["source_ids"] = []
    elif mutation == "extra_capability":
        r["activity_capabilities"]["therapeutic_walk"] = deepcopy(c)
    elif mutation == "invalid_status":
        c["status"] = []
    elif mutation == "unsupported_without_evidence":
        c["status"] = "unsupported"
        c["source_ids"] = []
    elif mutation == "supported_without_subarea":
        c["area_scope"] = "UNRESOLVED"
    elif mutation == "unknown_coordinate_status":
        a["coordinate_status"] = []
    elif mutation == "missing_required_field":
        del r["experience_area_note"]
    elif mutation == "invalid_arrival_type":
        a["type"] = []
    elif mutation == "swapped_coordinates":
        numeric["latitude"], numeric["longitude"] = numeric["longitude"], numeric["latitude"]
    with pytest.raises(ValueError):
        validate_records(records, spots, review)


def test_duplicate_and_nearby_coordinates_are_reported_not_automatically_rejected(baseline):
    records, spots, review = baseline
    points = [r for r in records if r["arrival_point"]["latitude"] is not None]
    first, second, third = points[:3]
    for key in ("latitude", "longitude"):
        second["arrival_point"][key] = first["arrival_point"][key]
        third["arrival_point"][key] = first["arrival_point"][key]
    third["arrival_point"]["latitude"] += 0.001
    report = validate_records(records, spots, review)
    assert [first["spot_id"], second["spot_id"]] in report["exact_duplicate_pairs"]
    assert any(set(pair["spot_ids"]) == {first["spot_id"], third["spot_id"]}
               for pair in report["nearby_pairs_within_250m"])


def test_geographic_outlier_is_a_sanity_flag_not_evidence_validation(baseline):
    records, spots, review = baseline
    point = next(r["arrival_point"] for r in records if r["arrival_point"]["latitude"] is not None)
    point["latitude"] = 40
    report = validate_records(records, spots, review)
    assert report["geographic_flags"]
    assert report["runtime_ready"] is False


def test_source_register_rejects_missing_fields_and_duplicate_ids(baseline):
    _, _, review = baseline
    with pytest.raises(ValueError):
        source_register(review.replace("- Checked: 2026-10-18", "- Checked: invalid", 1))
    with pytest.raises(ValueError):
        source_register(review + "\n### S01\n\n- Title: Duplicate\n")


@pytest.mark.parametrize("content", ['{"a":1,"a":2}', '[NaN]', '[Infinity]'])
def test_json_rejects_ambiguous_or_nonfinite_values(tmp_path, content):
    path = tmp_path / "candidate.json"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(ValueError):
        read_json(path)


def test_access_stages_are_explicit_and_review_decisions_remain_separate(baseline):
    records, spots, review = baseline
    report = validate_records(records, spots, review)
    assert sum(report["confidence_counts"].values()) == 18
    assert sum(report["arrival_type_counts"].values()) == 18
    assert sum(report["access_stage_counts"].values()) == 18
    for record in records:
        arrival = record["arrival_point"]
        assert arrival["type"] in ARRIVAL_TYPES
        assert record["review_status"] == arrival["review_status"]
        assert arrival["remaining_access_note"].strip()
        if arrival["type"] in ("station_reference", "transport_transition", "trail_transition"):
            assert arrival["access_stage_type"] == "additional_access_required"


@pytest.mark.parametrize("kind", ["station_reference", "transport_transition", "trail_transition"])
def test_transport_and_trail_features_cannot_claim_experience_arrival(baseline, kind):
    records, spots, review = baseline
    arrival = next(r["arrival_point"] for r in records if r["arrival_point"]["latitude"] is not None)
    arrival["type"] = kind
    arrival["access_stage_type"] = "experience_area"
    with pytest.raises(ValueError, match="access transition cannot be an experience area"):
        validate_records(records, spots, review)


@pytest.mark.parametrize("stage", [None, [], "arrived", ""])
def test_invalid_access_stage_is_rejected(baseline, stage):
    records, spots, review = baseline
    records[0]["arrival_point"]["access_stage_type"] = stage
    with pytest.raises(ValueError, match="invalid access stage"):
        validate_records(records, spots, review)


@pytest.mark.parametrize("note", [None, [], "", "   "])
def test_missing_remaining_access_explanation_is_rejected(baseline, note):
    records, spots, review = baseline
    records[0]["arrival_point"]["remaining_access_note"] = note
    with pytest.raises(ValueError, match="remaining access note required"):
        validate_records(records, spots, review)


def test_unlocated_entry_cannot_claim_experience_arrival(baseline):
    records, spots, review = baseline
    arrival = next(r["arrival_point"] for r in records if r["arrival_point"]["latitude"] is None)
    arrival.update(type="experience_entry", access_stage_type="experience_area")
    with pytest.raises(ValueError, match="unresolved coordinate cannot claim experience arrival"):
        validate_records(records, spots, review)


def test_original_evidence_register_is_retained(baseline):
    _, _, review = baseline
    original_ids = {f"S{n:02}" for n in (*range(1, 37), *range(40, 45))}
    sources = source_register(review)
    assert original_ids <= sources.keys()
    assert all(sources[sid]["Checked"] == "2026-10-18" for sid in original_ids)


def test_neighboring_records_and_paid_ticket_gate_are_not_substituted(baseline):
    records, _, _ = baseline
    by_id = {r["spot_id"]: r for r in records}
    azur = by_id["azur-maiko"]["arrival_point"]
    maiko = by_id["maiko-park"]["arrival_point"]
    assert azur["label"] != maiko["label"]
    assert "S21" not in azur["source_ids"]
    assert "S19" not in maiko["source_ids"]
    shuku = by_id["shukugawa-riverside-greenway"]["arrival_point"]
    assert "S44" not in shuku["coordinate_evidence"]["source_ids"]
    assert shuku["coordinate_status"] == "CANDIDATE_OSM_BRIDGE_ENDPOINT"
    assert by_id["sumaura-park"]["arrival_point"]["access_stage_type"] == "additional_access_required"


def test_exactly_six_internal_targets_and_eighteen_policies_are_approved(baseline):
    records, spots, review = baseline
    approved = {"suma-rikyu-park", "nunobiki-herb-garden", "nunobiki-falls",
                "kikuseidai", "sumaura-park", "shukugawa-riverside-greenway"}
    assert {r["spot_id"] for r in records if r["review_status"] == "RESEARCHER_APPROVED"} == approved
    assert {r["spot_id"] for r in records if r["runtime_route_status"] == "INTERNAL_ROUTE_READY"} == approved
    assert all(r["runtime_policy_review_status"] == "RESEARCHER_APPROVED" for r in records)
    report = validate_records(records, spots, review)
    assert report["researcher_review_counts"] == {"CANDIDATE_UNREVIEWED": 12, "RESEARCHER_APPROVED": 6}
    assert report["runtime_policy_review_counts"] == {"PENDING": 0, "RESEARCHER_APPROVED": 18}
    assert report["researcher_approved_internal_targets"] == 6
    assert report["researcher_approved_fallback_policies"] == 12
    assert report["approval_status_consistent"] is True
    assert report["route_status_complete"] is True
    assert report["coordinate_route_status_consistent"] is True
    assert sum(report["review_group_counts"].values()) == 18


@pytest.mark.parametrize("status", [None, [], "READY", ""])
def test_invalid_route_status_cannot_silently_default(baseline, status):
    records, spots, review = baseline
    records[0]["runtime_route_status"] = status
    with pytest.raises(ValueError, match="invalid runtime route status"):
        validate_records(records, spots, review)


def test_internal_route_requires_coordinates_even_when_status_is_present(baseline):
    records, spots, review = baseline
    record = next(r for r in records if r["arrival_point"]["latitude"] is None)
    record["runtime_route_status"] = "INTERNAL_ROUTE_READY"
    with pytest.raises(ValueError, match="internal route requires a finite numeric coordinate pair"):
        validate_records(records, spots, review)


@pytest.mark.parametrize("sid", ["rokko-alpine-botanical-garden", "rokko-garden-terrace", "kobe-sports-park"])
def test_retained_numeric_staging_is_not_an_internal_experience_target(baseline, sid):
    records, spots, review = baseline
    record = next(r for r in records if r["spot_id"] == sid)
    assert record["arrival_point"]["latitude"] is not None
    assert record["runtime_route_status"] == "EXTERNAL_NAVIGATION_FALLBACK"
    assert record["review_status"] == "CANDIDATE_UNREVIEWED"
    record.update(runtime_route_status="INTERNAL_ROUTE_READY", confidence="MEDIUM")
    with pytest.raises(ValueError, match="provisional staging reference"):
        validate_records(records, spots, review)


def test_low_confidence_numeric_target_cannot_be_internal(baseline):
    records, spots, review = baseline
    record = next(r for r in records if r["runtime_route_status"] == "INTERNAL_ROUTE_READY")
    record["confidence"] = "LOW"
    with pytest.raises(ValueError, match="LOW confidence cannot support an internal route target"):
        validate_records(records, spots, review)


@pytest.mark.parametrize("refs", [[], ["S40"], ["S99"], None])
def test_fallback_requires_registered_official_access_not_osm_alone(baseline, refs):
    records, spots, review = baseline
    record = next(r for r in records if r["runtime_route_status"] == "EXTERNAL_NAVIGATION_FALLBACK")
    record["external_access_source_ids"] = refs
    with pytest.raises(ValueError, match="external access"):
        validate_records(records, spots, review)


def test_final_checkpoint_rejects_even_a_documented_blocked_policy(baseline):
    records, spots, review = baseline
    records[0].update(runtime_route_status="RESEARCH_BLOCKED", external_access_source_ids=[],
                      runtime_route_note="Neither public entry nor a bounded official-access fallback could be established.")
    with pytest.raises(ValueError, match="checkpoint cannot contain RESEARCH_BLOCKED"):
        validate_records(records, spots, review)


@pytest.mark.parametrize("field", ["runtime_route_note", "researcher_decision_note"])
def test_policy_and_review_decisions_need_explanations(baseline, field):
    records, spots, review = baseline
    records[0][field] = " "
    with pytest.raises(ValueError, match=field + " required"):
        validate_records(records, spots, review)


def test_fallback_policy_approval_does_not_approve_metadata_details(baseline):
    records, spots, review = baseline
    fallback = [r for r in records if r["runtime_route_status"] == "EXTERNAL_NAVIGATION_FALLBACK"]
    assert len(fallback) == 12
    assert all(r["runtime_policy_review_status"] == "RESEARCHER_APPROVED" for r in fallback)
    assert all(r["review_status"] == r["arrival_point"]["review_status"] == "CANDIDATE_UNREVIEWED" for r in fallback)
    report = validate_records(records, spots, review)
    assert report["review_group_counts"] == {"A": 6, "B": 0, "C": 12, "D": 0}


def test_final_option_b_decisions_promote_only_the_three_resolved_targets(baseline):
    records, _, _ = baseline
    refined = {"nunobiki-herb-garden", "nunobiki-falls", "kikuseidai"}
    staged = {"rokko-alpine-botanical-garden", "rokko-garden-terrace", "kobe-sports-park"}
    for record in records:
        if record["spot_id"] in refined | staged:
            assert "OPTION B" in record["researcher_decision_note"]
            if record["spot_id"] in refined:
                assert record["review_status"] == "RESEARCHER_APPROVED"
                assert record["arrival_point"]["type"] == "experience_entry"
                assert record["runtime_route_status"] == "INTERNAL_ROUTE_READY"
            else:
                assert record["review_status"] == "CANDIDATE_UNREVIEWED"
                assert record["runtime_route_status"] == "EXTERNAL_NAVIGATION_FALLBACK"


@pytest.mark.parametrize("sid", ["suma-rikyu-park", "kobe-forest-botanical-garden"])
@pytest.mark.parametrize("status", ["PENDING", None, [], "APPROVED"])
def test_checkpoint_rejects_unapproved_or_invalid_runtime_policy(baseline, sid, status):
    records, spots, review = baseline
    next(r for r in records if r["spot_id"] == sid)["runtime_policy_review_status"] = status
    with pytest.raises(ValueError, match="runtime policy"):
        validate_records(records, spots, review)


def test_internal_target_requires_metadata_approval_separately_from_policy(baseline):
    records, spots, review = baseline
    record = next(r for r in records if r["runtime_route_status"] == "INTERNAL_ROUTE_READY")
    record["review_status"] = record["arrival_point"]["review_status"] = "CANDIDATE_UNREVIEWED"
    with pytest.raises(ValueError, match="internal target metadata must be researcher-approved"):
        validate_records(records, spots, review)


@pytest.mark.parametrize("sid,status", [
    ("suma-rikyu-park", "EXTERNAL_NAVIGATION_FALLBACK"),
    ("rokko-alpine-botanical-garden", "INTERNAL_ROUTE_READY"),
])
def test_checkpoint_rejects_different_internal_fallback_assignment(baseline, sid, status):
    records, spots, review = baseline
    next(r for r in records if r["spot_id"] == sid)["runtime_route_status"] = status
    with pytest.raises(ValueError, match="researcher-authorized checkpoint target set"):
        validate_records(records, spots, review)


def test_unresolved_coordinates_cannot_appear_metadata_approved(baseline):
    records, spots, review = baseline
    record = next(r for r in records if r["arrival_point"]["latitude"] is None)
    record["review_status"] = record["arrival_point"]["review_status"] = "RESEARCHER_APPROVED"
    with pytest.raises(ValueError, match="unresolved arrival details must remain pending"):
        validate_records(records, spots, review)
