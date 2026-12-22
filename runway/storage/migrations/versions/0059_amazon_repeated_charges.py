"""One Amazon card charge saved as many goes back to one row. Two things made the copies, and Runway now does neither
(retail.amazon_transactions):

- Amazon answered an import's request for the next page with the charges it had already given and a new paging state.
  Runway took that for a new page and saved each charge again under the next number, up to 60 times in one import. (0049
  removed the copies from the pages that came back exactly the same, only where there were 60 or more.)
- Amazon lists a charge under one date and a few days later under another (the day it completed). The date is in the
  charge's id, so it was saved a second time: the first is paired with its bank transaction and the second never can be.

Among an Amazon order's charges of the same amount, each dated within 7 days of another, every one that has a transaction
(tx_id), gave it a split or category (applied) or was told which one it isn't (a not_tx that isn't empty) stays as it is.
If there's one of those, the rest go; if there's none, the latest-dated one stays (then the lowest id) and the rest go.
Charges further apart, of other amounts or of other orders aren't copies of each other, and Target's, Costco's and
emailed receipts' charges aren't touched. An order can really have been charged the same amount twice within days (two
shipments, say) with neither paired yet: a charge that goes here and that Amazon still lists comes back with the next
import that reads as far back as its date.

Going back down changes nothing: what was removed can't be told from what was never there.

Revision ID: 0059
Revises: 0058
"""
from datetime import date

import sqlalchemy as sa
from alembic import op

revision = '0059'
down_revision = '0058'
branch_labels = None
depends_on = None

DAYS = 7


def _used(charge) -> bool:
    return charge.tx_id is not None or charge.applied is not None or charge.not_tx not in (None, '', '[]')


def _copies(charges: list) -> list[list]:
    """An order's charges of one amount, in groups in which each is dated within DAYS of another."""
    groups: list[list] = []
    for c in sorted(charges, key=lambda c: (c.date, c.id)):
        if groups and (date.fromisoformat(c.date) - date.fromisoformat(groups[-1][-1].date)).days <= DAYS:
            groups[-1].append(c)
        else:
            groups.append([c])
    return groups


def upgrade() -> None:
    bind = op.get_bind()
    charges: dict[tuple[str, int], list] = {}
    for c in bind.execute(sa.text("SELECT c.id, c.order_id, c.date, c.amount, c.tx_id, c.applied, c.not_tx "
                                  "FROM retail_charges c JOIN retail_orders o ON o.id = c.order_id "
                                  "WHERE o.retailer = 'amazon'")):
        charges.setdefault((c.order_id, round(c.amount * 100)), []).append(c)
    gone: list[str] = []
    for same in charges.values():
        for group in _copies(same):
            unused = [c for c in group if not _used(c)]
            if len(unused) == len(group):   # none to keep for what it holds: the latest-dated stays
                unused.remove(min((c for c in group if c.date == group[-1].date), key=lambda c: c.id))
            gone += [c.id for c in unused]
    for i in range(0, len(gone), 500):
        bind.execute(sa.text("DELETE FROM retail_charges WHERE id IN :ids AND tx_id IS NULL AND applied IS NULL")
                     .bindparams(sa.bindparam('ids', expanding=True)), {'ids': gone[i:i + 500]})


def downgrade() -> None:
    pass
