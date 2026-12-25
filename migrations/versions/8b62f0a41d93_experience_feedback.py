"""experience_feedback"""
from alembic import op
import sqlalchemy as sa
revision = '8b62f0a41d93'
down_revision = '7c31e5a90b42'
branch_labels = None
depends_on = None
def upgrade():
    op.create_table('feedback',
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('experience_id', sa.String(length=36), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('questionnaire_version', sa.String(length=40), nullable=False),
    sa.Column('recommendation_suitability', sa.Integer(), nullable=True),
    sa.Column('environment_match', sa.Integer(), nullable=True),
    sa.Column('journey_burden_perception', sa.Integer(), nullable=True),
    sa.Column('activity_usefulness', sa.Integer(), nullable=True),
    sa.Column('overall_satisfaction', sa.Integer(), nullable=True),
    sa.Column('choose_similar_again', sa.Boolean(create_constraint=True, name='feedback_boolean'), nullable=True),
    sa.CheckConstraint('activity_usefulness IS NULL OR (activity_usefulness BETWEEN 1 AND 5 AND activity_usefulness = CAST(activity_usefulness AS INTEGER))', name='feedback_activity_usefulness'),
    sa.CheckConstraint('environment_match IS NULL OR (environment_match BETWEEN 1 AND 5 AND environment_match = CAST(environment_match AS INTEGER))', name='feedback_environment_match'),
    sa.CheckConstraint('journey_burden_perception IS NULL OR (journey_burden_perception BETWEEN 1 AND 5 AND journey_burden_perception = CAST(journey_burden_perception AS INTEGER))', name='feedback_journey_burden_perception'),
    sa.CheckConstraint('overall_satisfaction IS NULL OR (overall_satisfaction BETWEEN 1 AND 5 AND overall_satisfaction = CAST(overall_satisfaction AS INTEGER))', name='feedback_overall_satisfaction'),
    sa.CheckConstraint('recommendation_suitability IS NOT NULL OR environment_match IS NOT NULL OR journey_burden_perception IS NOT NULL OR activity_usefulness IS NOT NULL OR overall_satisfaction IS NOT NULL OR choose_similar_again IS NOT NULL', name='feedback_nonempty'),
    sa.CheckConstraint('recommendation_suitability IS NULL OR (recommendation_suitability BETWEEN 1 AND 5 AND recommendation_suitability = CAST(recommendation_suitability AS INTEGER))', name='feedback_recommendation_suitability'),
    sa.ForeignKeyConstraint(['experience_id'], ['experience_sessions.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('experience_id')
    )
def downgrade():
    op.drop_table('feedback')
