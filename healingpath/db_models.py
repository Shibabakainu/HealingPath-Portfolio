"""Authentication, profile and canonical experience entities."""
import uuid
from datetime import datetime, timezone
from sqlalchemy import String, Text, LargeBinary, ForeignKey, CheckConstraint, Integer, Float, JSON, Boolean, UniqueConstraint, Index
from sqlalchemy.types import TypeDecorator, DateTime
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def now():
    return datetime.now(timezone.utc)


class UTC(TypeDecorator):
    impl = DateTime
    cache_ok = True
    def process_bind_param(self, value, dialect):
        if value is None:return None
        if value.tzinfo is None:raise ValueError('UTC timestamp requires timezone')
        return value.astimezone(timezone.utc).replace(tzinfo=None)
    def process_result_value(self, value, dialect):
        return value.replace(tzinfo=timezone.utc) if value else None


class Base(DeclarativeBase):pass


class User(Base):
    __tablename__ = 'users'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda:str(uuid.uuid4()))
    participant_username: Mapped[str] = mapped_column(String(32), unique=True)
    password_hash: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UTC, default=now)
    consent_version: Mapped[str] = mapped_column(String(40))
    consented_at: Mapped[datetime] = mapped_column(UTC, default=now)
    __table_args__ = (CheckConstraint('participant_username = lower(participant_username)', name='username_lower'),)


class Invite(Base):
    __tablename__ = 'registration_invites'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda:str(uuid.uuid4()))
    token_digest: Mapped[bytes] = mapped_column(LargeBinary(32), unique=True)
    created_at: Mapped[datetime] = mapped_column(UTC, default=now)
    expires_at: Mapped[datetime] = mapped_column(UTC, index=True)
    redeemed_at: Mapped[datetime | None] = mapped_column(UTC)
    redeemed_user_id: Mapped[str | None] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), unique=True)
    __table_args__ = (CheckConstraint('(redeemed_at IS NULL AND redeemed_user_id IS NULL) OR (redeemed_at IS NOT NULL AND redeemed_user_id IS NOT NULL)', name='invite_consistency'), CheckConstraint('expires_at > created_at', name='invite_expiry'))


class Profile(Base):
    __tablename__ = 'profiles'
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), primary_key=True)
    green_pref: Mapped[float] = mapped_column(Float)
    water_pref: Mapped[float] = mapped_column(Float)
    open_pref: Mapped[float] = mapped_column(Float)
    max_accept_min: Mapped[float] = mapped_column(Float)
    transport_mode: Mapped[str] = mapped_column(String(20))
    revision: Mapped[int] = mapped_column(Integer, default=1)
    updated_at: Mapped[datetime] = mapped_column(UTC, default=now)
    __table_args__ = tuple(CheckConstraint(f'{k} >= 0 AND {k} <= 1', name=k+'_range') for k in ('green_pref','water_pref','open_pref')) + (CheckConstraint('max_accept_min > 0 AND max_accept_min <= 1.7976931348623157e308', name='travel_range'), CheckConstraint('revision >= 1', name='profile_revision'), CheckConstraint("transport_mode IN ('walk','bicycle','public_transport','car')", name='transport_mode'))


class AuthSession(Base):
    __tablename__ = 'auth_sessions'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda:str(uuid.uuid4()))
    user_id: Mapped[str | None] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'), index=True)
    token_digest: Mapped[bytes] = mapped_column(LargeBinary(32), unique=True)
    csrf_secret: Mapped[bytes] = mapped_column(LargeBinary(32))
    created_at: Mapped[datetime] = mapped_column(UTC, default=now)
    last_seen_at: Mapped[datetime] = mapped_column(UTC, default=now)
    expires_at: Mapped[datetime] = mapped_column(UTC, index=True)


