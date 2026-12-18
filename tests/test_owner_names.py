"""The people an owner picker offers: the account Owner menus (api.state.owner_choices) and the churning owner columns
(churning.known_owners) give the same names in the same order, the churning one adding its own columns' owners."""
from sqlalchemy import insert

from runway.domain import churning
from runway.server.api import state
from runway.storage.models import Account, ChurnBankBonus, ChurnCard, ChurnScore, ChurnWish, User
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
        self.assertEqual(state.owner_choices(self.c), ["Adam", "Zoe", "Lee", "Pat"])
        self.assertEqual(churning.known_owners(self.c), ["Adam", "Zoe", "Lee", "Pat"])

    def test_churning_adds_its_columns_in_order(self):
        self.seed()
        churning.save_card(self.c, {"owner": "Robin", "issuer": "chase", "product": "Freedom", "opened_on": "2026-01-01"})
        churning.save_card(self.c, {"owner": "Casey", "issuer": "chase", "product": "Sapphire", "opened_on": "2026-01-01"})
        self.c.execute(insert(ChurnBankBonus).values(owner="Quinn", bank="x", opened_on="2026-01-01", bonus=100))
        self.c.execute(insert(ChurnWish).values(owner="Blake"))
        self.c.execute(insert(ChurnScore).values(owner="Avery", as_of="2026-01-01", score=700))
        self.assertEqual(state.owner_choices(self.c), ["Adam", "Zoe", "Lee", "Pat"])
        self.assertEqual(churning.known_owners(self.c),
                         ["Adam", "Zoe", "Lee", "Pat", "Casey", "Robin", "Quinn", "Blake", "Avery"])
