import os
import unittest

from sqlalchemy import func, insert, select

from runway.storage import db
from runway.storage.models import Account, Category
from tests.shared import add_database, database_path, scratch_dir


class TemplateDatabaseTests(unittest.TestCase):
    def test_a_copy_is_a_migrated_seeded_database_of_its_own(self):
        a = add_database(self, os.path.join(scratch_dir(self), "a.db"))
        b = add_database(self, os.path.join(scratch_dir(self), "b.db"))
        with db.session(a) as conn:
            conn.execute(insert(Account).values(id="x", name="Only in a", kind="checking"))
        with db.session(b) as conn:
            self.assertEqual(conn.execute(select(func.count()).select_from(Account)).scalar(), 0)
            self.assertGreater(conn.execute(select(func.count()).select_from(Category)).scalar(), 0)

    def test_init_on_a_copy_changes_nothing(self):
        path = add_database(self, database_path(self))
        with db.session(path) as conn:
            before = conn.execute(select(func.count()).select_from(Category)).scalar()
        db.init(path)
        with db.session(path) as conn:
            self.assertEqual(conn.execute(select(func.count()).select_from(Category)).scalar(), before)
