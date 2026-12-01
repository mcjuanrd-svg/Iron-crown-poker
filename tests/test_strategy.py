import random
import unittest

from poker_ai.analysis import parse_cards as C
from poker_ai.decision import Situation, decide
from poker_ai.engine import Action
from poker_ai.memory import connect
from poker_ai.strategy import RuleBook, interpret

ACES = "Cuando tenga una pareja de ases quiero que juegues agresivamente."
SB_WEAK = "Cuando esté en posición de ciega pequeña y tenga cartas débiles, quiero que seas conservador."
EXPLOIT = ("Cuando detectes que un rival apuesta demasiado frecuentemente, quiero que estudies "
           "la posibilidad de explotar esa tendencia.")


class InterpretTest(unittest.TestCase):
    def test_user_examples(self):
        c, a, k, q = interpret(ACES)
        self.assertEqual((c, a, k, q), ({"pair_rank": 14}, {"style": "aggressive"}, "preference", []))
        c, a, k, q = interpret(SB_WEAK)
        self.assertEqual(c, {"chen_max": 6, "positions": ["SB"]})
        self.assertEqual(a, {"style": "conservative"})
        c, a, k, q = interpret(EXPLOIT)
        self.assertEqual((c, a, k, q), ({"opponents": ["aggressive"]}, {"style": "exploit"}, "experimental", []))

    def test_mandatory_and_negation(self):
        c, a, k, q = interpret("Nunca vayas all-in con cartas débiles")
        self.assertEqual((c, a, k), ({"chen_max": 6}, {"forbid": ["all_in"]}, "mandatory"))
        self.assertEqual(interpret("Si estoy en el botón, siempre sube")[1], {"force": "raise"})
        self.assertEqual(interpret("En el river no seas agresivo")[1], {"style": "conservative"})
        c, a, k, q = interpret("Si estoy en el botón, siempre retírate con cartas débiles")
        self.assertEqual((c, a, k), ({"positions": ["BTN"], "chen_max": 6}, {"force": "fold"}, "mandatory"))

    def test_ambiguous_asks(self):
        self.assertTrue(interpret("Juega bien")[3])                       # sin acción ni situación
        self.assertTrue(interpret("Explota a los rivales en el flop")[3])  # ¿qué tendencia?
        self.assertFalse(interpret("Siempre juega agresivo")[3])           # 'siempre' es una situación válida


class RuleBookTest(unittest.TestCase):
    def setUp(self):
        self.book = RuleBook(connect(":memory:"))

    def test_saves_with_all_fields_and_never_forgets_instructions(self):
        r = self.book.teach(ACES).rule
        self.assertTrue(r.id and r.name and r.description and r.created_at)
        self.assertEqual((r.kind, r.priority, r.times_applied, r.result_chips), ("preference", 5, 0, 0))
        self.book.teach("Juega bien")
        self.book.delete(r.id)
        # el historial de instrucciones se conserva aunque la regla se borre o sea ambigua
        self.assertEqual(self.book.db.execute("SELECT COUNT(*) FROM instructions").fetchone()[0], 2)
        self.assertEqual(self.book.rules(), [])

    def test_ambiguous_is_not_saved(self):
        res = self.book.teach("Juega bien")
        self.assertEqual(res.status, "ambiguous")
        self.assertEqual(self.book.rules(), [])

    def test_conflict_policy_ask_blocks_then_force_saves(self):
        self.book.teach("Con cartas fuertes juega agresivo")
        res = self.book.teach("Con pareja de ases sé conservador")
        self.assertEqual(res.status, "conflict")
        self.assertEqual(len(self.book.rules()), 1)
        self.assertEqual(self.book.teach("Con pareja de ases sé conservador", force=True).status, "saved")
        self.assertEqual(len(self.book.conflicts()), 1)

    def test_no_conflict_when_situations_cannot_overlap(self):
        self.book.teach(ACES)
        self.assertEqual(self.book.teach(SB_WEAK).status, "saved")  # AA nunca es mano débil

    def test_policy_is_persistent_and_validated(self):
        self.book.set_policy("priority")
        self.assertEqual(RuleBook(self.book.db).policy, "priority")
        with self.assertRaises(ValueError):
            self.book.set_policy("random")

    def test_update_and_results(self):
        r = self.book.teach(ACES).rule
        self.book.update(r.id, priority=9, active=False)
        self.assertEqual(self.book.rules(), [])
        self.assertEqual(self.book.get(r.id).priority, 9)
        self.book.record_result([r.id], 120)
        self.book.record_result([r.id], -20)
        r = self.book.get(r.id)
        self.assertEqual((r.times_applied, r.result_chips), (2, 100))


class ApplyRulesTest(unittest.TestCase):
    def setUp(self):
        self.book = RuleBook(connect(":memory:"))

    def run_decision(self, **kw):
        return decide(Situation(**kw), iterations=1000, rng=random.Random(2), rules=self.book.rules())

    def test_mandatory_forbid_removes_action(self):
        self.book.teach("Nunca hagas fold en el botón")
        d = self.run_decision(hole=C("7s 2h"), pot=300, to_call=1000, stack=1000, position="BTN")
        self.assertNotEqual(d.best.action, Action.FOLD)
        self.assertEqual(d.math_best.action, Action.FOLD)  # la matemática sigue visible
        self.assertIn("recomendación matemática era FOLD", d.explanation)

    def test_rule_only_applies_in_its_situation(self):
        self.book.teach("Siempre retírate desde la ciega pequeña")
        d = self.run_decision(hole=C("As Ah"), pot=30, to_call=20, stack=1000, position="BTN")
        self.assertEqual(d.rules_applied, [])

    def test_conflict_resolved_by_authority(self):
        self.book.set_policy("priority")
        self.book.teach("Con cartas fuertes juega agresivo")
        self.book.teach("Siempre sé conservador en el botón")
        d = self.run_decision(hole=C("As Ah"), pot=30, to_call=20, stack=1000, position="BTN")
        self.assertEqual([r.kind for r in d.rules_applied], ["mandatory"])
        self.assertEqual(len(d.rules_dropped), 1)


if __name__ == "__main__":
    unittest.main()
