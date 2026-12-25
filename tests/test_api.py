import pytest

from fastapi.testclient import TestClient

from healingpath.api import app
from healingpath.sample_spots import SAMPLE_SPOTS
from healingpath.models import CurrentState, Preferences
from healingpath.recommendation import rank_spots
from healingpath.text_analysis import AnalysisUnavailable, DisabledAnalyzer, get_text_analyzer, zero_steps


client = TestClient(app)

VALID_REQUEST = {
    "state": {"stress_level": 8, "cognitive_fatigue": 7, "social_need": -3},
    "profile": {"green_pref": 0.7, "water_pref": 0.6, "open_pref": 0.4},
    "max_accept_min": 60,
}


def test_health_returns_ok() -> None:
    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_recommendations_return_ranked_explainable_results() -> None:
    response = client.post("/api/recommendations", json=VALID_REQUEST)

    assert response.status_code == 200
    body = response.json()
    assert len(body["user_need_vector"]) == 5
    assert len(body["recommendations"]) == 6

    scores = [item["final_score"] for item in body["recommendations"]]
    assert scores == sorted(scores, reverse=True)

    for expected_rank, item in enumerate(body["recommendations"], start=1):
        assert item["rank"] == expected_rank
        assert len(item["spot_vector"]) == 5
        for field in (
            "match_score",
            "distance_factor",
            "difficulty_penalty",
            "feasibility",
            "final_score",
        ):
            assert field in item


def test_invalid_state_values_return_validation_error() -> None:
    invalid_request = {**VALID_REQUEST, "state": {**VALID_REQUEST["state"], "stress_level": 11}}

    response = client.post("/api/recommendations", json=invalid_request)

    assert response.status_code == 422


def test_presentation_metadata_preserves_eligible_engine_ranking_and_scores() -> None:
    response = client.post("/api/recommendations", json=VALID_REQUEST)
    assert response.status_code == 200
    items = response.json()["recommendations"]
    expected = rank_spots(
        CurrentState(**VALID_REQUEST["state"]),
        Preferences(**VALID_REQUEST["profile"]),
        [sample.spot for sample in SAMPLE_SPOTS],
        VALID_REQUEST["max_accept_min"],
    )
    expected = [r for r in expected if r.final_score > 0][:6]
    samples = {sample.spot.spot_id: sample for sample in SAMPLE_SPOTS}
    assert len(items[:6]) == 6
    assert [item["spot_id"] for item in items] == [result.spot_id for result in expected]
    for item, result in zip(items, expected):
        sample = samples[item["spot_id"]]
        assert item["area"] == sample.area
        assert item["travel_time_min"] == sample.spot.distance_min
        assert item["difficulty"] == sample.spot.difficulty
        assert item["spot_vector"] == list(sample.spot.vector)
        for field in ("rank", "match_score", "distance_factor", "difficulty_penalty", "final_score"):
            assert item[field] == getattr(result, field)
        assert item["feasibility"] == result.feasibility


def test_non_positive_maximum_travel_time_is_rejected() -> None:
    invalid_request = {**VALID_REQUEST, "max_accept_min": 0}

    response = client.post("/api/recommendations", json=invalid_request)

    assert response.status_code == 422


def test_profile_preferences_change_need_vector_and_match_scores() -> None:
    low = {**VALID_REQUEST, "profile": {"green_pref": 0.25, "water_pref": 0.25, "open_pref": 0.25}}
    high = {**VALID_REQUEST, "profile": {"green_pref": 0.75, "water_pref": 0.75, "open_pref": 0.75}}
    low_response = client.post("/api/recommendations", json=low)
    high_response = client.post("/api/recommendations", json=high)
    assert low_response.status_code == high_response.status_code == 200
    low_body, high_body = low_response.json(), high_response.json()
    assert low_body["user_need_vector"] == pytest.approx((0.52, 0.635, 0.74, 0.8, 0.25))
    assert high_body["user_need_vector"] == pytest.approx((0.72, 0.785, 0.74, 0.8, 0.75))
    low_items = {item["spot_id"]: item for item in low_body["recommendations"]}
    assert any(
        item["match_score"] != low_items[item["spot_id"]]["match_score"]
        for item in high_body["recommendations"]
    )


def test_acceptable_travel_time_changes_feasibility_without_changing_match() -> None:
    short = client.post("/api/recommendations", json={**VALID_REQUEST, "max_accept_min": 15})
    long = client.post("/api/recommendations", json={**VALID_REQUEST, "max_accept_min": 60})
    assert short.status_code == long.status_code == 200
    short_items = {item["spot_id"]: item for item in short.json()["recommendations"]}
    for item in long.json()["recommendations"]:
        if item['spot_id'] not in short_items:
            assert item['travel_time_min'] >= 22.5
            continue
        previous = short_items[item["spot_id"]]
        assert item["match_score"] == previous["match_score"]
        assert item["difficulty_penalty"] == previous["difficulty_penalty"]
        assert previous["distance_factor"] == pytest.approx(max(0, 1 - item["travel_time_min"] / 22.5))
        assert item["distance_factor"] == pytest.approx(max(0, 1 - item["travel_time_min"] / 90))
        assert item["feasibility"] > previous["feasibility"]


