"""Runway no longer has an app lock (Face ID, Touch ID or a passkey before the web app opened on a device): app_locks,
which 0043 added and 0044 gave each device's cache key share, goes, with every row in it. Each row was one signed-in
browser's lock (its passkey's public key, when it was unlocked until, the encrypted share), so those browsers carry on
signed in, without a lock, as one that never turned it on. Nothing else changes: sign-ins (auth_sessions) stay.

Going back down makes the table again, empty, as 0044 and 0051 left it: no browser has a lock, as after turning it off.

Revision ID: 0052
Revises: 0051
"""
import sqlalchemy as sa
from alembic import op

revision = '0052'
down_revision = '0051'
branch_labels = None
depends_on = None


def upgrade() -> None:
    if 'app_locks' not in set(sa.inspect(op.get_bind()).get_table_names()):
        return
    op.drop_index('app_locks_session', table_name='app_locks')
    op.drop_table('app_locks')


def downgrade() -> None:
    op.create_table('app_locks',
                    sa.Column('id', sa.Text(), nullable=False),
                    sa.Column('session', sa.Text(), nullable=False),
                    sa.Column('credential_id', sa.Text(), nullable=False),
                    sa.Column('public_key', sa.Text(), nullable=False),
                    sa.Column('alg', sa.Integer(), nullable=False),
                    sa.Column('sign_count', sa.Integer(), server_default=sa.text('0'), nullable=False),
                    sa.Column('idle', sa.Integer(), nullable=False),
                    sa.Column('unlocked_at', sa.Float(), nullable=True),
                    sa.Column('unlocked_until', sa.Float(), nullable=True),
                    sa.Column('created', sa.Float(), nullable=False),
                    sa.Column('last_used', sa.Float(), nullable=True),
                    sa.Column('key_share', sa.Text(), nullable=True),
                    sa.ForeignKeyConstraint(['session'], ['auth_sessions.token_hash'], name='fk_app_locks_session',
                                            ondelete='CASCADE', deferrable=True, initially='IMMEDIATE'),
                    sa.PrimaryKeyConstraint('id'))
    op.create_index('app_locks_session', 'app_locks', ['session'], unique=True)