class Experience(Base):
    __tablename__ = 'experience_sessions'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda:str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id', ondelete='CASCADE'))
    client_request_id: Mapped[str] = mapped_column(String(36))
    created_at: Mapped[datetime] = mapped_column(UTC, default=now)
    ended_at: Mapped[datetime | None] = mapped_column(UTC)
    end_reason: Mapped[str | None] = mapped_column(String(24))
    state_snapshot: Mapped[dict] = mapped_column(JSON)
    profile_snapshot: Mapped[dict] = mapped_column(JSON)
    analysis_snapshot: Mapped[dict] = mapped_column(JSON)
    versions: Mapped[dict] = mapped_column(JSON)
    top6_snapshot: Mapped[list] = mapped_column(JSON)
    selected_spot_id: Mapped[str | None] = mapped_column(String(80))
    selected_result: Mapped[dict | None] = mapped_column(JSON(none_as_null=True))
    journey_practicality: Mapped[str] = mapped_column(String(24), default='unknown')
    arrival_confirmed: Mapped[bool | None] = mapped_column(Boolean(create_constraint=True, name='arrival_boolean'))
    readiness_mode: Mapped[str | None] = mapped_column(String(12))
    requested_duration_min: Mapped[int | None] = mapped_column(Integer)
    activity_duration_min: Mapped[int | None] = mapped_column(Integer)
    activity_family: Mapped[str | None] = mapped_column(String(32))
    __table_args__ = (
        UniqueConstraint('user_id','client_request_id',name='experience_request_unique'),
        Index('ix_experience_owner_created','user_id','created_at','id'),
        CheckConstraint("journey_practicality IN ('within_tolerance','exceeds_tolerance','unknown')",name='experience_practicality'),
        CheckConstraint("readiness_mode IS NULL OR readiness_mode IN ('rest','short','continue','stop')",name='experience_readiness'),
        CheckConstraint("end_reason IS NULL OR end_reason IN ('reflection','stop_for_today','new_experience','logout')",name='experience_end_reason'),
        CheckConstraint('(ended_at IS NULL) = (end_reason IS NULL)',name='experience_end_pair'),
        CheckConstraint('ended_at IS NULL OR ended_at >= created_at',name='experience_end_time'),
        CheckConstraint('requested_duration_min IS NULL OR requested_duration_min IN (5,15,30)',name='experience_requested_duration'),
        CheckConstraint('activity_duration_min IS NULL OR activity_duration_min IN (5,15,30)',name='experience_activity_duration'),
        CheckConstraint("activity_family IS NULL OR activity_family IN ('water_observation','greenery_observation','tree_observation','wide_view_observation','independent_pause','short_low_effort_walk','seated_rest')",name='experience_activity_family'),
    )


class Feedback(Base):
    __tablename__ = 'feedback'
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda:str(uuid.uuid4()))
    experience_id: Mapped[str] = mapped_column(ForeignKey('experience_sessions.id',ondelete='CASCADE'),unique=True)
    created_at: Mapped[datetime] = mapped_column(UTC,default=now)
    questionnaire_version: Mapped[str] = mapped_column(String(40))
    recommendation_suitability: Mapped[int | None] = mapped_column(Integer)
    environment_match: Mapped[int | None] = mapped_column(Integer)
    journey_burden_perception: Mapped[int | None] = mapped_column(Integer)
    activity_usefulness: Mapped[int | None] = mapped_column(Integer)
    overall_satisfaction: Mapped[int | None] = mapped_column(Integer)
    choose_similar_again: Mapped[bool | None] = mapped_column(Boolean(create_constraint=True,name='feedback_boolean'))
    __table_args__ = tuple(CheckConstraint(f'{key} IS NULL OR ({key} BETWEEN 1 AND 5 AND {key} = CAST({key} AS INTEGER))',name='feedback_'+key) for key in ('recommendation_suitability','environment_match','journey_burden_perception','activity_usefulness','overall_satisfaction')) + (CheckConstraint('recommendation_suitability IS NOT NULL OR environment_match IS NOT NULL OR journey_burden_perception IS NOT NULL OR activity_usefulness IS NOT NULL OR overall_satisfaction IS NOT NULL OR choose_similar_again IS NOT NULL',name='feedback_nonempty'),)


