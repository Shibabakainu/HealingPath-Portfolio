"""Offline diagnostics for Journey metadata and recorded researcher decisions.

Passing validates metadata policies, not evidence truth or live route quality.
No production module imports this script or the candidate dataset.
"""

import argparse
import json
import math
import re
from collections import Counter
from datetime import date
from itertools import combinations
from pathlib import Path
from urllib.parse import urlparse


ROOT = Path(__file__).resolve().parent.parent
CANDIDATE_PATH = ROOT / "data" / "journey_metadata_candidate.json"
SPOTS_PATH = ROOT / "data" / "spots.json"
REVIEW_PATH = ROOT / "docs" / "journey_metadata_review.md"
CAPABILITIES = (
    "water_observation", "greenery_observation", "tree_observation",
    "wide_view_observation", "independent_pause", "short_low_effort_walk", "seated_rest",
)
STATUSES = {"supported", "unsupported", "unknown"}
COORDINATE_STATUSES = {
    "UNRESOLVED", "CANDIDATE_OSM_STATION", "CANDIDATE_OSM_ENTRANCE",
    "CANDIDATE_OSM_PLATFORM", "CANDIDATE_OSM_GUIDEPOST", "CANDIDATE_OSM_BRIDGE_ENDPOINT",
    "CANDIDATE_OSM_VIEWPOINT",
}
ARRIVAL_TYPES = {
    "public_entrance", "station_reference", "transport_transition",
    "trail_transition", "experience_entry",
}
ACCESS_STAGES = {"experience_area", "additional_access_required", "unresolved"}
REVIEW_STATUSES = {"CANDIDATE_UNREVIEWED", "RESEARCHER_APPROVED"}
POLICY_REVIEW_STATUSES = {"RESEARCHER_APPROVED", "PENDING"}
ROUTE_STATUSES = {
    "INTERNAL_ROUTE_READY", "EXTERNAL_NAVIGATION_FALLBACK", "RESEARCH_BLOCKED",
}
# Fixed researcher-authorized target set for the Phase 4.4B1 checkpoint.
APPROVED_INTERNAL_IDS = {
    "suma-rikyu-park", "nunobiki-herb-garden", "nunobiki-falls",
    "kikuseidai", "sumaura-park", "shukugawa-riverside-greenway",
}
RECORD_FIELDS = {
    "spot_id", "spot_name", "arrival_point", "experience_area_note", "activity_capabilities",
    "official_visitor_url", "evidence_checked_date", "confidence", "review_status", "researcher_notes",
    "researcher_decision_note", "runtime_route_status", "runtime_route_note", "external_access_source_ids",
    "runtime_policy_review_status",
}
ARRIVAL_FIELDS = {
    "label", "latitude", "longitude", "type", "rationale", "source_ids",
    "coordinate_status", "coordinate_evidence", "review_status",
    "access_stage_type", "remaining_access_note",
}


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate JSON key: {key}")
        result[key] = value
    return result


def _reject_constant(value):
    raise ValueError(f"Non-finite JSON constant: {value}")


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_unique_object,
                      parse_constant=_reject_constant)


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _enum(value, allowed):
    return isinstance(value, str) and value in allowed


def _date(value):
    if not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return False
    try:
        date.fromisoformat(value)
        return True
    except ValueError:
        return False


def _url(value):
    if not isinstance(value, str):
        return False
    parsed = urlparse(value)
    return parsed.scheme == "https" and bool(parsed.netloc) and not parsed.username and not parsed.password


def source_register(review_text):
    """Read explicit source headings and fields from the human-readable register."""
    sources = {}
    blocks = re.split(r"^### (S\d{2})\s*$", review_text, flags=re.MULTILINE)
    for index in range(1, len(blocks), 2):
        source_id, body = blocks[index:index + 2]
        if source_id in sources:
            raise ValueError(f"Duplicate source ID: {source_id}")
        fields = dict(re.findall(r"^- ([\w ]+): (.+)$", body, flags=re.MULTILINE))
        required = {"Organization", "Title", "URL", "Checked", "Category", "Evidence purpose"}
        if not required <= fields.keys() or not all(_text(fields.get(key)) for key in required):
            raise ValueError(f"Incomplete source entry: {source_id}")
        if not _url(fields["URL"]) or not _date(fields["Checked"]):
            raise ValueError(f"Invalid source URL/date: {source_id}")
        sources[source_id] = fields
    if not sources:
        raise ValueError("No source register entries found.")
    return sources


