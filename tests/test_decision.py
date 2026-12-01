import random
import unittest

from poker_ai.analysis import parse_cards as C
from poker_ai.decision import Situation, decide, report
from poker_ai.engine import Action


def run(**kw):
    return decide(Situation(**kw), iterations=1500, rng=random.Random(5))


class DecisionTest(unittest.TestCase):
    def test_trash_folds_to_big_shove(self):
        d = run(hole=C("7s 2h"), pot=300, to_call=1000, stack=1000, players=2, position="UTG")
        self.assertEqual(d.best.action, Action.FOLD)

    def test_aces_play_aggressively(self):
        d = run(hole=C("As Ah"), pot=30, to_call=20, stack=1000, players=2, position="BTN")
        self.assertIn(d.best.action, (Action.RAISE, Action.ALL_IN))

    def test_no_overbet_shove_with_deep_stacks(self):
        # quien paga 1000 en un bote de 150 tiene un rango fuerte: AKs no debe ir all-in
        d = run(hole=C("As Ks"), pot=150, to_call=50, stack=1000, players=3, position="CO",
                history=["raise", "call"])
        self.assertNotEqual(d.best.action, Action.ALL_IN)

    def test_free_check_never_folds(self):
        d = run(hole=C("7s 2h"), board=C("Ac Kd Qh"), pot=100, stack=1000, players=3)
        self.assertNotIn(Action.FOLD, [o.action for o in d.options])

    def test_math_consistency(self):
        d = run(hole=C("Ah 9h"), board=C("Kh 5h 2c"), pot=100, to_call=50, stack=1000, players=2)
        self.assertAlmostEqual(d.pot_odds, 50 / 150)
        self.assertEqual(d.outs["flush"], 9)
        call = next(o for o in d.options if o.action == Action.CALL)
        self.assertAlmostEqual(call.ev, d.equity * 150 - 50)
        self.assertIn("EXPLICACIÓN", report(d))

    def test_short_stack_all_in_is_a_call(self):
        d = run(hole=C("As Kd"), pot=200, to_call=500, stack=300, players=2)
        allin = next(o for o in d.options if o.action == Action.ALL_IN)
        self.assertEqual(allin.fold_equity, 0.0)
        self.assertNotIn(Action.CALL, [o.action for o in d.options])

    def test_invalid_input(self):
        with self.assertRaises(ValueError):
            Situation(hole=C("As Kd"), board=C("As 2c 3d"), pot=10, stack=100)


if __name__ == "__main__":
    unittest.main()
