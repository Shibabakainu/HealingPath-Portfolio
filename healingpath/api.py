"""Minimal FastAPI interface for the deterministic HealingPath engine."""

import os
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, StrictInt, StrictStr

from .models import CurrentState, Preferences
from .recommendation import rank_spots, calculate_user_need_vector
from .eligibility import CONTRACT, RecommendationStatus, eligible_results
from .sample_spots import SAMPLE_SPOTS
from .text_analysis import AnalysisMetadata, MAX_TEXT_LENGTH, TextAnalyzer, get_text_analyzer, resolve_analysis
from .journey import JourneyRequestGuard, router as journey_router
from .auth import router as auth_router
from .experiences import router as experiences_router
from .feedback import router as feedback_router
from .personalization import router as personalization_router
from .engagement import router as engagement_router
from .security import RequestProtection, provider_budget, public_route_budget
from .explanation import ExplanationV2, build_explanation
from .discovery import router as discovery_router
from .passwords import PasswordUnavailable, PasswordBusy
from .proxy import cors_origins
from .readiness import database_ready


class StateRequest(BaseModel):
    """Validated current-state questionnaire input accepted by the API."""

    stress_level: Annotated[StrictInt, Field(ge=0, le=10)]
    cognitive_fatigue: Annotated[StrictInt, Field(ge=0, le=10)]
    social_need: Annotated[StrictInt, Field(ge=-5, le=5)]


class ProfileRequest(BaseModel):
    """Validated profile preferences accepted by the API."""

    green_pref: Annotated[float, Field(ge=0, le=1)]
    water_pref: Annotated[float, Field(ge=0, le=1)]
    open_pref: Annotated[float, Field(ge=0, le=1)]


class RecommendationRequest(BaseModel):
    """Request body for deterministic recommendations."""

    state: StateRequest
    profile: ProfileRequest
    max_accept_min: Annotated[float, Field(gt=0, allow_inf_nan=False)]
    emotion_text: Annotated[StrictStr, Field(max_length=MAX_TEXT_LENGTH)] | None = None


class RecommendationItemResponse(BaseModel):
    """One scored recommendation, including explainability values."""

    spot_id: str
    spot_name: str
    description: str
    area: str
    travel_time_min: float
    difficulty: int
    spot_vector: list[float]
    match_score: float
    distance_factor: float
    difficulty_penalty: float
    feasibility: float
    final_score: float
    rank: int


class RecommendationsResponse(BaseModel):
    """Ranked API response and the user vector used to create it."""

    recommendation_contract: Literal['positive-score-v1'] = CONTRACT
    status: RecommendationStatus
    user_need_vector: list[float]
    recommendations: Annotated[list[RecommendationItemResponse], Field(max_length=6)]
    analysis: AnalysisMetadata
    explanation: ExplanationV2


app = FastAPI(title="HealingPath API", version="0.1.0")
app.add_middleware(JourneyRequestGuard)
app.add_middleware(RequestProtection)
app.include_router(journey_router,dependencies=[Depends(public_route_budget)])
app.include_router(auth_router)
app.include_router(experiences_router)
app.include_router(feedback_router)
app.include_router(personalization_router)
app.include_router(engagement_router)
app.include_router(discovery_router)

# Explicit local origins keep development flexible without allowing every origin.
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins(),
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
    allow_headers=["Content-Type", "X-CSRF-Token"],
)


@app.exception_handler(RequestValidationError)
async def sanitized_validation_error(request: Request, error: RequestValidationError) -> JSONResponse:
    """Keep 422 validation semantics without echoing raw text, request bodies, or exception context."""
    return JSONResponse(status_code=422, content={
        "detail": [{"loc": list(item["loc"]), "type": item["type"]} for item in error.errors()]
    }, headers={"Cache-Control": "no-store"})


@app.get("/api/health")
def health() -> dict[str, str]:
    """Return a lightweight confirmation that the backend is running."""
    return {"status": "ok"}


@app.exception_handler(PasswordUnavailable)
async def password_unavailable(request: Request, error: PasswordUnavailable):
    return JSONResponse({'detail':'authentication_busy' if isinstance(error,PasswordBusy) else 'authentication_unavailable'},
        status_code=503,headers={'Cache-Control':'no-store','Retry-After':'1'})


@app.get('/api/ready')
def readiness():
    ready=database_ready()
    return JSONResponse({'status':'ready' if ready else 'not_ready'},status_code=200 if ready else 503,
        headers={'Cache-Control':'no-store'})


@app.post("/api/recommendations", response_model=RecommendationsResponse)
async def recommendations(
    request: RecommendationRequest,
    http_request: Request,
    response: Response,
    analyzer: Annotated[TextAnalyzer, Depends(get_text_analyzer)],
) -> RecommendationsResponse:
    """Rank local sample spots through the existing deterministic engine."""
    state = CurrentState(**request.state.model_dump())
    preferences = Preferences(**request.profile.model_dump())
    if request.emotion_text and request.emotion_text.strip() and analyzer.provider:
        async with provider_budget('text',http_request):
            analysis = await resolve_analysis(request.emotion_text, state, preferences, analyzer)
    else:analysis = await resolve_analysis(request.emotion_text, state, preferences, analyzer)
    response.headers["Cache-Control"] = "no-store"
    results = rank_spots(
        analysis.effective_state,
        analysis.effective_profile,
        [sample.spot for sample in SAMPLE_SPOTS],
        request.max_accept_min,
    )
    need = calculate_user_need_vector(analysis.effective_state, analysis.effective_profile)
    status, results = eligible_results(need, results)
    samples_by_id = {sample.spot.spot_id: sample for sample in SAMPLE_SPOTS}

    items = [
        dict(spot_id=r.spot_id, spot_vector=list(r.spot_vector), match_score=r.match_score,
             feasibility=r.feasibility, final_score=r.final_score, distance_factor=r.distance_factor,
             difficulty_penalty=r.difficulty_penalty, difficulty=samples_by_id[r.spot_id].spot.difficulty,
             travel_time_min=samples_by_id[r.spot_id].spot.distance_min) for r in results
    ]
    return RecommendationsResponse(
        status=status,
        explanation=build_explanation(need, items, request.max_accept_min, analysis, status=status),
        analysis=analysis,
        user_need_vector=list(need),
        recommendations=[
            RecommendationItemResponse(
                spot_id=result.spot_id,
                spot_name=result.spot_name,
                description=samples_by_id[result.spot_id].description,
                area=samples_by_id[result.spot_id].area,
                travel_time_min=samples_by_id[result.spot_id].spot.distance_min,
                difficulty=samples_by_id[result.spot_id].spot.difficulty,
                spot_vector=list(result.spot_vector),
                match_score=result.match_score,
                distance_factor=result.distance_factor,
                difficulty_penalty=result.difficulty_penalty,
                feasibility=result.feasibility,
                final_score=result.final_score,
                rank=result.rank,
            )
            for result in results
        ],
    )
