"""Aprendizaje, comparación y propuestas en mesas de 3 a 9 jugadores."""
import json
import os
import tempfile
import unittest

from poker_ai import learning as L
from poker_ai.agents import EngineAgent, ProfileBot, QAgent, TabularQ, q_state
from poker_ai.analysis import parse_cards as C
from poker_ai.engine import Action, Observation
from poker_ai.memory import connect
from poker_ai.strategy import RuleBook


class Fold:
    def act(self, obs):
        return Action.FOLD, 0

    def end_hand(self, result, seat):
        pass


class Shove(Fold):
    def act(self, obs):
        return Action.ALL_IN, obs.stack


def obs(position, players, street="preflop", board=()):
    return Observation(0, C("As Kd"), list(board), 15, 10, 990, position, [], 30, 10, street, players, [])


class StateTest(unittest.TestCase):
    def test_state_knows_position_group_and_table_size(self):
        self.assertEqual(q_state(obs("UTG", 6))[3:], (0, 0, 2))   # inicial, sin agresión, 5+ jugadores
        self.assertEqual(q_state(obs("HJ", 4))[3:], (1, 0, 1))
        self.assertEqual(q_state(obs("CO", 9))[3], 2)
        self.assertEqual(q_state(obs("SB", 3))[3:], (3, 0, 1))
        self.assertEqual(q_state(obs("BTN", 2))[3:], (2, 0, 0))   # heads-up: el botón es posición tardía

    def test_old_table_version_is_not_mixed_in(self):
        path = os.path.join(tempfile.mkdtemp(), "q.json")
        with open(path, "w") as f:  # formato de la versión anterior: claves de 5 elementos sin versión
            json.dump({json.dumps([0, 1, 0, 1, 0]): {"q": [1, 2, 3, 4, 5], "n": [1, 1, 1, 1, 1]}}, f)
        self.assertEqual(len(TabularQ.load(path).q), 0)
        t = TabularQ()
        t.update((0, 1, 0, 2, 0, 2), 3, 4.0)
        t.save(path)
        self.assertEqual(TabularQ.load(path).values((0, 1, 0, 2, 0, 2))[3], 4.0)


class TableComparisonTest(unittest.TestCase):
    def test_same_strategy_same_hands(self):
        cmp = L.compare(ProfileBot("tight"), ProfileBot("tight"), deals=60, players=6)
        self.assertEqual((cmp.diff_bb100, cmp.confidence, cmp.hands), (0, 0.5, 120))  # 60 manos A + 60 B

    def test_table_is_deterministic_and_rotates_button(self):
        a = L.play_table(ProfileBot("loose"), L.TABLE_OPPONENTS, 30, seed=4, players=6)
        b = L.play_table(ProfileBot("loose"), L.TABLE_OPPONENTS, 30, seed=4, players=6)
        self.assertEqual(a, b)
        with self.assertRaises(ValueError):
            L.play_table(Fold(), L.TABLE_OPPONENTS, 5, players=2)

    def test_better_strategy_detected_at_full_ring(self):
        # ir all-in en todas las manos contra 8 rivales pierde mucho más que retirarse siempre
        cmp = L.compare(Shove(), Fold(), deals=150, players=9)
        self.assertGreater(cmp.ci_low, 0)
        self.assertGreater(cmp.confidence, 0.99)

    def test_evaluate_table(self):
        conn = connect(":memory:")
        out = L.evaluate(ProfileBot("tight"), deals=40, conn=conn, label="t", players=6)
        self.assertEqual(list(out), ["mesa de 6"])
        self.assertEqual(out["mesa de 6"].hands, 40)
        row = conn.execute("SELECT opponent, hands FROM simulations").fetchone()
        self.assertEqual(row["hands"], 40)
        self.assertEqual(row["opponent"].count(",") + 1, 5)  # 5 rivales


class TableTrainingTest(unittest.TestCase):
    def test_training_covers_all_position_groups(self):
        agent = L.train(QAgent(seed=2), hands=4000, players=6, seed=1)
        groups = {state[3] for state in agent.table.n}
        crowds = {state[5] for state in agent.table.n}
        self.assertEqual(groups, {0, 1, 2, 3})
        self.assertIn(2, crowds)
        found = L.patterns(agent, min_visits=100)
        self.assertTrue({p["position"] for p in found} - {"late", "blinds"})  # aparecen posiciones nuevas
        for rule in L.candidate_rules(found, top=5):
            self.assertTrue(set(rule.conditions["positions"]) <= {"UTG", "UTG+1", "UTG+2", "MP", "LJ", "HJ", "CO",
                                                                   "BTN", "SB", "BB"})

    def test_training_is_reproducible(self):
        a = L.train(QAgent(seed=3), hands=800, players=9, seed=2)
        b = L.train(QAgent(seed=3), hands=800, players=9, seed=2)
        self.assertEqual(dict(a.table.q), dict(b.table.q))

    def test_proposal_validated_at_table(self):
        book = RuleBook(connect(":memory:"))
        book.set_policy("priority")
        book.teach("Siempre ve all-in")
        ids = L.propose_improvements(book, deals=80, iterations=40, players=6, log=lambda *_: None)
        self.assertEqual(len(ids), 1)
        p = L.proposals(book.db)[0]
        self.assertIn("mesa de 6", p["alternative"])
        self.assertGreater(p["ci_low"], 0)
        self.assertTrue(book.rules()[0].active)  # solo propone


if __name__ == "__main__":
    unittest.main()
