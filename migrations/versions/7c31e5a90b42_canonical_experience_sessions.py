"""canonical_experience_sessions"""
from alembic import op
import sqlalchemy as sa
revision = '7c31e5a90b42'
down_revision = '3f9bb9e825e0'
branch_labels = None
depends_on = None
def upgrade():
    op.create_table('experience_sessions',
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('user_id', sa.String(length=36), nullable=False),
    sa.Column('client_request_id', sa.String(length=36), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('ended_at', sa.DateTime(), nullable=True),
    sa.Column('end_reason', sa.String(length=24), nullable=True),
    sa.Column('state_snapshot', sa.JSON(), nullable=False),
    sa.Column('profile_snapshot', sa.JSON(), nullable=False),
    sa.Column('analysis_snapshot', sa.JSON(), nullable=False),
    sa.Column('versions', sa.JSON(), nullable=False),
    sa.Column('top6_snapshot', sa.JSON(), nullable=False),
    sa.Column('selected_spot_id', sa.String(length=80), nullable=True),
    sa.Column('selected_result', sa.JSON(none_as_null=True), nullable=True),
    sa.Column('journey_practicality', sa.String(length=24), nullable=False),
    sa.Column('arrival_confirmed', sa.Boolean(create_constraint=True, name='arrival_boolean'), nullable=True),
    sa.Column('readiness_mode', sa.String(length=12), nullable=True),
    sa.Column('requested_duration_min', sa.Integer(), nullable=True),
    sa.Column('activity_duration_min', sa.Integer(), nullable=True),
    sa.Column('activity_family', sa.String(length=32), nullable=True),
    sa.CheckConstraint("activity_family IS NULL OR activity_family IN ('water_observation','greenery_observation','tree_observation','wide_view_observation','independent_pause','short_low_effort_walk','seated_rest')", name='experience_activity_family'),
    sa.CheckConstraint("end_reason IS NULL OR end_reason IN ('reflection','stop_for_today','new_experience','logout')", name='experience_end_reason'),
    sa.CheckConstraint("journey_practicality IN ('within_tolerance','exceeds_tolerance','unknown')", name='experience_practicality'),
    sa.CheckConstraint("readiness_mode IS NULL OR readiness_mode IN ('rest','short','continue','stop')", name='experience_readiness'),
    sa.CheckConstraint('(ended_at IS NULL) = (end_reason IS NULL)', name='experience_end_pair'),
    sa.CheckConstraint('activity_duration_min IS NULL OR activity_duration_min IN (5,15,30)', name='experience_activity_duration'),
    sa.CheckConstraint('ended_at IS NULL OR ended_at >= created_at', name='experience_end_time'),
    sa.CheckConstraint('requested_duration_min IS NULL OR requested_duration_min IN (5,15,30)', name='experience_requested_duration'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('user_id', 'client_request_id', name='experience_request_unique')
    )
    with op.batch_alter_table('experience_sessions', schema=None) as batch_op:
        batch_op.create_index('ix_experience_owner_created', ['user_id', 'created_at', 'id'], unique=False)

def downgrade():
    with op.batch_alter_table('experience_sessions', schema=None) as batch_op:
        batch_op.drop_index('ix_experience_owner_created')

    op.drop_table('experience_sessions')
