"""Offline tests: no live provider, credentials, or language-quality claims."""

import asyncio
import json
from pathlib import Path

import httpx
import pytest
from pydantic import ValidationError

from healingpath.models import CurrentState, Preferences
from healingpath.text_analysis import (
    EXTRACTION_PROMPT, AnalysisUnavailable, DisabledAnalyzer, OpenAITextAnalyzer,
    TextInterpretation, get_text_analyzer, merge_inputs, resolve_analysis, zero_steps,
)

FIELDS = tuple(TextInterpretation.model_fields)


@pytest.mark.parametrize("value", [-1, 0, 1])
def test_required_strict_integer_steps_accept_valid_values(value):
    result = TextInterpretation(**dict.fromkeys(FIELDS, value))
    assert result.model_dump() == dict.fromkeys(FIELDS, value)


@pytest.mark.parametrize("name", FIELDS)
@pytest.mark.parametrize("value", [True, False, "1", 1.0, 0.5, None, -2, 2, float("nan"), float("inf")])
def test_every_field_rejects_invalid_steps(name, value):
    with pytest.raises(ValidationError):
        TextInterpretation(**{**zero_steps().model_dump(), name: value})


@pytest.mark.parametrize("name", FIELDS)
def test_every_field_is_required(name):
    values = zero_steps().model_dump()
    del values[name]
    with pytest.raises(ValidationError):
        TextInterpretation(**values)


def test_extra_fields_and_constructed_invalid_instances_are_rejected():
    with pytest.raises(ValidationError):
        TextInterpretation(**zero_steps().model_dump(), spot_name="not permitted")
    invalid = TextInterpretation.model_construct(**{**zero_steps().model_dump(), "fatigue_step": True})
    with pytest.raises(ValidationError):
        merge_inputs(CurrentState(5, 5, 0), Preferences(.5, .5, .5), invalid)


@pytest.mark.parametrize("baseline,sign,expected", [
    ((0, 0, -5), -1, (0, 0, -5)), ((10, 10, 5), 1, (10, 10, 5)),
    ((0, 0, -5), 1, (1, 1, -4)), ((10, 10, 5), -1, (9, 9, 4)),
    ((5, 5, 4), -1, (4, 4, 3)), ((5, 5, -4), 1, (6, 6, -3)),
])
def test_state_merge_bounds_and_one_unit_influence(baseline, sign, expected):
    state = CurrentState(*baseline)
    steps = TextInterpretation(**{**zero_steps().model_dump(), "stress_step": sign, "fatigue_step": sign, "social_step": sign})
    result, _ = merge_inputs(state, Preferences(.5, .5, .5), steps)
    assert tuple(vars(result).values()) == expected
    assert all(abs(actual - start) <= 1 for actual, start in zip(expected, baseline))
    assert tuple(vars(state).values()) == baseline


@pytest.mark.parametrize("baseline,sign,expected", [
    (0, -1, 0), (1, 1, 1), (.1, -1, 0), (.9, 1, 1), (.5, 1, .75), (.5, -1, .25),
])
def test_preference_merge_and_clamping(baseline, sign, expected):
    profile = Preferences(baseline, baseline, baseline)
    steps = TextInterpretation(**{**zero_steps().model_dump(), "green_pref_step": sign, "water_pref_step": sign, "open_pref_step": sign})
    _, result = merge_inputs(CurrentState(5, 5, 0), profile, steps)
    assert tuple(vars(result).values()) == pytest.approx((expected,) * 3)
    assert tuple(vars(profile).values()) == (baseline,) * 3


def test_merge_does_not_accumulate_or_mutate_baselines():
    state, profile = CurrentState(7, 5, 0), Preferences(.5, .5, .75)
    steps = TextInterpretation(**{**zero_steps().model_dump(), "fatigue_step": 1, "social_step": -1, "water_pref_step": 1})
    for _ in range(3):
        effective_state, effective_profile = merge_inputs(state, profile, steps)
        assert effective_state == CurrentState(7, 6, -1)
        assert effective_profile == Preferences(.5, .75, .75)


def completed(value):
    return {"status": "completed", "output": [{"type": "message", "content": [{"type": "output_text", "text": json.dumps(value)}]}]}


def test_openai_wire_contract_contains_only_text_and_fixed_configuration():
    seen = []
    def handler(request):
        seen.append(request)
        return httpx.Response(200, json=completed(zero_steps().model_dump()))
    analyzer = OpenAITextAnalyzer("synthetic-key", "configured-model", transport=httpx.MockTransport(handler))
    result = asyncio.run(analyzer.analyze("海の近くで過ごしたい。"))
    assert result == zero_steps()
    assert len(seen) == 1
    payload = json.loads(seen[0].content)
    assert payload["input"] == "海の近くで過ごしたい。"
    assert payload["instructions"] == EXTRACTION_PROMPT
    assert seen[0].headers["Authorization"] == "Bearer synthetic-key"
    assert set(payload) == {"model", "instructions", "input", "text", "max_output_tokens", "store"}
    assert payload["store"] is False
    schema = payload["text"]["format"]["schema"]
    assert payload["text"]["format"]["strict"] is True
    assert set(schema["required"]) == set(FIELDS)
    assert schema["additionalProperties"] is False
    assert all(field["enum"] == [-1, 0, 1] for field in schema["properties"].values())
    assert "synthetic-key" not in repr(analyzer)


