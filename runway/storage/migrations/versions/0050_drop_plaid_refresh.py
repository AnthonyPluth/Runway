"""Runway no longer asks Plaid to refresh a connection's transactions before the daily sync (Plaid's paid Transactions
Refresh add-on, /transactions/refresh): what 0047 added for it goes, plaid_items.refresh, refresh_failures,
refresh_paused and refresh_paused_at, and so does the setting that said when it last asked (last_plaid_refresh). The
daily sync itself is unchanged.

Going back down adds the columns again and sets each connection's switch the way 0047 did, from the accounts stored for
it; the last refresh's time doesn't come back (the next one is then due at once, as on a new install).

Revision ID: 0050
Revises: 0049
"""
import sqlalchemy as sa
from alembic import op

revision = '0050'
down_revision = '0049'
branch_labels = None
depends_on = None

COLUMNS = ('refresh', 'refresh_failures', 'refresh_paused', 'refresh_paused_at')


def upgrade() -> None:
    there = {c['name'] for c in sa.inspect(op.get_bind()).get_columns('plaid_items')}
    if gone := [c for c in reversed(COLUMNS) if c in there]:
        with op.batch_alter_table('plaid_items') as batch:
            for name in gone:
                batch.drop_column(name)
    op.execute("DELETE FROM settings WHERE key = 'last_plaid_refresh'")


def downgrade() -> None:
    op.add_column('plaid_items', sa.Column('refresh', sa.Integer()))
    op.add_column('plaid_items', sa.Column('refresh_failures', sa.Integer(), server_default=sa.text('0')))
    op.add_column('plaid_items', sa.Column('refresh_paused', sa.Text()))
    op.add_column('plaid_items', sa.Column('refresh_paused_at', sa.Text()))
    op.execute("UPDATE plaid_items SET refresh = CASE WHEN EXISTS (SELECT 1 FROM plaid_accounts a "
               "WHERE a.item_id = plaid_items.item_id AND COALESCE(a.type, '') <> 'credit') THEN 1 ELSE 0 END "
               "WHERE EXISTS (SELECT 1 FROM plaid_accounts a WHERE a.item_id = plaid_items.item_id)")
