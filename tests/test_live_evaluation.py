"""Offline checks of the live-evaluation reporter; never calls a real backend/provider."""

import asyncio
import json
from pathlib import Path

import httpx
import pytest

from scripts import evaluate_text_analysis as evaluation
from healingpath.text_analysis import DisabledAnalyzer, PROMPT_VERSION, SCHEMA_VERSION, MERGE_POLICY_VERSION


def mock_backend(monkeypatch, change=None):
    records = json.loads((Path(__file__).parent / "fixtures/text_interpretation_ja.json").read_text(encoding="utf-8"))
    by_text = {record["text"]: record for record in records}
    calls = []
    client_class = httpx.AsyncClient

    def handler(request):
        calls.append(request)
        assert str(request.url) == "http://127.0.0.1:8000/api/recommendations"
        payload = json.loads(request.content)
        record = by_text[payload["emotion_text"]]
        metadata = {
            "status": "applied" if any(record["expected"].values()) else "no_change",
            "steps": dict(record["expected"]), "reason_code": None,
            "provider": "openai", "model": "gpt-6-luna", "prompt_version": PROMPT_VERSION,
            "schema_version": SCHEMA_VERSION, "merge_policy_version": MERGE_POLICY_VERSION,
        }
        if change:
            change(record, metadata, len(calls))
        return httpx.Response(200, json={"analysis": metadata})

    monkeypatch.setattr(evaluation.httpx, "AsyncClient", lambda **kwargs: client_class(transport=httpx.MockTransport(handler), **kwargs))
    return calls


def test_backend_evaluation_records_all_observable_fields_without_key(tmp_path, monkeypatch):
    calls = mock_backend(monkeypatch)
    report_path = tmp_path / "synthetic.json"
    assert asyncio.run(evaluation.evaluate("http://127.0.0.1:8000", report_path, "gpt-6-luna")) == 0
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["summary"] == {"total": 16, "exact_matches": 16, "analysis_failures": 0, "field_mismatches": 0}
    assert all(case["actual"] == case["expected"] and case["differences"] == {} for case in report["cases"])
    assert len(calls) == 16
    assert all("authorization" not in request.headers for request in calls)


def test_reporter_records_exact_field_difference(tmp_path, monkeypatch):
    def change(record, metadata, index):
        if record["id"] == "solitude":
            metadata["steps"]["water_pref_step"] = 1
    mock_backend(monkeypatch, change)
    output = tmp_path / "mismatch.json"
    assert asyncio.run(evaluation.evaluate("http://127.0.0.1:8000", output)) == 1
    report = json.loads(output.read_text(encoding="utf-8"))
    assert report["summary"]["exact_matches"] == 15
    case = next(case for case in report["cases"] if case["id"] == "solitude")
    assert case["differences"] == {"water_pref_step": {"expected": 0, "actual": 1}}


def test_fallback_zero_output_is_not_a_semantic_pass(tmp_path, monkeypatch):
    def change(record, metadata, index):
        if record["id"] == "no_wish":
            metadata.update(status="fallback", reason_code="timeout")
    mock_backend(monkeypatch, change)
    output = tmp_path / "fallback.json"
    assert asyncio.run(evaluation.evaluate("http://127.0.0.1:8000", output)) == 1
    report = json.loads(output.read_text(encoding="utf-8"))
    assert report["summary"]["analysis_failures"] == 1
    case = next(case for case in report["cases"] if case["id"] == "no_wish")
    assert case["actual"] is None and case["pass"] is False


def test_expected_model_mismatch_stops_after_first_case(monkeypatch):
    calls = mock_backend(monkeypatch)
    with pytest.raises(ValueError, match="requested model"):
        asyncio.run(evaluation.evaluate("http://127.0.0.1:8000", expected_model="different-model"))
    assert len(calls) == 1


def test_configuration_change_during_run_is_rejected(monkeypatch):
    def change(record, metadata, index):
        if index == 2:
            metadata["prompt_version"] = "changed-version"
    calls = mock_backend(monkeypatch, change)
    with pytest.raises(ValueError, match="changed during evaluation"):
        asyncio.run(evaluation.evaluate("http://127.0.0.1:8000"))
    assert len(calls) == 2


@pytest.mark.parametrize("url", ["https://example.test", "http://user:synthetic@127.0.0.1:8000", "http://127.0.0.1:8000/path"])
def test_remote_or_credential_bearing_backend_url_is_rejected(url):
    with pytest.raises(ValueError, match="local HTTP origin"):
        asyncio.run(evaluation.evaluate(url))


def test_direct_disabled_mode_stops_without_live_calls(tmp_path, monkeypatch):
    monkeypatch.setattr(evaluation, "get_text_analyzer", lambda: DisabledAnalyzer())
    output = tmp_path / "not-created.json"
    assert asyncio.run(evaluation.evaluate(output=output)) == 2
    assert not output.exists()
