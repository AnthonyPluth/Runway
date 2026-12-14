"""Gmail, read-only, for finding the receipt for an online purchase (Settings → Accounts → Email receipts):
mailboxes, one row per connected address (each address once) with Google's refresh token, encrypted, and who
connected it (so it ends when they can no longer sign in); and
mailbox_pending, the connections in progress at Google (single use, for 10 minutes, bound to whoever started one).
Nothing else changes.

Going back down drops both, and with them every connection: Google still holds the grants, which are removed at
myaccount.google.com/permissions.

Revision ID: 0055
Revises: 0054
"""
import sqlalchemy as sa
from alembic import op

revision = '0055'
down_revision = '0054'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('mailboxes',
                    sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
                    sa.Column('address', sa.Text(), nullable=False),
                    sa.Column('token', sa.Text(), nullable=False),
                    sa.Column('status', sa.Text(), nullable=False),
                    sa.Column('last_error', sa.Text(), nullable=True),
                    sa.Column('created', sa.Float(), nullable=True),
                    sa.Column('owner_sub', sa.Text(), nullable=True),
                    sa.Column('owner_email', sa.Text(), nullable=True),
                    sa.PrimaryKeyConstraint('id'))
    op.create_index('mailboxes_address', 'mailboxes', ['address'], unique=True)
    op.create_table('mailbox_pending',
                    sa.Column('state', sa.Text(), nullable=False),
                    sa.Column('started_by', sa.Text(), nullable=False),
                    sa.Column('verifier', sa.Text(), nullable=False),
                    sa.Column('created', sa.Float(), nullable=False),
                    sa.Column('redirect_uri', sa.Text(), nullable=False),
                    sa.PrimaryKeyConstraint('state'))


def downgrade() -> None:
    op.drop_table('mailbox_pending')
    op.drop_index('mailboxes_address', table_name='mailboxes')
    op.drop_table('mailboxes')
