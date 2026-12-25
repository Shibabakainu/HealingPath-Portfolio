"""Closed, versioned research snapshots. No raw text, coordinates or arbitrary blobs."""
from typing import Annotated, Literal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field, StrictInt, StrictBool, StrictStr, model_validator
from .text_analysis import TextInterpretation, ReasonCode, MAX_TEXT_LENGTH
from .personalization_rules import Epochs, Positive
from .eligibility import outcome
from .models import CurrentState, Preferences
from .recommendation import calculate_user_need_vector


class Closed(BaseModel):
    model_config = ConfigDict(extra='forbid', frozen=True, allow_inf_nan=False)


class State(Closed):
    stress_level: Annotated[StrictInt, Field(ge=0, le=10)]
    cognitive_fatigue: Annotated[StrictInt, Field(ge=0, le=10)]
    social_need: Annotated[StrictInt, Field(ge=-5, le=5)]


class Prefs(Closed):
    green_pref: Annotated[float, Field(strict=True, ge=0, le=1)]
    water_pref: Annotated[float, Field(strict=True, ge=0, le=1)]
    open_pref: Annotated[float, Field(strict=True, ge=0, le=1)]


class CreateExperience(Closed):
    client_request_id: UUID
    current_state: State
    emotion_text: Annotated[StrictStr, Field(max_length=MAX_TEXT_LENGTH)] | None = None


class StateSnapshot(Closed):
    baseline: State
    effective: State


class ProfileSnapshot(Closed):
    base: Prefs
    request: Prefs
    effective: Prefs
    max_accept_min: Annotated[float, Field(strict=True, gt=0)]
    transport_mode: Literal['walk','bicycle','public_transport','car']
    # No derived personalization exists before 4.6.
    personalization_revision: None = None
    profile_revision: Annotated[StrictInt, Field(ge=1)]


Identifier = Annotated[StrictStr, Field(min_length=1, max_length=160, pattern=r'^[A-Za-z0-9._:+/-]+$')]


class AnalysisSnapshot(Closed):
    text_used: StrictBool
    status: Literal['not_requested','applied','no_change','fallback']
    reason_code: ReasonCode | None
    steps: TextInterpretation
    provider: Identifier | None
    model: Identifier | None
    prompt_version: Identifier
    schema_version: Identifier
    merge_policy_version: Identifier


class Versions(Closed):
    snapshot_schema: Literal['experience-v1']
    recommendation: Identifier
    ordered_dataset: Identifier
    text_prompt: Identifier
    text_schema: Identifier
    text_merge: Identifier
    journey_policy: Identifier
    activity_policy: Identifier
    personalization_rule: None = None


class TopResult(Closed):
    spot_id: Annotated[StrictStr, Field(min_length=1, max_length=80)]
    rank: Annotated[StrictInt, Field(ge=1, le=6)]
    match_score: Annotated[float, Field(ge=0, le=1)]
    feasibility: Annotated[float, Field(ge=0, le=1)]
    final_score: Annotated[float, Field(ge=0, le=1)]


class Snapshot(Closed):
    state_snapshot: StateSnapshot
    profile_snapshot: ProfileSnapshot
    analysis_snapshot: AnalysisSnapshot
    versions: Versions
    top6_snapshot: Annotated[list[TopResult], Field(min_length=6, max_length=6)]

    @model_validator(mode='after')
    def ordered(self):
        if [r.rank for r in self.top6_snapshot] != list(range(1,7)) or len({r.spot_id for r in self.top6_snapshot})!=6:
            raise ValueError('invalid_top6')
        return self


class Adjustments(Closed):
    green_pref: Annotated[float, Field(strict=True, ge=-.2, le=.2)]
    water_pref: Annotated[float, Field(strict=True, ge=-.2, le=.2)]
    open_pref: Annotated[float, Field(strict=True, ge=-.2, le=.2)]


class ProfileSnapshotV2(ProfileSnapshot):
    personalization_revision: Positive
    personalization_enabled: StrictBool
    personalization_rule: Literal['environment-feedback-aggregate-v1']
    reset_epochs: Epochs
    learned_adjustments: Adjustments

    @model_validator(mode='after')
    def consistent_personalization(self):
        for d in ('green','water','open'):
            key=d+'_pref';a=getattr(self.learned_adjustments,key)
            if getattr(self.reset_epochs,d)>self.personalization_revision:raise ValueError('invalid_epoch')
            if not self.personalization_enabled and a!=0:raise ValueError('disabled_adjustment')
            if getattr(self.request,key)!=max(0.,min(1.,getattr(self.base,key)+a)):raise ValueError('invalid_personalized_input')
        return self


