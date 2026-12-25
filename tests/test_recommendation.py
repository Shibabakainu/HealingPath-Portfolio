import pytest

from healingpath.models import CurrentState, Preferences, Spot
from healingpath.recommendation import (
    calculate_feasibility,
    calculate_final_score,
    calculate_user_need_vector,
    cosine_similarity,
    rank_spots,
)


def make_spot(spot_id: str, *, distance_min: float = 15, difficulty: int = 1, **attributes: float) -> Spot:
    defaults = dict(greenery=0.5, water=0.5, tree_density=0.5, quietness=0.5, openness=0.5)
    defaults.update(attributes)
    return Spot(spot_id, f"Spot {spot_id}", distance_min=distance_min, difficulty=difficulty, **defaults)


def test_user_need_vector_calculation() -> None:
    state = CurrentState(stress_level=8, cognitive_fatigue=6, social_need=-3)
    preferences = Preferences(green_pref=0.5, water_pref=0.2, open_pref=0.7)

    assert calculate_user_need_vector(state, preferences) == pytest.approx((0.56, 0.62, 0.68, 0.8, 0.7))


def test_cosine_similarity() -> None:
    assert cosine_similarity((1, 0), (1, 0)) == pytest.approx(1.0)
    assert cosine_similarity((1, 0), (0, 1)) == pytest.approx(0.0)


def test_feasibility_calculation() -> None:
    result = calculate_feasibility(distance_min=30, difficulty=5, cognitive_fatigue=8, max_accept_min=60)

    assert result.distance_factor == pytest.approx(2 / 3)
    assert result.difficulty_penalty == pytest.approx(0.6)
    assert result.score == pytest.approx(0.4)


def test_final_score() -> None:
    assert calculate_final_score(0.8, 0.5) == pytest.approx(0.4)


def test_ranking_sorts_descending_and_keeps_intermediate_values() -> None:
    state = CurrentState(stress_level=8, cognitive_fatigue=8, social_need=-4)
    preferences = Preferences(green_pref=0.8, water_pref=0.8, open_pref=0.3)
    distant = make_spot("distant", distance_min=100, difficulty=8, greenery=0.9, water=0.9, tree_density=0.9, quietness=0.9, openness=0.3)
    nearby = make_spot("nearby", distance_min=10, difficulty=1)

    results = rank_spots(state, preferences, [distant, nearby], max_accept_min=60)

    assert [result.spot_id for result in results] == ["nearby", "distant"]
    assert [result.rank for result in results] == [1, 2]
    assert results[0].user_need_vector == results[1].user_need_vector
    assert results[0].spot_vector == nearby.vector


def test_boundary_values_are_valid_and_scores_stay_in_range() -> None:
    state = CurrentState(stress_level=0, cognitive_fatigue=0, social_need=-5)
    preferences = Preferences(green_pref=0, water_pref=0, open_pref=1)
    spot = make_spot("boundary", distance_min=0, difficulty=1, greenery=0, water=0, tree_density=0, quietness=0.5, openness=1)

    result = rank_spots(state, preferences, [spot], max_accept_min=1)[0]

    assert result.user_need_vector == pytest.approx((0, 0, 0, 0.5, 1))
    assert 0 <= result.match_score <= 1
    assert result.distance_factor == 1
    assert result.difficulty_penalty == 1
    assert 0 <= result.final_score <= 1


def test_zero_vector_safety() -> None:
    assert cosine_similarity((0, 0, 0), (1, 2, 3)) == 0.0
    assert cosine_similarity((1, 2, 3), (0, 0, 0)) == 0.0


def test_invalid_questionnaire_values_are_rejected() -> None:
    with pytest.raises(ValueError):
        CurrentState(stress_level=11, cognitive_fatigue=0, social_need=0)
    with pytest.raises(ValueError):
        CurrentState(stress_level=1.5, cognitive_fatigue=0, social_need=0)
    with pytest.raises(ValueError):
        Preferences(green_pref=-0.1, water_pref=0, open_pref=0)


def test_research_example_actionability_can_outrank_environmental_match() -> None:
    """A better environment match can lose when it is not practically actionable.

    With max_accept_min=60, Spot A's 90-minute distance reaches the cutoff:
    max(0, 1 - 90 / (60 * 1.5)) = 0.
    """
    user_vector = (0.6, 0.8, 0.7, 0.9, 0.3)
    spot_a = make_spot("A", distance_min=90, difficulty=6, greenery=0.7, water=0.9, tree_density=0.8, quietness=0.9, openness=0.4)
    spot_b = make_spot("B", distance_min=15, difficulty=1, greenery=0.5, water=0.1, tree_density=0.3, quietness=0.3, openness=0.6)

    match_a = cosine_similarity(user_vector, spot_a.vector)
    match_b = cosine_similarity(user_vector, spot_b.vector)
    feasibility_a = calculate_feasibility(spot_a.distance_min, spot_a.difficulty, cognitive_fatigue=8, max_accept_min=60)
    feasibility_b = calculate_feasibility(spot_b.distance_min, spot_b.difficulty, cognitive_fatigue=8, max_accept_min=60)

    assert match_a > match_b
    assert calculate_final_score(match_b, feasibility_b.score) > calculate_final_score(match_a, feasibility_a.score)
    assert feasibility_a.distance_factor == pytest.approx(0.0)
    assert feasibility_a.difficulty_penalty == pytest.approx(0.52)
    assert feasibility_a.score == pytest.approx(0.0)
    assert feasibility_b.distance_factor == pytest.approx(5 / 6)
    assert feasibility_b.difficulty_penalty == pytest.approx(0.92)
    assert feasibility_b.score == pytest.approx(23 / 30)
