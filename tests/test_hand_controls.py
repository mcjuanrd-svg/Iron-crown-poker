"""Controles de mano: Retirarse es siempre retirarse para una persona; los bots no cambian; prueba de la interfaz."""
import random
import shutil
import subprocess
import unittest
from pathlib import Path

from poker_ai.engine import Action, Game, shuffled_deck
from poker_ai.interactive import validate_action


class Scripted:
    """Pasa siempre, salvo en el flop, donde hace lo indicado."""

    def __init__(self, flop_action, real_fold=False):
        self.flop_action, self.real_fold = flop_action, real_fold

    def act(self, obs):
        if obs.street == "flop":
            return self.flop_action, 0
        return (Action.CALL, obs.to_call) if obs.to_call else (Action.CHECK, 0)


def play(agents):
    return Game(1000, 5, 10).play(agents, shuffled_deck(random.Random(4)), button=0, rng=random.Random(4))


class RealFoldTest(unittest.TestCase):
    def test_person_folding_with_nothing_to_call_really_folds(self):
        res = play([Scripted(Action.FOLD, real_fold=True), Scripted(Action.CHECK)])
        self.assertTrue(res.folded[0])
        self.assertIn((0, "flop", Action.FOLD, 0, 0), res.log)
        self.assertFalse(res.showdown)

    def test_bots_still_get_a_free_check(self):
        res = play([Scripted(Action.FOLD), Scripted(Action.CHECK)])
        self.assertFalse(res.folded[0])
        self.assertIn((0, "flop", Action.CHECK, 0, 0), res.log)

    def test_server_accepts_fold_without_bet_and_never_turns_it_into_another_action(self):
        class Obs:
            to_call, stack, max_raise, min_raise = 0, 500, None, 10
        self.assertEqual(validate_action(Obs, "fold"), (Action.FOLD, 0))
        self.assertEqual(Game._normalize(Action.FOLD, 0, Obs, real_fold=True), (Action.FOLD, 0))

    def test_online_human_seats_use_real_fold(self):
        try:
            from poker_ai.online.tables import _Human
        except ImportError:
            self.skipTest("faltan las dependencias de la sala online")
        self.assertTrue(_Human.real_fold)


@unittest.skipUnless(shutil.which("node"), "node no está instalado")
class UiTest(unittest.TestCase):
    def test_ui_suite(self):
        """Todas las pruebas de interfaz de tests/ui (panel de acciones, reacciones e idiomas)."""
        ui = sorted(str(f) for f in (Path(__file__).parent / "ui").glob("*.test.js"))
        r = subprocess.run(["node", "--test", *ui], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
