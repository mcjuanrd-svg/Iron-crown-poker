"""Catálogo de bots: acciones legales, variante correcta, configuración del operador."""
import json
import os
import random
import tempfile
import unittest

from poker_ai import bots as B
from poker_ai import learning as L
from poker_ai import lobby as LOBBY
from poker_ai.agents import QAgent, TabularQ
from poker_ai.engine import Action, Game, shuffled_deck


class Recorder:
    """Envuelve un agente y guarda lo que vio, para comprobar que lo aplicado fue legal."""

    def __init__(self, agent, seen):
        self.agent, self.seen = agent, seen

    def act(self, obs):
        self.seen.append(obs)
        return self.agent.act(obs)

    def end_hand(self, result, seat):
        self.agent.end_hand(result, seat)


def trained_table():
    agent = QAgent(seed=1)
    L.train(agent, hands=600, seed=2)
    return agent.table


class LegalityTest(unittest.TestCase):
    def check_legal(self, bot_ids, variant, hands=25, qtables=None):
        rng = random.Random(7)
        for h in range(hands):
            n = rng.randint(2, 6)
            seen = []
            agents = [Recorder(B.build_bot(bot_ids[(h + i) % len(bot_ids)], B.DEFAULT_ROSTER | {"learner": {
                "label": "Aprendiz", "kind": "qlearning", "qtable": "t"}}, variant, rng, qtables=qtables), seen)
                for i in range(n)]
            stacks = [rng.randint(30, 2000) for _ in range(n)]
            res = Game(variant=variant).play(agents, shuffled_deck(rng), button=rng.randrange(n), rng=rng, stacks=stacks)
            self.assertEqual(sum(res.net), 0)
            self.assertEqual(len(seen), len(res.log))
            for obs, (seat, _st, action, chips, to_call) in zip(seen, res.log):
                self.assertEqual(len(obs.hole), 4 if variant == "omaha" else 2)  # la variante correcta
                self.assertLessEqual(chips, obs.stack)
                if action == Action.FOLD:
                    self.assertGreater(to_call, 0)
                elif action == Action.CHECK:
                    self.assertEqual(to_call, 0)
                elif chips > to_call:
                    top = obs.stack if obs.max_raise is None else obs.max_raise
                    self.assertLessEqual(chips, top)
                    self.assertTrue(chips >= obs.min_raise or chips == obs.stack)

    def test_every_holdem_bot_plays_legally(self):
        self.check_legal(list(B.DEFAULT_ROSTER) + ["learner"], "holdem", qtables={"t": trained_table()})

    def test_every_omaha_bot_plays_legally(self):
        omaha_bots = [b for b, e in B.DEFAULT_ROSTER.items() if "omaha" in B.KINDS[e["kind"]]]
        self.assertGreaterEqual(len(omaha_bots), 5)
        self.check_legal(omaha_bots, "omaha")


class VariantTest(unittest.TestCase):
    def test_holdem_only_bots_refuse_omaha(self):
        roster = B.DEFAULT_ROSTER | {"learner": {"label": "Aprendiz", "kind": "qlearning", "qtable": "t"}}
        for bot_id in ("engine", "learner"):
            with self.assertRaises(B.BotConfigError):
                B.build_bot(bot_id, roster, "omaha", random.Random(1), qtables={"t": TabularQ()})

    def test_every_lobby_table_has_compatible_bots(self):
        for table in LOBBY.TABLES:
            for bot_id in set(LOBBY.bot_profiles(table)):
                B.check_variant(bot_id, B.DEFAULT_ROSTER, table["variant"])

    def test_profile_bots_follow_the_table_variant(self):
        bot = B.build_bot("tight", B.DEFAULT_ROSTER, "omaha", random.Random(1))
        res = Game(variant="omaha").play([bot, B.build_bot("loose", B.DEFAULT_ROSTER, "omaha", random.Random(2))],
                                         shuffled_deck(random.Random(3)))
        self.assertTrue(all(len(h) == 4 for h in res.holes))


class ConfigTest(unittest.TestCase):
    def write(self, data):
        path = os.path.join(tempfile.mkdtemp(), "bots.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f)
        return path

    def test_operator_can_add_styles_and_assign_tables(self):
        cfg = B.load_config(self.write({
            "roster": {"tiburon": {"label": "Tiburón", "kind": "profile", "profile": "aggressive",
                                   "params": [0.35, 0.5, 0.2, 0.1]}},
            "tables": {"cash-1": ["tiburon", "passive"]}}))
        self.assertEqual(LOBBY.bot_profiles(LOBBY.TABLE_BY_ID["cash-1"], cfg["tables"]),
                         ["tiburon", "passive", "tiburon", "passive", "tiburon"])
        bot = B.build_bot("tiburon", cfg["roster"], "holdem", random.Random(1))
        self.assertEqual(bot.params, (0.35, 0.5, 0.2, 0.1))

    def test_invalid_configs_are_rejected(self):
        bad = [
            {"roster": {"x": {"label": "X", "kind": "magia"}}},
            {"roster": {"x": {"label": "X", "kind": "profile", "profile": "tight", "params": [2, 0, 0, 0]}}},
            {"roster": {"x": {"kind": "profile", "profile": "tight"}}},                 # sin etiqueta visible
            {"roster": {"x": {"label": "X", "kind": "qlearning"}}},                     # sin tabla aprobada
            {"tables": {"cash-1": ["no_existe"]}},
        ]
        for data in bad:
            with self.assertRaises(B.BotConfigError, msg=data):
                B.load_config(self.write(data))

    def test_approved_qtable_bot_never_learns(self):
        table = trained_table()
        before = {k: list(v) for k, v in table.q.items()}
        roster = {"learner": {"label": "Aprendiz", "kind": "qlearning", "qtable": "t"}}
        bot = B.build_bot("learner", roster, "holdem", random.Random(1), qtables={"t": table})
        other = B.build_bot("loose", B.DEFAULT_ROSTER, "holdem", random.Random(2))
        for i in range(30):
            res = Game().play([bot, other], shuffled_deck(random.Random(i)), button=i % 2)
            bot.end_hand(res, 0)
        self.assertEqual({k: list(v) for k, v in table.q.items()}, before)
        self.assertEqual(bot.epsilon, 0.0)
        self.assertIn("explanation", bot.last)


if __name__ == "__main__":
    unittest.main()
