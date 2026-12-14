"""Emailed receipts: receipt_lookups, one row per transaction Runway has looked for the receipt of in a connected Gmail
mailbox: how many times (tries, at most one a day and three in all), when last (last_try), and how it finished (outcome:
found, missed after the third try, or not_this when you said the receipt wasn't this transaction; null while it may be
tried again), with the mailbox and the Gmail message id of a receipt found. No email text, subject or sender is kept.
Nothing else changes.

Going back down drops it: the receipts found stay as orders, and the lookups start over.

Revision ID: 0057
Revises: 0056
"""
import sqlalchemy as sa
from alembic import op

revision = '0057'
down_revision = '0056'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('receipt_lookups',
                    sa.Column('tx_id', sa.Text(), nullable=False),
                    sa.Column('tries', sa.Integer(), server_default=sa.text('0'), nullable=False),
                    sa.Column('last_try', sa.Text(), nullable=True),
                    sa.Column('outcome', sa.Text(), nullable=True),
                    sa.Column('mailbox_id', sa.Integer(), nullable=True),
                    sa.Column('message_id', sa.Text(), nullable=True),
                    sa.PrimaryKeyConstraint('tx_id'))


def downgrade() -> None:
    op.drop_table('receipt_lookups')
