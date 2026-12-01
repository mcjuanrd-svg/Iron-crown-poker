import random
import unittest

from poker_ai import learning as L
from poker_ai.agents import EngineAgent, ProfileBot, QAgent, TabularQ, encode
from poker_ai.analysis import DECK, parse_cards as C
from poker_ai.engine import Action, HeadsUpGame, Observation, shuffled_deck
from poker_ai.memory import connect
from poker_ai.strategy import RuleBook


class Fixed:
    def __init__(self, action, amount=0):
        self.action, self.amount = action, amount

    def act(self, obs):
        return self.action, self.amount

    def end_hand(self, result, seat):
        pass


class RandomAgent(Fixed):
    def __init__(self, seed):
        self.rng = random.Random(seed)

    def act(self, obs):
        return self.rng.choice(list(Action)), self.rng.randint(0, obs.stack)


def deck_with(*cards_text):
    cards = C(" ".join(cards_text))
    return cards + [c for c in DECK if c not in cards]


class EngineTest(unittest.TestCase):
    def test_chips_are_conserved(self):
        game, rng = HeadsUpGame(), random.Random(4)
        for i in range(300):
            res = game.play([RandomAgent(i), RandomAgent(i + 1000)], shuffled_deck(rng), button=i % 2, rng=rng)
            self.assertAlmostEqual(sum(res.net), 0)
            self.assertAlmostEqual(sum(res.ev_net), 0)
            self.assertLessEqual(max(abs(x) for x in res.net), game.stack)

    def test_fold_loses_blind(self):
        res = HeadsUpGame().play([Fixed(Action.FOLD), Fixed(Action.CHECK)], shuffled_deck(random.Random(1)))
        self.assertEqual(res.net, [-5, 5])  # el botón (ciega pequeña) se retira

    def test_showdown_winner(self):
        deck = deck_with("As Ah", "Kd Kc", "2s 7d 9h Jc 3s")
        res = HeadsUpGame().play([Fixed(Action.CALL), Fixed(Action.CHECK)], deck)
        self.assertEqual(res.net, [10, -10])

    def test_all_in_ev_separates_luck_from_decision(self):
        # AA all-in contra KK, sale un K: AA pierde la mano pero la decisión fue buena
        deck = deck_with("As Ah", "Kd Kc", "Ks 7d 2h 4c 9s")
        res = HeadsUpGame().play([Fixed(Action.ALL_IN), Fixed(Action.ALL_IN)], deck)
        self.assertEqual(res.net[0], -1000)
        self.assertGreater(res.ev_net[0], 500)  # ~ 0.82 * 2000 - 1000

    def test_normalize_illegal_actions(self):
        obs = Observation(0, [], [], 30, 10, 990, "BTN", [], 30, 10, "preflop")
        self.assertEqual(HeadsUpGame._normalize(Action.CHECK, 0, obs), (Action.FOLD, 0))
        self.assertEqual(HeadsUpGame._normalize(Action.RAISE, 12, obs), (Action.RAISE, 30))  # sube al mínimo
        self.assertEqual(HeadsUpGame._normalize(Action.RAISE, 5000, obs), (Action.ALL_IN, 990))


class QLearningTest(unittest.TestCase):
    def test_monte_carlo_update_is_mean(self):
        t = TabularQ()
        for r in (1, 2, 3, 6):
            t.update("s", 0, r)
        self.assertAlmostEqual(t.values("s")[0], 3.0)

    def test_learns_to_attack_an_opponent_that_always_folds(self):
        agent = QAgent(seed=1, epsilon=0.3)
        L.train(agent, opponents=[Fixed(Action.FOLD)], hands=3000, self_play=False)
        found = [p for p in L.patterns(agent, min_visits=50) if p["street"] == "preflop"]
        self.assertTrue(found)
        for p in found:  # nunca retirarse; atacar rinde lo máximo (pagar y apostar después empata)
            self.assertNotEqual(p["best"], "fold")
            self.assertGreaterEqual(p["values"]["aggressive"], max(p["values"].values()) - 0.1)

    def test_encode_for_dqn(self):
        self.assertEqual(len(encode((1, 2, 0, 1, 0, 2))), 12)

    def test_table_persistence(self):
        import tempfile, os
        t = TabularQ()
        t.update((0, 1, 0, 2, 0, 0), 2, 5.0)
        path = os.path.join(tempfile.mkdtemp(), "q.json")
        t.save(path)
        self.assertEqual(TabularQ.load(path).values((0, 1, 0, 2, 0, 0))[2], 5.0)


class ComparisonTest(unittest.TestCase):
    def test_same_strategy_has_no_difference(self):
        bot = ProfileBot("tight")
        cmp = L.compare(bot, ProfileBot("tight"), opponents=("loose",), deals=40)
        self.assertEqual(cmp.diff_bb100, 0)
        self.assertEqual(cmp.confidence, 0.5)

    def test_better_strategy_is_detected(self):
        cmp = L.compare(Fixed(Action.FOLD), EngineAgent(iterations=60), opponents=("loose",), deals=60)
        self.assertGreater(cmp.diff_bb100, 0)
        self.assertGreater(cmp.confidence, 0.95)


class ProposalTest(unittest.TestCase):
    def setUp(self):
        self.book = RuleBook(connect(":memory:"))
        self.book.set_policy("priority")
        self.bad = self.book.teach("Siempre retírate en el botón").rule

    def test_bad_rule_is_proposed_but_never_changed_without_approval(self):
        ids = L.propose_improvements(self.book, opponents=("loose",), deals=40, iterations=60, log=lambda *_: None)
        self.assertEqual(len(ids), 1)
        self.assertTrue(self.book.get(self.bad.id).active)  # solo propone
        text = L.format_proposals(L.proposals(self.book.db))
        for field in ("Estrategia actual", "Estrategia alternativa", "Resultados", "Diferencia",
                      "Nivel de confianza", "Recomendación", "obligatoria"):
            self.assertIn(field, text)
        L.accept(self.book, ids[0])
        self.assertFalse(self.book.get(self.bad.id).active)
        with self.assertRaises(ValueError):
            L.accept(self.book, ids[0])

    def test_reject_keeps_rule(self):
        ids = L.propose_improvements(self.book, opponents=("loose",), deals=40, iterations=60, log=lambda *_: None)
        L.reject(self.book.db, ids[0])
        self.assertTrue(self.book.get(self.bad.id).active)
        self.assertEqual(L.proposals(self.book.db), [])

    def test_accepting_new_rule_adds_it_as_experimental(self):
        from poker_ai.strategy import Rule
        cand = Rule(name="BTN preflop → agresivo", description="test", conditions={"streets": ["preflop"]},
                    action={"style": "aggressive"}, kind="experimental", priority=3)
        cmp = L.Comparison(100, 0, 5, 5, 1, 9, 0.97)
        import json
        pid = L._save_proposal(self.book.db, "add", "actual", "alt", cmp,
                               payload=json.dumps({k: getattr(cand, k) for k in
                                                   ("name", "description", "conditions", "action", "kind", "priority")}))
        L.accept(self.book, pid)
        self.assertEqual([r.kind for r in self.book.rules()][-1], "experimental")

    def test_evaluate_records_rule_results(self):
        conn = self.book.db
        L.evaluate(EngineAgent(self.book.rules(), iterations=60), opponents=("loose",), deals=10,
                   conn=conn, book=self.book)
        self.assertGreater(self.book.get(self.bad.id).times_applied, 0)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM simulations").fetchone()[0], 1)


if __name__ == "__main__":
    unittest.main()
