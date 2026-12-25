"""deterministic_personalization"""
from alembic import op
import sqlalchemy as sa
revision = '9d74c2e61a05'
down_revision = '8b62f0a41d93'
branch_labels = None
depends_on = None
def upgrade():
    op.create_table('personalization_state',
    sa.Column('user_id', sa.String(length=36), nullable=False),
    sa.Column('green_sum_units', sa.Integer(), nullable=False),
    sa.Column('water_sum_units', sa.Integer(), nullable=False),
    sa.Column('open_sum_units', sa.Integer(), nullable=False),
    sa.Column('green_count', sa.Integer(), nullable=False),
    sa.Column('water_count', sa.Integer(), nullable=False),
    sa.Column('open_count', sa.Integer(), nullable=False),
    sa.Column('evidence_count', sa.Integer(), nullable=False),
    sa.Column('revision', sa.Integer(), nullable=False),
    sa.Column('rule_version', sa.String(length=40), nullable=False),
    sa.Column('enabled', sa.Boolean(create_constraint=True, name='personalization_enabled'), nullable=False),
    sa.Column('green_epoch', sa.Integer(), nullable=False),
    sa.Column('water_epoch', sa.Integer(), nullable=False),
    sa.Column('open_epoch', sa.Integer(), nullable=False),
    sa.Column('updated_at', sa.DateTime(), nullable=False),
    sa.CheckConstraint("rule_version = 'environment-feedback-aggregate-v1'", name='personalization_rule'),
    sa.CheckConstraint('green_count >= 0 AND abs(green_sum_units) <= 8 * green_count AND green_epoch >= 1 AND green_epoch <= revision AND green_count <= evidence_count AND green_count = CAST(green_count AS INTEGER) AND green_sum_units = CAST(green_sum_units AS INTEGER) AND green_epoch = CAST(green_epoch AS INTEGER)', name='personalization_green'),
    sa.CheckConstraint('open_count >= 0 AND abs(open_sum_units) <= 8 * open_count AND open_epoch >= 1 AND open_epoch <= revision AND open_count <= evidence_count AND open_count = CAST(open_count AS INTEGER) AND open_sum_units = CAST(open_sum_units AS INTEGER) AND open_epoch = CAST(open_epoch AS INTEGER)', name='personalization_open'),
    sa.CheckConstraint('revision = CAST(revision AS INTEGER) AND evidence_count = CAST(evidence_count AS INTEGER)', name='personalization_integers'),
    sa.CheckConstraint('enabled = 1 OR (green_count = 0 AND water_count = 0 AND open_count = 0)', name='personalization_disabled_zero'),
    sa.CheckConstraint('revision >= 1 AND evidence_count >= 0', name='personalization_revision_count'),
    sa.CheckConstraint('water_count >= 0 AND abs(water_sum_units) <= 8 * water_count AND water_epoch >= 1 AND water_epoch <= revision AND water_count <= evidence_count AND water_count = CAST(water_count AS INTEGER) AND water_sum_units = CAST(water_sum_units AS INTEGER) AND water_epoch = CAST(water_epoch AS INTEGER)', name='personalization_water'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('user_id')
    )
    op.create_table('personalization_updates',
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('user_id', sa.String(length=36), nullable=False),
    sa.Column('source_feedback_id', sa.String(length=36), nullable=True),
    sa.Column('rule_version', sa.String(length=40), nullable=False),
    sa.Column('event_kind', sa.String(length=24), nullable=False),
    sa.Column('before_revision', sa.Integer(), nullable=False),
    sa.Column('after_revision', sa.Integer(), nullable=False),
    sa.Column('before_snapshot', sa.JSON(), nullable=False),
    sa.Column('after_snapshot', sa.JSON(), nullable=False),
    sa.Column('decision_context', sa.JSON(), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.CheckConstraint("(event_kind = 'FEEDBACK' AND source_feedback_id IS NOT NULL) OR (event_kind != 'FEEDBACK' AND source_feedback_id IS NULL)", name='personalization_source'),
    sa.CheckConstraint("event_kind IN ('FEEDBACK','MANUAL_PROFILE_EDIT','USER_ENABLE','USER_DISABLE','USER_RESET')", name='personalization_event'),
    sa.CheckConstraint("rule_version = 'environment-feedback-aggregate-v1'", name='personalization_update_rule'),
    sa.CheckConstraint('before_revision >= 1 AND after_revision = before_revision + 1', name='personalization_update_revision'),
    sa.ForeignKeyConstraint(['source_feedback_id'], ['feedback.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('source_feedback_id', 'rule_version', name='personalization_feedback_once'),
    sa.UniqueConstraint('user_id', 'after_revision', name='personalization_revision_once')
    )
def downgrade():
    op.drop_table('personalization_updates')
    op.drop_table('personalization_state')
