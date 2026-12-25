"""Versioned result eligibility, separate from the unchanged scoring engine."""
from typing import Literal

CONTRACT = 'positive-score-v1'
LEGACY_CONTRACT = 'legacy-top6-v1'
RecommendationStatus = Literal['ok', 'partial', 'no_match', 'insufficient_need']


def outcome(need_vector, results) -> RecommendationStatus:
    # This is the same zero-norm test used by cosine_similarity (no epsilon).
    if sum(value * value for value in need_vector) == 0:
        return 'insufficient_need'
    if not results:
        return 'no_match'
    return 'ok' if len(results) == 6 else 'partial'


def eligible_results(need_vector, ranked):
    """Keep canonical precision and deterministic order; never fill with zeroes."""
    results = [r for r in ranked if r.final_score > 0][:6]
    status = outcome(need_vector, results)
    return status, [] if status == 'insufficient_need' else results
