"""The people an owner picker offers (domain/owners.py): signed-in first names, then the accounts' owners, never "Joint";
with churning, also the owners in the churning tables, in that order."""
from sqlalchemy import insert

from runway.domain import churning, owners
from runway.storage.models import Account, ChurnBankBonus, ChurnScore, ChurnWish, User
from tests.shared import DbCase


class OwnerNamesTests(DbCase):
    def seed(self):
        self.c.execute(insert(User), [{"sub": "a", "first_name": "Zoe", "last_seen": 2},
                                      {"sub": "b", "first_name": "Adam", "last_seen": 1},
                                      {"sub": "c", "first_name": None, "last_seen": 0},
                                      {"sub": "d", "first_name": "Joint", "last_seen": 3}])
        self.c.execute(insert(Account), [{"id": "a1", "name": "A", "kind": "checking", "owner": "Lee"},
                                         {"id": "a2", "name": "B", "kind": "checking", "owner": "Adam"},
                                         {"id": "a3", "name": "C", "kind": "checking", "owner": ""},
                                         {"id": "a4", "name": "D", "kind": "checking", "owner": "Joint"},
                                         {"id": "a5", "name": "E", "kind": "checking", "owner": "Pat"}])

    def test_both_callers_without_churning_owners(self):
        self.seed()
        plain = owners.owner_names(self.c)
        self.assertEqual(plain[:2], ["Adam", "Zoe"])
        self.assertEqual(set(plain[2:]), {"Lee", "Pat"})   # the accounts' owners: no ORDER BY, as on main
        self.assertEqual(len(plain), 4)
        self.assertEqual(owners.owner_names(self.c, churning=True), ["Adam", "Zoe", "Lee", "Pat"])

    def test_churning_adds_its_columns_in_order(self):
        self.seed()
        churning.save_card(self.c, {"owner": "Robin", "issuer": "chase", "product": "Freedom", "opened_on": "2026-01-01"})
        churning.save_card(self.c, {"owner": "Casey", "issuer": "chase", "product": "Sapphire", "opened_on": "2026-01-01"})
        self.c.execute(insert(ChurnBankBonus).values(owner="Quinn", bank="x", opened_on="2026-01-01", bonus=100))
        self.c.execute(insert(ChurnWish).values(owner="Blake"))
        self.c.execute(insert(ChurnScore).values(owner="Avery", as_of="2026-01-01", score=700))
        plain = owners.owner_names(self.c)
        self.assertEqual(plain[:2], ["Adam", "Zoe"])
        self.assertEqual(set(plain[2:]), {"Lee", "Pat"})
        self.assertEqual(len(plain), 4)
        self.assertEqual(owners.owner_names(self.c, churning=True),
                         ["Adam", "Zoe", "Lee", "Pat", "Casey", "Robin", "Quinn", "Blake", "Avery"])

    def test_each_path_keeps_its_old_order_and_joint_handling(self):
        """Expected values are what main's owner_choices and churning.known_owners returned for this same data."""
        self.c.execute(insert(User), [{"sub": "a", "first_name": "Zoe", "last_seen": 2}, {"sub": "b", "first_name": "Adam", "last_seen": 1}])
        self.c.execute(insert(Account), [{"id": f"a{i}", "name": "N", "kind": "checking", "owner": o}
                                         for i, o in enumerate(["Pat", "Lee", "joint", "Joint", ""])])
        plain = owners.owner_names(self.c)   # owner_choices
        self.assertEqual(plain[:2], ["Adam", "Zoe"])
        self.assertEqual(set(plain[2:]), {"Pat", "Lee", "joint"})   # lowercase stays, exact "Joint" dropped
        self.assertEqual(len(plain), 5)
        self.assertEqual(owners.owner_names(self.c, churning=True), ["Adam", "Zoe", "Lee", "Pat"])   # known_owners
