"""Transactions: where a purchase was made (transactions.channel: 'in_store', 'online', or NULL when the bank didn't say),
as Plaid's sync reads it from each transaction it brings in or updates. SimpleFIN's transactions and the ones you add stay
NULL, and so does every transaction already there.

Going back down drops it.

Revision ID: 0054
Revises: 0053
"""
import sqlalchemy as sa
from alembic import op

revision = '0054'
down_revision = '0053'
branch_labels = None
depends_on = None


def upgrade() -> None:
    if 'channel' not in {c['name'] for c in sa.inspect(op.get_bind()).get_columns('transactions')}:
        op.add_column('transactions', sa.Column('channel', sa.Text()))


def downgrade() -> None:
    with op.batch_alter_table('transactions') as batch:
        batch.drop_column('channel')