class PersonalizationState(Base):
    __tablename__ = 'personalization_state'
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id',ondelete='CASCADE'),primary_key=True)
    green_sum_units: Mapped[int] = mapped_column(Integer,default=0)
    water_sum_units: Mapped[int] = mapped_column(Integer,default=0)
    open_sum_units: Mapped[int] = mapped_column(Integer,default=0)
    green_count: Mapped[int] = mapped_column(Integer,default=0)
    water_count: Mapped[int] = mapped_column(Integer,default=0)
    open_count: Mapped[int] = mapped_column(Integer,default=0)
    evidence_count: Mapped[int] = mapped_column(Integer,default=0)
    revision: Mapped[int] = mapped_column(Integer,default=1)
    rule_version: Mapped[str] = mapped_column(String(40),default='environment-feedback-aggregate-v1')
    enabled: Mapped[bool] = mapped_column(Boolean(create_constraint=True,name='personalization_enabled'),default=False)
    green_epoch: Mapped[int] = mapped_column(Integer,default=1)
    water_epoch: Mapped[int] = mapped_column(Integer,default=1)
    open_epoch: Mapped[int] = mapped_column(Integer,default=1)
    updated_at: Mapped[datetime] = mapped_column(UTC,default=now)
    __table_args__ = (
        CheckConstraint('revision >= 1 AND evidence_count >= 0',name='personalization_revision_count'),
        CheckConstraint('revision = CAST(revision AS INTEGER) AND evidence_count = CAST(evidence_count AS INTEGER)',name='personalization_integers'),
        CheckConstraint('enabled = 1 OR (green_count = 0 AND water_count = 0 AND open_count = 0)',name='personalization_disabled_zero'),
        CheckConstraint("rule_version = 'environment-feedback-aggregate-v1'",name='personalization_rule'),
    ) + tuple(CheckConstraint(f'{d}_count >= 0 AND abs({d}_sum_units) <= 8 * {d}_count AND {d}_epoch >= 1 AND {d}_epoch <= revision AND {d}_count <= evidence_count AND {d}_count = CAST({d}_count AS INTEGER) AND {d}_sum_units = CAST({d}_sum_units AS INTEGER) AND {d}_epoch = CAST({d}_epoch AS INTEGER)',name='personalization_'+d) for d in ('green','water','open'))


class PersonalizationUpdate(Base):
    __tablename__ = 'personalization_updates'
    id: Mapped[str] = mapped_column(String(36),primary_key=True,default=lambda:str(uuid.uuid4()))
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id',ondelete='CASCADE'))
    source_feedback_id: Mapped[str | None] = mapped_column(ForeignKey('feedback.id',ondelete='CASCADE'))
    rule_version: Mapped[str] = mapped_column(String(40))
    event_kind: Mapped[str] = mapped_column(String(24))
    before_revision: Mapped[int] = mapped_column(Integer)
    after_revision: Mapped[int] = mapped_column(Integer)
    before_snapshot: Mapped[dict] = mapped_column(JSON)
    after_snapshot: Mapped[dict] = mapped_column(JSON)
    decision_context: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(UTC,default=now)
    __table_args__ = (
        UniqueConstraint('source_feedback_id','rule_version',name='personalization_feedback_once'),
        UniqueConstraint('user_id','after_revision',name='personalization_revision_once'),
        CheckConstraint('before_revision >= 1 AND after_revision = before_revision + 1',name='personalization_update_revision'),
        CheckConstraint("rule_version = 'environment-feedback-aggregate-v1'",name='personalization_update_rule'),
        CheckConstraint("event_kind IN ('FEEDBACK','MANUAL_PROFILE_EDIT','USER_ENABLE','USER_DISABLE','USER_RESET')",name='personalization_event'),
        CheckConstraint("(event_kind = 'FEEDBACK' AND source_feedback_id IS NOT NULL) OR (event_kind != 'FEEDBACK' AND source_feedback_id IS NULL)",name='personalization_source'),
    )


class EngagementState(Base):
    __tablename__ = 'engagement_state'
    user_id: Mapped[str] = mapped_column(ForeignKey('users.id',ondelete='CASCADE'),primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean(create_constraint=True,name='engagement_enabled'),default=False)
    stage: Mapped[str] = mapped_column(String(16),default='discover')
    revision: Mapped[int] = mapped_column(Integer,default=1)
    policy_version: Mapped[str] = mapped_column(String(40),default='user-directed-engagement-v1')
    decided_at: Mapped[datetime | None] = mapped_column(UTC)
    __table_args__ = (
        CheckConstraint("stage IN ('discover','explore','expand')",name='engagement_stage'),
        CheckConstraint('revision >= 1 AND revision = CAST(revision AS INTEGER)',name='engagement_revision'),
        CheckConstraint("policy_version = 'user-directed-engagement-v1'",name='engagement_policy'),
        CheckConstraint("enabled = 1 OR stage = 'discover'",name='engagement_disabled_baseline'),
        CheckConstraint('enabled = 0 OR decided_at IS NOT NULL',name='engagement_enabled_decision'),
    )