def straight_line_meters(left, right):
    """Duplicate-detection geometry only; never a travel distance or time."""
    lat1, lon1 = map(math.radians, left)
    lat2, lon2 = map(math.radians, right)
    value = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 2 * 6371000 * math.asin(math.sqrt(min(1, max(0, value))))


def validate_records(records, spots, review_text):
    """Reject malformed drafts; report missing evidence separately from validity."""
    sources = source_register(review_text)
    if not isinstance(records, list) or len(records) != 18:
        raise ValueError("Candidate dataset must contain exactly 18 records.")
    spot_map = {spot["spot_id"]: spot for spot in spots}
    if len(spot_map) != 18:
        raise ValueError("Expected exactly 18 authoritative scoring IDs.")
    seen, errors, unresolved, coordinates = set(), [], [], []
    counts, kinds, geographic_flags = Counter(), Counter(), []

    def check(condition, message):
        if not condition:
            errors.append(message)

    def refs(value, label, required=False):
        if not isinstance(value, list) or any(not isinstance(item, str) for item in value):
            errors.append(f"{label}: source_ids must be a string list")
            return
        check(len(value) == len(set(value)), f"{label}: duplicate source references")
        check(not required or bool(value), f"{label}: evidence source required")
        check(all(item in sources for item in value), f"{label}: unresolved source ID")

    for index, record in enumerate(records):
        if not isinstance(record, dict):
            errors.append(f"Record {index}: must be an object")
            continue
        sid = record.get("spot_id")
        if not _text(sid):
            errors.append(f"Record {index}: invalid spot_id")
            continue
        check(set(record) == RECORD_FIELDS, f"{sid}: missing or extra record fields")
        check(sid not in seen, f"{sid}: duplicate spot_id")
        seen.add(sid)
        check(sid in spot_map, f"{sid}: unknown scoring ID")
        check(record.get("spot_name") == spot_map.get(sid, {}).get("spot_name"), f"{sid}: name mismatch")
        for key in ("experience_area_note", "researcher_notes", "researcher_decision_note", "runtime_route_note"):
            check(_text(record.get(key)), f"{sid}: {key} required")
        check(_enum(record.get("review_status"), REVIEW_STATUSES), f"{sid}: invalid researcher review status")
        route_status = record.get("runtime_route_status")
        check(_enum(route_status, ROUTE_STATUSES), f"{sid}: invalid runtime route status")
        policy_review = record.get("runtime_policy_review_status")
        check(_enum(policy_review, POLICY_REVIEW_STATUSES), f"{sid}: invalid runtime policy review status")
        check(policy_review == "RESEARCHER_APPROVED", f"{sid}: checkpoint requires researcher-approved runtime policy")
        check(route_status != "RESEARCH_BLOCKED", f"{sid}: checkpoint cannot contain RESEARCH_BLOCKED destinations")
        expected_route = "INTERNAL_ROUTE_READY" if sid in APPROVED_INTERNAL_IDS else "EXTERNAL_NAVIGATION_FALLBACK"
        check(route_status == expected_route, f"{sid}: route status differs from researcher-authorized checkpoint target set")
        fallback_refs = record.get("external_access_source_ids")
        refs(fallback_refs, sid + " external access", required=route_status == "EXTERNAL_NAVIGATION_FALLBACK")
        if isinstance(fallback_refs, list):
            check(all(isinstance(ref, str) and ref in sources and
                      sources[ref]["Category"].lower().startswith(("official", "government"))
                      for ref in fallback_refs), f"{sid}: external access needs an official/government source")
        check(_enum(record.get("confidence"), ("HIGH", "MEDIUM", "LOW")), f"{sid}: invalid confidence")
        check(_date(record.get("evidence_checked_date")), f"{sid}: invalid checked date")
        check(_url(record.get("official_visitor_url")), f"{sid}: invalid visitor URL")

        arrival = record.get("arrival_point")
        if not isinstance(arrival, dict):
            errors.append(f"{sid}: arrival_point must be an object")
            continue
        check(set(arrival) == ARRIVAL_FIELDS, f"{sid}: missing or extra arrival fields")
        for key in ("label", "rationale"):
            check(_text(arrival.get(key)), f"{sid}: arrival {key} required")
        check(_enum(arrival.get("type"), ARRIVAL_TYPES), f"{sid}: invalid arrival type")
        stage = arrival.get("access_stage_type")
        check(_enum(stage, ACCESS_STAGES), f"{sid}: invalid access stage")
        check(_text(arrival.get("remaining_access_note")), f"{sid}: remaining access note required")
        if arrival.get("type") in ("station_reference", "transport_transition", "trail_transition"):
            check(stage != "experience_area", f"{sid}: access transition cannot be an experience area")
        if stage == "experience_area":
            check(arrival.get("type") == "experience_entry", f"{sid}: experience area needs an experience entry")
        check(_enum(arrival.get("review_status"), REVIEW_STATUSES), f"{sid}: invalid arrival review status")
        check(arrival.get("review_status") == record.get("review_status"), f"{sid}: record/arrival review status mismatch")
        refs(arrival.get("source_ids"), sid + " arrival", required=True)
        kind = arrival.get("coordinate_status")
        check(_enum(kind, COORDINATE_STATUSES), f"{sid}: invalid coordinate status")
        if isinstance(kind, str):
            kinds[kind] += 1
        evidence = arrival.get("coordinate_evidence")
        if not isinstance(evidence, dict):
            errors.append(f"{sid}: coordinate evidence object required")
            evidence = {}
        check(set(evidence) == {"source_ids", "method", "note"}, f"{sid}: invalid coordinate evidence fields")
        for key in ("method", "note"):
            check(_text(evidence.get(key)), f"{sid}: coordinate {key} required")
        refs(evidence.get("source_ids"), sid + " coordinate", required=kind != "UNRESOLVED")
        lat, lon = arrival.get("latitude"), arrival.get("longitude")
        if lat is None and lon is None:
            unresolved.append(sid)
            check(kind == "UNRESOLVED", f"{sid}: null coordinates need UNRESOLVED status")
            check(evidence.get("source_ids") == [], f"{sid}: unresolved coordinates must not claim coordinate evidence")
            check(record.get("confidence") == "LOW", f"{sid}: unresolved point requires LOW confidence")
            check(stage != "experience_area", f"{sid}: unresolved coordinate cannot claim experience arrival")
            check(record.get("review_status") == "CANDIDATE_UNREVIEWED", f"{sid}: unresolved arrival details must remain pending")
        else:
            valid = all(type(v) in (int, float) and math.isfinite(v) for v in (lat, lon))
            check(valid, f"{sid}: coordinates must be a finite numeric pair or both null")
            if valid:
                check(-90 <= lat <= 90 and -180 <= lon <= 180, f"{sid}: illegal coordinate range")
                check(kind != "UNRESOLVED", f"{sid}: numeric point cannot be UNRESOLVED")
                coordinates.append((sid, (lat, lon)))
                if not (34.60 <= lat <= 34.90 and 134.98 <= lon <= 135.40):
                    geographic_flags.append(f"{sid}: outside broad Kobe/Hanshin research envelope")
                area = spot_map.get(sid, {}).get("area", "")
                if ("西宮" in area and lon < 135.30) or ("神戸" in area and lon > 135.30):
                    geographic_flags.append(f"{sid}: rough municipality/longitude mismatch; inspect manually")

        if route_status == "INTERNAL_ROUTE_READY":
            check(record.get("review_status") == "RESEARCHER_APPROVED", f"{sid}: internal target metadata must be researcher-approved")
            check(all(type(v) in (int, float) and math.isfinite(v) for v in (lat, lon)),
                  f"{sid}: internal route requires a finite numeric coordinate pair")
            check(record.get("confidence") in ("HIGH", "MEDIUM"), f"{sid}: LOW confidence cannot support an internal route target")
            check(stage != "unresolved", f"{sid}: internal route needs a known access stage")
            check(kind not in ("UNRESOLVED", "CANDIDATE_OSM_STATION", "CANDIDATE_OSM_PLATFORM", "CANDIDATE_OSM_GUIDEPOST"),
                  f"{sid}: provisional staging reference cannot be the final internal route target")

        capabilities = record.get("activity_capabilities")
        if not isinstance(capabilities, dict):
            errors.append(f"{sid}: activity_capabilities must be an object")
            continue
        check(set(capabilities) == set(CAPABILITIES), f"{sid}: capability taxonomy mismatch")
        for key, capability in capabilities.items():
            if not isinstance(capability, dict):
                errors.append(f"{sid}/{key}: capability object required")
                continue
            check(set(capability) == {"status", "area_scope", "evidence_note", "source_ids"}, f"{sid}/{key}: invalid fields")
            status = capability.get("status")
            check(_enum(status, STATUSES), f"{sid}/{key}: invalid status")
            if isinstance(status, str):
                counts[status] += 1
            for field in ("area_scope", "evidence_note"):
                check(_text(capability.get(field)), f"{sid}/{key}: {field} required")
            refs(capability.get("source_ids"), sid + "/" + key, required=_enum(status, ("supported", "unsupported")))
            if status == "supported":
                check(capability.get("area_scope") != "UNRESOLVED", f"{sid}/{key}: supported subarea required")
    check(seen == set(spot_map), "Candidate IDs must exactly match the scoring dataset")
    if errors:
        raise ValueError("\n".join(errors))
    duplicates, nearby = [], []
    for (left, lcoord), (right, rcoord) in combinations(coordinates, 2):
        distance = straight_line_meters(lcoord, rcoord)
        if lcoord == rcoord:
            duplicates.append([left, right])
        if distance <= 250:
            nearby.append({"spot_ids": [left, right], "straight_line_m": round(distance, 1)})
    return {
        "draft_structure": "VALID_METADATA_POLICIES", "record_count": len(records), "unique_ids": len(seen),
        "source_count": len(sources), "numeric_coordinate_pairs": len(coordinates),
        "unresolved_coordinate_ids": unresolved, "coordinate_kinds": dict(sorted(kinds.items())),
        "confidence_counts": {level: sum(r["confidence"] == level for r in records) for level in ("HIGH", "MEDIUM", "LOW")},
        "arrival_type_counts": dict(sorted(Counter(r["arrival_point"]["type"] for r in records).items())),
        "access_stage_counts": dict(sorted(Counter(r["arrival_point"]["access_stage_type"] for r in records).items())),
        "researcher_review_counts": {status: sum(r["review_status"] == status for r in records) for status in sorted(REVIEW_STATUSES)},
        "runtime_policy_review_counts": {status: sum(r["runtime_policy_review_status"] == status for r in records) for status in sorted(POLICY_REVIEW_STATUSES)},
        "researcher_approved_internal_targets": sum(r["runtime_route_status"] == "INTERNAL_ROUTE_READY" and r["review_status"] == "RESEARCHER_APPROVED" and r["runtime_policy_review_status"] == "RESEARCHER_APPROVED" for r in records),
        "researcher_approved_fallback_policies": sum(r["runtime_route_status"] == "EXTERNAL_NAVIGATION_FALLBACK" and r["runtime_policy_review_status"] == "RESEARCHER_APPROVED" for r in records),
        "runtime_route_status_counts": {status: sum(r["runtime_route_status"] == status for r in records) for status in sorted(ROUTE_STATUSES)},
        "route_status_complete": True,
        "coordinate_route_status_consistent": True,
        "approval_status_consistent": True,
        "review_group_counts": {
            "A": sum(r["runtime_route_status"] == "INTERNAL_ROUTE_READY" and r["review_status"] == "RESEARCHER_APPROVED" for r in records),
            "B": sum(r["runtime_route_status"] == "INTERNAL_ROUTE_READY" and r["review_status"] == "CANDIDATE_UNREVIEWED" for r in records),
            "C": sum(r["runtime_route_status"] == "EXTERNAL_NAVIGATION_FALLBACK" for r in records),
            "D": sum(r["runtime_route_status"] == "RESEARCH_BLOCKED" for r in records),
        },
        "phase_4_4b2_entry_ready": not geographic_flags and not duplicates and not any(r["runtime_route_status"] == "RESEARCH_BLOCKED" for r in records),
        "capability_status_counts": {status: counts[status] for status in sorted(STATUSES)},
        "capability_counts_by_key": {key: dict(Counter(r["activity_capabilities"][key]["status"] for r in records)) for key in CAPABILITIES},
        "geographic_flags": geographic_flags, "exact_duplicate_pairs": duplicates,
        "nearby_pairs_within_250m": nearby,
        "geographic_scope": "Numeric candidates only; broad regional and rough municipality sanity, not ward-boundary or field validation.",
        "runtime_ready": False,
        "runtime_scope": "Metadata policies only. No production route implementation or live route quality is validated.",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--require-coordinates", action="store_true", help="Fail completeness check if any coordinate is unresolved; does not approve metadata.")
    parser.add_argument("--require-route-statuses", action="store_true", help="Require the finalized six-internal/twelve-fallback checkpoint policies with no blocked destination.")
    parser.add_argument("--require-approvals", action="store_true", help="Require all runtime-policy approvals and approved metadata for the six internal targets.")
    args = parser.parse_args()
    try:
        report = validate_records(read_json(CANDIDATE_PATH), read_json(SPOTS_PATH), REVIEW_PATH.read_text(encoding="utf-8"))
        print(json.dumps(report, ensure_ascii=True, indent=2))
        return int((args.require_coordinates and bool(report["unresolved_coordinate_ids"])) or
                   (args.require_route_statuses and not report["route_status_complete"]) or
                   (args.require_approvals and not report["approval_status_consistent"]))
    except (OSError, ValueError) as error:
        print(f"Metadata validation error: {error}")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
