"""Why an Amazon order's items couldn't be read (retail_orders.read_note), and another go at the recent ones without any.

The column takes a short note each time an order's page can't be read (retail.amazon_order): a reason, and names and
counts that say what the page was like, never its text. It's NULL for every order already there.

An order whose page couldn't be read three times is never asked for again (attempts). Amazon's without items that were
placed in the last 60 days (or, with no placed date, first charged then: an Amazon order only has one once its page is
read) start over at 0, so the next imports read them again and leave a note where they still can't. Older orders, and
Target's and Costco's, stay as they are.

Going back down drops the column; the attempts stay at 0.

Revision ID: 0060
Revises: 0059
"""
from datetime import date, timedelta

import sqlalchemy as sa
from alembic import op

revision = '0060'
down_revision = '0059'
branch_labels = None
depends_on = None

DAYS = 60


def upgrade() -> None:
    if 'read_note' not in {c['name'] for c in sa.inspect(op.get_bind()).get_columns('retail_orders')}:
        op.add_column('retail_orders', sa.Column('read_note', sa.Text()))
    op.get_bind().execute(
        sa.text("UPDATE retail_orders SET attempts = 0 WHERE retailer = 'amazon' AND COALESCE(details, 0) = 0 AND "
                "COALESCE(placed, (SELECT MIN(c.date) FROM retail_charges c WHERE c.order_id = retail_orders.id)) >= :since"),
        {'since': (date.today() - timedelta(days=DAYS)).isoformat()})


def downgrade() -> None:
    # Not in batch mode, which on SQLite makes the table again: dropping the old copy would take its items and charges along
    # wherever foreign keys are on (ON DELETE CASCADE).
    op.drop_column('retail_orders', 'read_note')