@pytest.mark.parametrize("payload,reason", [
    ({"status": "incomplete", "output": []}, "incomplete"),
    ({"status": "completed", "output": [{"type": "message", "content": [{"type": "refusal", "refusal": "private-provider-content"}]}]}, "refused"),
    (completed({}), "invalid_output"),
    (completed({**zero_steps().model_dump(), "stress_step": "1"}), "invalid_output"),
    (completed({**zero_steps().model_dump(), "spot_name": "private-provider-content"}), "invalid_output"),
    ({"status": "completed", "output": []}, "invalid_output"),
    ({"status": "completed", "output": [{"type": "message", "content": [{"type": "output_text", "text": "{broken"}]}]}, "invalid_output"),
    ({"status": "completed", "output": [{"type": "message", "content": [{"type": "output_text", "text": '{"stress_step":0,"stress_step":1}'}]}]}, "invalid_output"),
])
def test_provider_output_is_atomic_and_errors_do_not_expose_content(payload, reason, caplog):
    analyzer = OpenAITextAnalyzer("synthetic-key", "configured-model", transport=httpx.MockTransport(lambda _: httpx.Response(200, json=payload)))
    with pytest.raises(AnalysisUnavailable) as error:
        asyncio.run(analyzer.analyze("private-input-content"))
    assert str(error.value) == reason
    assert "private-input-content" not in caplog.text
    assert "private-provider-content" not in caplog.text


@pytest.mark.parametrize("mode,reason", [("http", "provider_error"), ("timeout", "timeout"), ("bad_json", "invalid_output")])
def test_provider_transport_failures_are_normalized_without_retries(mode, reason):
    calls = []
    def handler(request):
        calls.append(1)
        if mode == "timeout":
            raise httpx.ReadTimeout("private failure body")
        return httpx.Response(503 if mode == "http" else 200, content=b"private invalid response")
    analyzer = OpenAITextAnalyzer("synthetic-key", "configured-model", transport=httpx.MockTransport(handler))
    with pytest.raises(AnalysisUnavailable) as error:
        asyncio.run(analyzer.analyze("private input"))
    assert str(error.value) == reason
    assert len(calls) == 1


@pytest.mark.parametrize("timeout", ["0", "-1", "NaN", "Infinity", "31", "invalid"])
def test_invalid_timeout_configuration_falls_back(monkeypatch, timeout):
    monkeypatch.setenv("HEALINGPATH_TEXT_ANALYSIS_ENABLED", "true")
    monkeypatch.setenv("HEALINGPATH_LLM_PROVIDER", "openai")
    monkeypatch.setenv("OPENAI_API_KEY", "synthetic-key")
    monkeypatch.setenv("HEALINGPATH_LLM_MODEL", "configured-model")
    monkeypatch.setenv("HEALINGPATH_LLM_TIMEOUT_SECONDS", timeout)
    assert get_text_analyzer().reason == "invalid_configuration"


def test_disabled_missing_and_unsupported_configuration(monkeypatch):
    monkeypatch.delenv("HEALINGPATH_TEXT_ANALYSIS_ENABLED", raising=False)
    assert get_text_analyzer().reason == "disabled"
    monkeypatch.setenv("HEALINGPATH_TEXT_ANALYSIS_ENABLED", "true")
    monkeypatch.setenv("HEALINGPATH_LLM_PROVIDER", "unsupported")
    assert get_text_analyzer().reason == "unsupported_provider"
    monkeypatch.setenv("HEALINGPATH_LLM_PROVIDER", "openai")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    assert get_text_analyzer().reason == "not_configured"


def test_deadline_cancels_slow_analyzer_and_falls_back():
    class SlowAnalyzer:
        provider, model, timeout_seconds = "fake", "slow", .01
        cancelled = False
        async def analyze(self, text):
            try:
                await asyncio.sleep(10)
            finally:
                self.cancelled = True
    analyzer = SlowAnalyzer()
    state, profile = CurrentState(7, 5, 0), Preferences(.5, .5, .75)
    result = asyncio.run(resolve_analysis("synthetic", state, profile, analyzer))
    assert result.status == "fallback" and result.reason_code == "timeout"
    assert analyzer.cancelled
    assert result.effective_state == state and result.effective_profile == profile
    assert result.steps == zero_steps()


def test_disabled_analyzer_is_skipped_for_blank_text():
    result = asyncio.run(resolve_analysis("  ", CurrentState(7, 5, 0), Preferences(.5, .5, .75), DisabledAnalyzer()))
    assert result.status == "not_requested"
    assert result.provider is None and result.model is None


def test_synthetic_evaluation_material_has_exact_six_field_expectations():
    records = json.loads((Path(__file__).parent / "fixtures/text_interpretation_ja.json").read_text(encoding="utf-8"))
    assert len(records) == 16
    assert len({record["id"] for record in records}) == len(records)
    for record in records:
        assert isinstance(record["text"], str) and 0 < len(record["text"]) <= 1000
        TextInterpretation.model_validate(record["expected"])


def test_documented_prompt_matches_exact_runtime_instructions():
    documentation = (Path(__file__).resolve().parent.parent / "docs/phase_4_3_text_interpretation.md").read_text(encoding="utf-8")
    assert "```text\n" + EXTRACTION_PROMPT + "\n```" in documentation


def test_unknown_adapter_reason_is_bounded():
    assert str(AnalysisUnavailable("untrusted private detail")) == "provider_error"


def test_successful_provider_response_validates_nonzero_steps():
    expected = {**zero_steps().model_dump(), "stress_step": -1, "fatigue_step": 1, "water_pref_step": 1}
    analyzer = OpenAITextAnalyzer("synthetic-key", "configured-model", transport=httpx.MockTransport(lambda _: httpx.Response(200, json=completed(expected))))
    assert asyncio.run(analyzer.analyze("合成テキスト")).model_dump() == expected
