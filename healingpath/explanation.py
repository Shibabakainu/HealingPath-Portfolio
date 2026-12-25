"""Closed presentation data, assembled from canonical results without reranking."""
from typing import Annotated, Literal
from pydantic import Field
from .experience_schemas import Closed, Prefs, Adjustments
from .eligibility import RecommendationStatus

Unit = Annotated[float, Field(ge=0, le=1)]
Vector = tuple[Unit, Unit, Unit, Unit, Unit]


class ExplainedSpot(Closed):
    spot_id: str
    spot_vector: Vector
    match_score: Unit
    feasibility: Unit
    final_score: Unit
    distance_factor: Unit
    difficulty_penalty: Unit
    reference_travel_min: Annotated[float, Field(ge=0)]
    difficulty: Annotated[int, Field(ge=1, le=10)]


class PersonalizedInput(Closed):
    base: Prefs
    adjustment: Adjustments
    personalized: Prefs


class TextEffect(Closed):
    status: Literal['not_requested', 'applied', 'no_change', 'fallback']


class Explanation(Closed):
    version: Literal['recommendation-explanation-v1'] = 'recommendation-explanation-v1'
    need_vector: Vector
    max_accept_min: Annotated[float, Field(gt=0)]
    fatigue_used: Annotated[int, Field(ge=0, le=10)]
    spots: Annotated[list[ExplainedSpot], Field(min_length=6, max_length=6)]
    personalization: PersonalizedInput | None
    text: TextEffect


class ExplanationV2(Explanation):
    version: Literal['recommendation-explanation-v2'] = 'recommendation-explanation-v2'
    status: RecommendationStatus
    spots: Annotated[list[ExplainedSpot], Field(max_length=6)]


def build_explanation(need_vector, items, max_accept_min, analysis, profile_context=None, status=None):
    """Copy the exact scored values. No new formula or external provider work."""
    personal = None
    if profile_context and profile_context.get('personalization_enabled'):
        personal = PersonalizedInput(base=profile_context['base'],
            adjustment=profile_context['learned_adjustments'], personalized=profile_context['request'])
    model = Explanation if status is None else ExplanationV2
    return model(**({} if status is None else {'status': status}), need_vector=tuple(need_vector), max_accept_min=max_accept_min,
        fatigue_used=analysis.effective_state.cognitive_fatigue,
        spots=[ExplainedSpot(**{k: item[k] for k in (
            'spot_id', 'spot_vector', 'match_score', 'feasibility', 'final_score',
            'distance_factor', 'difficulty_penalty', 'difficulty')},
            reference_travel_min=item['travel_time_min']) for item in items[:6]],
        personalization=personal, text=TextEffect(status=analysis.status))