@pytest.fixture
def text_analyzer():
    class FakeAnalyzer:
        provider, model, timeout_seconds = "fake", "offline", 1
        output = zero_steps().model_dump()
        failure = None
        calls = None
        async def analyze(self, text):
            self.calls.append(text)
            if self.failure:
                raise self.failure
            return self.output
    fake = FakeAnalyzer()
    fake.calls = []
    app.dependency_overrides[get_text_analyzer] = lambda: fake
    try:
        yield fake
    finally:
        app.dependency_overrides.pop(get_text_analyzer, None)


@pytest.mark.parametrize("text", [None, "", "   \n\t"])
def test_no_text_preserves_existing_engine_results_and_skips_analyzer(text_analyzer, text):
    baseline = client.post("/api/recommendations", json=VALID_REQUEST).json()
    response = client.post("/api/recommendations", json={**VALID_REQUEST, "emotion_text": text})
    assert response.status_code == 200
    body = response.json()
    assert body["recommendations"] == baseline["recommendations"]
    assert body["user_need_vector"] == baseline["user_need_vector"]
    assert body["analysis"]["status"] == "not_requested"
    assert text_analyzer.calls == []


def test_six_field_example_matches_existing_engine_and_does_not_accumulate(text_analyzer):
    text_analyzer.output = {**zero_steps().model_dump(), "fatigue_step": 1, "social_step": -1, "water_pref_step": 1}
    request = {
        "state": {"stress_level": 7, "cognitive_fatigue": 5, "social_need": 0},
        "profile": {"green_pref": .5, "water_pref": .5, "open_pref": .75},
        "max_accept_min": 60,
        "emotion_text": "今日はかなり疲れていて、人と会わずに海を見ながらゆっくりしたい。",
    }
    first = client.post("/api/recommendations", json=request)
    assert first.status_code == 200
    body = first.json()
    assert client.post("/api/recommendations", json=request).json() == body
    metadata = body["analysis"]
    assert metadata["status"] == "applied"
    assert metadata["effective_state"] == {"stress_level": 7, "cognitive_fatigue": 6, "social_need": -1}
    assert metadata["effective_profile"] == {"green_pref": .5, "water_pref": .75, "open_pref": .75}
    assert metadata["actual_state_delta"] == {"stress_level": 0, "cognitive_fatigue": 1, "social_need": -1}
    expected = [r for r in rank_spots(CurrentState(7, 6, -1), Preferences(.5, .75, .75), [s.spot for s in SAMPLE_SPOTS], 60) if r.final_score > 0][:6]
    assert [r["spot_id"] for r in body["recommendations"]] == [r.spot_id for r in expected]
    for actual, result in zip(body["recommendations"], expected):
        for name in ("match_score", "distance_factor", "difficulty_penalty", "feasibility", "final_score", "rank"):
            assert actual[name] == getattr(result, name)
    assert text_analyzer.calls == [request["emotion_text"]] * 2
    assert request["emotion_text"] not in first.text
    assert first.headers["cache-control"] == "no-store"


@pytest.mark.parametrize("output,reason", [
    ({}, "invalid_output"),
    ({**zero_steps().model_dump(), "stress_step": True}, "invalid_output"),
    ({**zero_steps().model_dump(), "water_pref_step": 1, "max_accept_min": 120}, "invalid_output"),
    ("not structured", "invalid_output"),
])
def test_invalid_analysis_is_discarded_entirely(text_analyzer, output, reason):
    baseline = client.post("/api/recommendations", json=VALID_REQUEST).json()
    text_analyzer.output = output
    response = client.post("/api/recommendations", json={**VALID_REQUEST, "emotion_text": "synthetic text"})
    assert response.status_code == 200
    body = response.json()
    assert body["recommendations"] == baseline["recommendations"]
    assert body["analysis"]["status"] == "fallback"
    assert body["analysis"]["reason_code"] == reason
    assert body["analysis"]["steps"] == zero_steps().model_dump()


@pytest.mark.parametrize("failure,reason", [
    (TimeoutError(), "timeout"), (AnalysisUnavailable("refused"), "refused"),
    (AnalysisUnavailable("incomplete"), "incomplete"), (RuntimeError("private provider body"), "provider_error"),
])
def test_analysis_failures_preserve_valid_baseline_recommendations(text_analyzer, failure, reason, caplog):
    baseline = client.post("/api/recommendations", json=VALID_REQUEST).json()
    text_analyzer.failure = failure
    response = client.post("/api/recommendations", json={**VALID_REQUEST, "emotion_text": "private synthetic input"})
    assert response.status_code == 200
    body = response.json()
    assert body["recommendations"] == baseline["recommendations"]
    assert body["analysis"]["status"] == "fallback"
    assert body["analysis"]["reason_code"] == reason
    assert "private" not in response.text
    assert "private" not in caplog.text


