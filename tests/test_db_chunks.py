import unittest
from unittest import mock

from runway.storage import db


class ChunksTest(unittest.TestCase):
    def test_empty_gives_no_chunks(self):
        self.assertEqual(list(db.chunks([])), [])

    def test_exact_multiple(self):
        self.assertEqual([len(c) for c in db.chunks(list(range(1000)))], [500, 500])

    def test_remainder_is_the_last_chunk(self):
        parts = list(db.chunks(list(range(1203))))
        self.assertEqual([len(c) for c in parts], [500, 500, 203])
        self.assertEqual([x for c in parts for x in c], list(range(1203)))

    def test_smaller_than_one_chunk(self):
        self.assertEqual(list(db.chunks(["a", "b"])), [["a", "b"]])

    def test_size_is_a_parameter(self):
        self.assertEqual(list(db.chunks([1, 2, 3, 4, 5], 2)), [[1, 2], [3, 4], [5]])

    def test_default_size_is_read_at_call_time(self):
        with mock.patch.object(db, "CHUNK", 2):
            self.assertEqual(list(db.chunks([1, 2, 3, 4, 5])), [[1, 2], [3, 4], [5]])
