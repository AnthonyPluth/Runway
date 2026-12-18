"""The people an owner picker offers."""
from __future__ import annotations

from sqlalchemy import select

from ..storage.models import Account, ChurnBankBonus, ChurnCard, ChurnScore, ChurnWish, User


def owner_names(conn, *, churning: bool = False) -> list[str]:
    """First names of everyone who has signed in, then the accounts' owners (a partner who never signs in included).
    The plain list is what the account Owner menus always got: owners in the database's order, only the exact "Joint"
    left out. With churning, also whoever already has a card, a bank bonus, a plan or a score, each column sorted,
    and "joint" in any letter case left out."""
    names = [r[0] for r in conn.execute(select(User.first_name).where(User.first_name.is_not(None)).order_by(User.last_seen))]
    if not churning:
        names += [r[0] for r in conn.execute(select(Account.owner).distinct().where(Account.owner.is_not(None), Account.owner != ""))]
        return [n for n in dict.fromkeys(names) if n and n != "Joint"]
    for col in (Account.owner, ChurnCard.owner, ChurnBankBonus.owner, ChurnWish.owner, ChurnScore.owner):
        names += [r[0] for r in conn.execute(select(col).distinct().where(col.is_not(None), col != "").order_by(col))]
    return [n for n in dict.fromkeys(names) if n and n.lower() != "joint"]