@pytest.mark.parametrize("reason", ["disabled", "not_configured", "unsupported_provider", "invalid_configuration"])
def test_unavailable_provider_does_not_break_recommendations(text_analyzer, reason):
    app.dependency_overrides[get_text_analyzer] = lambda: DisabledAnalyzer(reason)
    response = client.post("/api/recommendations", json={**VALID_REQUEST, "emotion_text": "海を見たい。"})
    assert response.status_code == 200
    assert response.json()["analysis"]["status"] == "fallback"
    assert response.json()["analysis"]["reason_code"] == reason


def test_zero_and_fully_clamped_steps_report_no_change(text_analyzer):
    request = {**VALID_REQUEST, "emotion_text": "synthetic"}
    assert client.post("/api/recommendations", json=request).json()["analysis"]["reason_code"] == "zero_steps"
    text_analyzer.output = dict.fromkeys(zero_steps().model_dump(), 1)
    request.update(state={"stress_level": 10, "cognitive_fatigue": 10, "social_need": 5}, profile={"green_pref": 1, "water_pref": 1, "open_pref": 1})
    body = client.post("/api/recommendations", json=request).json()
    assert body["analysis"]["status"] == "no_change"
    assert body["analysis"]["reason_code"] == "clamped"
    assert not any(body["analysis"]["actual_state_delta"].values())
    assert not any(body["analysis"]["actual_profile_delta"].values())


def test_preference_only_changes_preserve_feasibility_but_fatigue_changes_penalty(text_analyzer):
    baseline = client.post("/api/recommendations", json=VALID_REQUEST).json()
    old = {r["spot_id"]: r for r in baseline["recommendations"]}
    text_analyzer.output = {**zero_steps().model_dump(), "water_pref_step": 1}
    water = client.post("/api/recommendations", json={**VALID_REQUEST, "emotion_text": "海を見たい。"}).json()
    assert all(r["feasibility"] == old[r["spot_id"]]["feasibility"] for r in water["recommendations"])
    text_analyzer.output = {**zero_steps().model_dump(), "fatigue_step": 1}
    fatigue = client.post("/api/recommendations", json={**VALID_REQUEST, "emotion_text": "疲れている。"}).json()
    for item in fatigue["recommendations"]:
        assert item["distance_factor"] == old[item["spot_id"]]["distance_factor"]
        assert item["difficulty_penalty"] == pytest.approx(1 - item["difficulty"] / 10 * .8)
        assert item["difficulty_penalty"] < old[item["spot_id"]]["difficulty_penalty"]


@pytest.mark.parametrize("patch", [
    {"state": {"stress_level": 11, "cognitive_fatigue": 5, "social_need": 0}},
    {"profile": {"green_pref": 2, "water_pref": .5, "open_pref": .5}},
    {"max_accept_min": "Infinity"}, {"max_accept_min": 0}, {"emotion_text": "あ" * 1001}, {"emotion_text": 123},
])
def test_invalid_request_remains_422_and_never_echoes_text(text_analyzer, patch, caplog):
    request = {**VALID_REQUEST, "emotion_text": "private synthetic marker", **patch}
    response = client.post("/api/recommendations", json=request)
    assert response.status_code == 422
    if isinstance(request["emotion_text"], str):
        assert request["emotion_text"] not in response.text
    assert "input" not in response.json()["detail"][0]
    assert "private synthetic marker" not in caplog.text
    assert text_analyzer.calls == []


def test_text_length_boundary_is_valid(text_analyzer):
    response = client.post("/api/recommendations", json={**VALID_REQUEST, "emotion_text": "あ" * 1000})
    assert response.status_code == 200
    assert text_analyzer.calls == ["あ" * 1000]


def test_actual_deltas_report_partial_clamping_not_requested_amount(text_analyzer):
    text_analyzer.output = {**zero_steps().model_dump(), "stress_step": 1, "water_pref_step": 1}
    response = client.post("/api/recommendations", json={
        **VALID_REQUEST, "state": {**VALID_REQUEST["state"], "stress_level": 10},
        "profile": {**VALID_REQUEST["profile"], "water_pref": .9}, "emotion_text": "synthetic",
    })
    analysis = response.json()["analysis"]
    assert analysis["status"] == "applied"
    assert analysis["actual_state_delta"]["stress_level"] == 0
    assert analysis["actual_profile_delta"]["water_pref"] == pytest.approx(.1)
