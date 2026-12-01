import unittest

from poker_ai.engine import Action
from poker_ai.memory import connect


class MemoryTest(unittest.TestCase):
    def test_schema_and_cascade(self):
        db = connect(":memory:")
        hand = db.execute("INSERT INTO hands (mode, hole_cards) VALUES ('trainer', 'AsAh')").lastrowid
        db.execute("INSERT INTO decisions (hand_id, street, action) VALUES (?, 'preflop', ?)", (hand, Action.RAISE.value))
        db.execute("DELETE FROM hands WHERE id = ?", (hand,))
        self.assertEqual(db.execute("SELECT COUNT(*) FROM decisions").fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