class VersionsV2(Versions):
    snapshot_schema: Literal['experience-v2']
    personalization_rule: Literal['environment-feedback-aggregate-v1']


class SnapshotV2(Snapshot):
    profile_snapshot: ProfileSnapshotV2
    versions: VersionsV2


class VersionsV3(VersionsV2):
    snapshot_schema: Literal['experience-v3']
    recommendation_contract: Literal['positive-score-v1']


class SnapshotV3(SnapshotV2):
    versions: VersionsV3
    # Retain the existing JSON column name; v1/v2 still require exactly six.
    top6_snapshot: Annotated[list[TopResult], Field(max_length=6)]

    @model_validator(mode='after')
    def ordered(self):
        results = self.top6_snapshot
        if ([r.rank for r in results] != list(range(1, len(results) + 1)) or
                len({r.spot_id for r in results}) != len(results) or
                any(r.final_score <= 0 for r in results)):
            raise ValueError('invalid_eligible_results')
        need = calculate_user_need_vector(CurrentState(**self.state_snapshot.effective.model_dump()),
                                          Preferences(**self.profile_snapshot.effective.model_dump()))
        if results and outcome(need, results) == 'insufficient_need':
            raise ValueError('invalid_zero_need_results')
        return self


class DiscoveryResult(Closed):
    spot_id: Annotated[StrictStr, Field(min_length=1, max_length=80)]
    rank: Annotated[StrictInt, Field(ge=1, le=6)]
    group: Literal['recommendations', 'environmental_discovery']
    travel_retained: StrictBool = True
    match_score: Annotated[float, Field(gt=0, le=1)]
    feasibility: Annotated[float, Field(ge=0, le=1)] | None
    final_score: Annotated[float, Field(gt=0, le=1)] | None
    travel_time_min: Annotated[float, Field(gt=0, le=10080)] | None
    distance_factor: Annotated[float, Field(ge=0, le=1)] | None
    difficulty_penalty: Annotated[float, Field(ge=0, le=1)] | None

    @model_validator(mode='after')
    def travel_known(self):
        values=(self.feasibility,self.final_score,self.travel_time_min,self.distance_factor,self.difficulty_penalty)
        if ((self.group=='environmental_discovery' or not self.travel_retained) and any(v is not None for v in values) or
                self.group=='recommendations' and self.travel_retained and any(v is None for v in values)):
            raise ValueError('invalid_discovery_travel')
        return self


class DiscoveryVersions(VersionsV2):
    snapshot_schema: Literal['experience-discovery-v1']
    origin_id: Identifier
    destination_region: Literal['kobe', 'osaka', 'tokyo']
    discovery_catalog: Identifier


class DiscoverySnapshot(SnapshotV2):
    versions: DiscoveryVersions
    top6_snapshot: Annotated[list[DiscoveryResult], Field(max_length=12)]

    @model_validator(mode='after')
    def ordered(self):
        if len({r.spot_id for r in self.top6_snapshot})!=len(self.top6_snapshot):
            raise ValueError('duplicate_discovery_result')
        for group in ('recommendations','environmental_discovery'):
            rows=[r for r in self.top6_snapshot if r.group==group]
            if [r.rank for r in rows]!=list(range(1,len(rows)+1)):
                raise ValueError('invalid_discovery_order')
        return self


def parse_snapshot(value):
    # All versions remain closed; unknown versions fail instead of being coerced.
    versions=value.get('versions')
    if isinstance(versions,dict) and versions.get('snapshot_schema')=='experience-discovery-v1':
        return DiscoverySnapshot.model_validate(value)
    if isinstance(versions,dict) and versions.get('snapshot_schema')=='experience-v3':
        return SnapshotV3.model_validate(value)
    if isinstance(versions,dict) and versions.get('snapshot_schema')=='experience-v2':
        return SnapshotV2.model_validate(value)
    return Snapshot.model_validate(value)


Duration = Annotated[StrictInt, Field(ge=5, le=30)]
EndReason = Literal['reflection','stop_for_today','new_experience','logout']
Activity = Literal['water_observation','greenery_observation','tree_observation','wide_view_observation','independent_pause','short_low_effort_walk','seated_rest']


class Interaction(Closed):
    selected_spot_id: Annotated[StrictStr, Field(min_length=1,max_length=80)] | None = None
    # Guard activity writes against a selection changed by another tab/request.
    spot_id: Annotated[StrictStr, Field(min_length=1,max_length=80)] | None = None
    arrival_confirmed: StrictBool | None = None
    readiness_mode: Literal['rest','short','continue','stop'] | None = None
    requested_duration_min: Duration | None = None
    activity_duration_min: Duration | None = None
    activity_family: Activity | None = None
    end_reason: EndReason | None = None
