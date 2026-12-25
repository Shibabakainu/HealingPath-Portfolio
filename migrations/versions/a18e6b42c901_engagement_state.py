"""Add independent user-directed engagement preferences; no snapshot backfill."""
from alembic import op
import sqlalchemy as sa
revision='a18e6b42c901'
down_revision='9d74c2e61a05'
branch_labels=None
depends_on=None

def upgrade():
 op.create_table('engagement_state',
  sa.Column('user_id',sa.String(36),nullable=False),
  sa.Column('enabled',sa.Boolean(create_constraint=True,name='engagement_enabled'),nullable=False),
  sa.Column('stage',sa.String(16),nullable=False),
  sa.Column('revision',sa.Integer(),nullable=False),
  sa.Column('policy_version',sa.String(40),nullable=False),
  sa.Column('decided_at',sa.DateTime(),nullable=True),
  sa.ForeignKeyConstraint(['user_id'],['users.id'],ondelete='CASCADE'),
  sa.PrimaryKeyConstraint('user_id'),
  sa.CheckConstraint("stage IN ('discover','explore','expand')",name='engagement_stage'),
  sa.CheckConstraint('revision >= 1 AND revision = CAST(revision AS INTEGER)',name='engagement_revision'),
  sa.CheckConstraint("policy_version = 'user-directed-engagement-v1'",name='engagement_policy'),
  sa.CheckConstraint("enabled = 1 OR stage = 'discover'",name='engagement_disabled_baseline'),
  sa.CheckConstraint('enabled = 0 OR decided_at IS NOT NULL',name='engagement_enabled_decision'))

def downgrade():op.drop_table('engagement_state')
