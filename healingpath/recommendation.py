"""Transparent, deterministic scoring functions for HealingPath."""

from dataclasses import dataclass
from math import sqrt
from typing import Sequence

from .models import CurrentState, Preferences, Spot

Vector = tuple[float, float, float, float, float]


@dataclass(frozen=True)
class Feasibility:
    """The intermediate values of the practical feasibility calculation."""

    distance_factor: float
    difficulty_penalty: float
    score: float


@dataclass(frozen=True)
class RecommendationResult:
    """A scored spot, retaining all values needed for later explanations."""

    spot_id: str
    spot_name: str
    user_need_vector: Vector
    spot_vector: Vector
    match_score: float
    distance_factor: float
    difficulty_penalty: float
    feasibility: float
    final_score: float
    rank: int


def calculate_user_need_vector(state: CurrentState, preferences: Preferences) -> Vector:
    """Convert current state and profile preferences into the specified need vector.

    A lower ``social_need`` represents a stronger preference for being alone.
    Therefore, ``1 - social_n`` increases the quietness need for users who
    prefer solitude, while stress raises quietness need independently.
    """
    stress_n = state.stress_level / 10
    fatigue_n = state.cognitive_fatigue / 10
    social_n = (state.social_need + 5) / 10

    return (
        0.6 * fatigue_n + 0.4 * preferences.green_pref,
        0.7 * stress_n + 0.3 * preferences.water_pref,
        0.6 * fatigue_n + 0.4 * stress_n,
        0.5 * stress_n + 0.5 * (1 - social_n),  # quietness: stress + solitude preference
        preferences.open_pref,
    )


def cosine_similarity(user_vector: Sequence[float], spot_vector: Sequence[float]) -> float:
    """Return cosine similarity, treating either zero vector as a zero match."""
    if len(user_vector) != len(spot_vector):
        raise ValueError("Vectors must have the same number of dimensions.")

    dot_product = sum(user * spot for user, spot in zip(user_vector, spot_vector))
    user_norm = sqrt(sum(value * value for value in user_vector))
    spot_norm = sqrt(sum(value * value for value in spot_vector))
    if user_norm == 0 or spot_norm == 0:
        return 0.0
    return max(0.0, min(1.0, dot_product / (user_norm * spot_norm)))


def calculate_feasibility(
    distance_min: float,
    difficulty: int,
    cognitive_fatigue: int,
    max_accept_min: float,
) -> Feasibility:
    """Calculate distance and difficulty feasibility from the specified formula.

    The distance factor becomes zero at ``max_accept_min * 1.5`` minutes and
    remains zero beyond that cutoff.
    """
    if distance_min < 0:
        raise ValueError("distance_min must be zero or greater.")
    if isinstance(difficulty, bool) or not isinstance(difficulty, int) or not 1 <= difficulty <= 10:
        raise ValueError("difficulty must be an integer between 1 and 10.")
    if (
        isinstance(cognitive_fatigue, bool)
        or not isinstance(cognitive_fatigue, int)
        or not 0 <= cognitive_fatigue <= 10
    ):
        raise ValueError("cognitive_fatigue must be an integer between 0 and 10.")
    if max_accept_min <= 0:
        raise ValueError("max_accept_min must be greater than zero.")

    distance_factor = max(0.0, 1 - distance_min / (max_accept_min * 1.5))
    difficulty_penalty = 1 - (difficulty / 10) * (cognitive_fatigue / 10)
    score = max(0.0, distance_factor * difficulty_penalty)
    return Feasibility(distance_factor, difficulty_penalty, score)


def calculate_final_score(match_score: float, feasibility: float) -> float:
    """Combine environmental match and practical feasibility into one score."""
    if not 0 <= match_score <= 1:
        raise ValueError("match_score must be between 0 and 1.")
    if not 0 <= feasibility <= 1:
        raise ValueError("feasibility must be between 0 and 1.")
    return match_score * feasibility


def rank_spots(
    state: CurrentState,
    preferences: Preferences,
    spots: Sequence[Spot],
    max_accept_min: float,
) -> list[RecommendationResult]:
    """Score every spot and return it in descending final-score order."""
    user_vector = calculate_user_need_vector(state, preferences)
    unranked_results = []
    for spot in spots:
        match_score = cosine_similarity(user_vector, spot.vector)
        feasibility = calculate_feasibility(
            spot.distance_min, spot.difficulty, state.cognitive_fatigue, max_accept_min
        )
        unranked_results.append(
            RecommendationResult(
                spot_id=spot.spot_id,
                spot_name=spot.spot_name,
                user_need_vector=user_vector,
                spot_vector=spot.vector,
                match_score=match_score,
                distance_factor=feasibility.distance_factor,
                difficulty_penalty=feasibility.difficulty_penalty,
                feasibility=feasibility.score,
                final_score=calculate_final_score(match_score, feasibility.score),
                rank=0,
            )
        )

    ordered_results = sorted(unranked_results, key=lambda result: result.final_score, reverse=True)
    return [
        RecommendationResult(**{**result.__dict__, "rank": index})
        for index, result in enumerate(ordered_results, start=1)
    ]
