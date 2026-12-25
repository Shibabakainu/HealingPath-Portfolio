"""Four table auth foundation"""
from alembic import op
import sqlalchemy as sa
revision = '3f9bb9e825e0'
down_revision = None
branch_labels = None
depends_on = None
def upgrade():
    op.create_table('users',
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('participant_username', sa.String(length=32), nullable=False),
    sa.Column('password_hash', sa.Text(), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('consent_version', sa.String(length=40), nullable=False),
    sa.Column('consented_at', sa.DateTime(), nullable=False),
    sa.CheckConstraint('participant_username = lower(participant_username)', name='username_lower'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('participant_username')
    )
    op.create_table('auth_sessions',
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('user_id', sa.String(length=36), nullable=True),
    sa.Column('token_digest', sa.LargeBinary(length=32), nullable=False),
    sa.Column('csrf_secret', sa.LargeBinary(length=32), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('last_seen_at', sa.DateTime(), nullable=False),
    sa.Column('expires_at', sa.DateTime(), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('token_digest')
    )
    with op.batch_alter_table('auth_sessions', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_auth_sessions_expires_at'), ['expires_at'], unique=False)
        batch_op.create_index(batch_op.f('ix_auth_sessions_user_id'), ['user_id'], unique=False)

    op.create_table('profiles',
    sa.Column('user_id', sa.String(length=36), nullable=False),
    sa.Column('green_pref', sa.Float(), nullable=False),
    sa.Column('water_pref', sa.Float(), nullable=False),
    sa.Column('open_pref', sa.Float(), nullable=False),
    sa.Column('max_accept_min', sa.Float(), nullable=False),
    sa.Column('transport_mode', sa.String(length=20), nullable=False),
    sa.Column('revision', sa.Integer(), nullable=False),
    sa.Column('updated_at', sa.DateTime(), nullable=False),
    sa.CheckConstraint("transport_mode IN ('walk','bicycle','public_transport','car')", name='transport_mode'),
    sa.CheckConstraint('green_pref >= 0 AND green_pref <= 1', name='green_pref_range'),
    sa.CheckConstraint('max_accept_min > 0 AND max_accept_min <= 1.7976931348623157e308', name='travel_range'),
    sa.CheckConstraint('open_pref >= 0 AND open_pref <= 1', name='open_pref_range'),
    sa.CheckConstraint('revision >= 1', name='profile_revision'),
    sa.CheckConstraint('water_pref >= 0 AND water_pref <= 1', name='water_pref_range'),
    sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('user_id')
    )
    op.create_table('registration_invites',
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('token_digest', sa.LargeBinary(length=32), nullable=False),
    sa.Column('created_at', sa.DateTime(), nullable=False),
    sa.Column('expires_at', sa.DateTime(), nullable=False),
    sa.Column('redeemed_at', sa.DateTime(), nullable=True),
    sa.Column('redeemed_user_id', sa.String(length=36), nullable=True),
    sa.CheckConstraint('(redeemed_at IS NULL AND redeemed_user_id IS NULL) OR (redeemed_at IS NOT NULL AND redeemed_user_id IS NOT NULL)', name='invite_consistency'),
    sa.CheckConstraint('expires_at > created_at', name='invite_expiry'),
    sa.ForeignKeyConstraint(['redeemed_user_id'], ['users.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('redeemed_user_id'),
    sa.UniqueConstraint('token_digest')
    )
    with op.batch_alter_table('registration_invites', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_registration_invites_expires_at'), ['expires_at'], unique=False)

def downgrade():
    with op.batch_alter_table('registration_invites', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_registration_invites_expires_at'))

    op.drop_table('registration_invites')
    op.drop_table('profiles')
    with op.batch_alter_table('auth_sessions', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_auth_sessions_user_id'))
        batch_op.drop_index(batch_op.f('ix_auth_sessions_expires_at'))

    op.drop_table('auth_sessions')
    op.drop_table('users')
