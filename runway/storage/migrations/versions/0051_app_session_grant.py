"""Sign-in sessions can belong to the iPhone app's grant: auth_sessions.grant_id refers to the OAuth grant (oauth_grants)
whose access token asked for the session (POST /auth/app-session), and the session goes with the grant (ON DELETE
CASCADE). A browser's own sign-in leaves it NULL, as every session already there does.

On SQLite the table is made again with its key (batch mode), with foreign keys off while migrating (db.migrate), so the
app locks that refer to a session (app_locks.session) keep theirs.

Revision ID: 0051
Revises: 0050
"""
import sqlalchemy as sa
from alembic import op

revision = '0051'
down_revision = '0050'
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table('auth_sessions') as batch:
        batch.add_column(sa.Column('grant_id', sa.Integer(), nullable=True))
        batch.create_foreign_key('fk_auth_sessions_grant_id', 'oauth_grants', ['grant_id'], ['id'], ondelete='CASCADE',
                                 deferrable=True, initially='IMMEDIATE')


def downgrade() -> None:
    # The iPhone app's sessions would outlive their grant without the column: they end (the app makes a new one), with
    # their app locks (by hand: foreign keys are off while migrating on SQLite).
    op.execute("DELETE FROM app_locks WHERE session IN (SELECT token_hash FROM auth_sessions WHERE grant_id IS NOT NULL)")
    op.execute("DELETE FROM auth_sessions WHERE grant_id IS NOT NULL")
    with op.batch_alter_table('auth_sessions') as batch:
        batch.drop_constraint('fk_auth_sessions_grant_id', type_='foreignkey')
        batch.drop_column('grant_id')
