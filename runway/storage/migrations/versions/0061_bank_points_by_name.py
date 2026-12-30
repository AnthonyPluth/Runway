"""Bank of America's and Wells Fargo's points have currencies of their own (bofa and wf in churning.CURRENCIES), and the
catch-all they were in, "Other points" (key points), is no longer built in. What used it moves:

- A card (whatever its status) or a planned card goes by its issuer: Bank of America's to bofa, Wells Fargo's to wf.
- A balance goes with its owner's cards, when every one of them on points was Bank of America's, or every one Wells
  Fargo's. Otherwise nothing says whose points it counts, and it stays.
- A value of your own for points is carried to each of the two that something moved to.

If a card, a planned card or a balance still uses points, it's kept as a currency of your own (a churn_currencies row, so
churning.values lists it), at your value or the 1 cent it was, and can be deleted like any other. Otherwise its row goes.

Going back down puts all three back under points: a person's balances in them add up, as of the latest one's day.

Revision ID: 0061
Revises: 0060
"""
import sqlalchemy as sa
from alembic import op

revision = '0061'
down_revision = '0060'
branch_labels = None
depends_on = None

NAME, CENTS = 'Other points', 1.0   # the built-in's own
PROGRAMS = {'bank_of_america': ('bofa', 'Bank of America points'), 'wells_fargo': ('wf', 'Wells Fargo Rewards')}   # by issuer


def _run(sql: str, **values):
    return op.get_bind().execute(sa.text(sql), values)


def upgrade() -> None:
    issuers: dict[str, set[str]] = {}   # of each person's cards on points, before any moves
    for owner, issuer in _run("SELECT DISTINCT owner, issuer FROM churn_cards WHERE currency = 'points'"):
        issuers.setdefault(owner, set()).add(issuer)
    yours = _run("SELECT cents FROM churn_currencies WHERE key = 'points'").scalar()
    for issuer, (key, name) in PROGRAMS.items():
        moved = _run("UPDATE churn_cards SET currency = :key WHERE currency = 'points' AND issuer = :issuer",
                     key=key, issuer=issuer).rowcount
        moved += _run("UPDATE churn_wishlist SET currency = :key WHERE currency = 'points' AND issuer = :issuer",
                      key=key, issuer=issuer).rowcount
        for owner, theirs in issuers.items():
            if theirs == {issuer}:
                _run("UPDATE churn_balances SET currency = :key WHERE currency = 'points' AND owner = :owner", key=key, owner=owner)
        if moved and yours is not None:
            _run("INSERT INTO churn_currencies(key, name, cents) VALUES (:key, :name, :cents)", key=key, name=name, cents=yours)
    left = _run("SELECT currency FROM churn_cards WHERE currency = 'points' "
                "UNION SELECT currency FROM churn_wishlist WHERE currency = 'points' "
                "UNION SELECT currency FROM churn_balances WHERE currency = 'points'").first()
    _run("DELETE FROM churn_currencies WHERE key = 'points'")
    if left:
        _run("INSERT INTO churn_currencies(key, name, cents, kind) VALUES ('points', :name, :cents, 'other')",
             name=NAME, cents=CENTS if yours is None else yours)


def downgrade() -> None:
    _run("UPDATE churn_cards SET currency = 'points' WHERE currency IN ('bofa', 'wf')")
    _run("UPDATE churn_wishlist SET currency = 'points' WHERE currency IN ('bofa', 'wf')")
    totals = _run("SELECT owner, SUM(points) AS points, MAX(as_of) AS as_of FROM churn_balances "
                  "WHERE currency IN ('points', 'bofa', 'wf') GROUP BY owner").fetchall()
    _run("DELETE FROM churn_balances WHERE currency IN ('points', 'bofa', 'wf')")
    for t in totals:
        _run("INSERT INTO churn_balances(owner, currency, points, as_of) VALUES (:owner, 'points', :points, :as_of)", **t._mapping)
    cents = {r.key: r.cents for r in _run("SELECT key, cents FROM churn_currencies WHERE key IN ('points', 'bofa', 'wf')")}
    _run("DELETE FROM churn_currencies WHERE key IN ('points', 'bofa', 'wf')")
    yours = next((cents[k] for k in ('points', 'bofa', 'wf') if k in cents), CENTS)
    if yours != CENTS:   # at the built-in's own value there's nothing of yours to keep
        _run("INSERT INTO churn_currencies(key, name, cents) VALUES ('points', :name, :cents)", name=NAME, cents=yours)
