import random
import unittest

from poker_ai import analysis as A
from poker_ai.analysis import parse_cards as C


class HandRankTest(unittest.TestCase):
    def cat(self, text):
        return A.hand_rank(C(text))[0]

    def test_categories(self):
        self.assertEqual(self.cat("As Ks Qs Js Ts 2c 3d"), 8)
        self.assertEqual(self.cat("9h 9s 9d 9c 2h 3d 4c"), 7)
        self.assertEqual(self.cat("9h 9s 9d 2c 2h 3d 4c"), 6)
        self.assertEqual(self.cat("2h 7h 9h Jh Kh 3d 4c"), 5)
        self.assertEqual(self.cat("Ah 2d 3c 4s 5h 9d Kc"), 4)  # rueda A-5
        self.assertEqual(self.cat("9h 9s 9d 2c 5h"), 3)
        self.assertEqual(self.cat("9h 9s 2d 2c 5h"), 2)
        self.assertEqual(self.cat("9h 9s 3d 2c 5h"), 1)
        self.assertEqual(self.cat("Ah 9s 3d 2c 5h"), 0)

    def test_tiebreaks(self):
        self.assertGreater(A.hand_rank(C("As Ad Kc 7h 2s")), A.hand_rank(C("Ac Ah Qc 7d 2c")))
        self.assertGreater(A.hand_rank(C("6h 2d 3c 4s 5h")), A.hand_rank(C("Ah 2d 3c 4s 5h")))
        # tres parejas: cuentan las dos mejores y el kicker más alto
        self.assertEqual(A.hand_rank(C("Kh Kd 9c 9s 5h 5d 2c")), (2, 13, 9, 5))
        # dos tríos forman full
        self.assertEqual(A.hand_rank(C("Kh Kd Kc 9s 9h 9d 2c")), (6, 13, 9))

    def test_parse(self):
        self.assertEqual(C("A♠ 10h"), [(14, "s"), (10, "h")])
        with self.assertRaises(ValueError):
            C("As As")
        with self.assertRaises(ValueError):
            C("1x")


class MathTest(unittest.TestCase):
    def test_chen(self):
        self.assertEqual(A.chen_score(C("As Ah")), 20)
        self.assertEqual(A.chen_score(C("As Ks")), 12)
        self.assertEqual(A.chen_score(C("2s 2h")), 5)
        self.assertEqual(A.chen_score(C("7s 2h")), -1)

    def test_pot_odds(self):
        self.assertAlmostEqual(A.pot_odds(50, 150), 0.25)
        self.assertEqual(A.pot_odds(0, 150), 0.0)

    def test_draw_probability_exact(self):
        # 9 outs de color en el flop con 2 cartas por venir: 1 - C(38,2)/C(47,2)
        self.assertAlmostEqual(A.draw_probability(9, 47, 2), 1 - (38 * 37) / (47 * 46))
        self.assertAlmostEqual(A.draw_probability(8, 46, 1), 8 / 46)

    def test_outs(self):
        self.assertEqual(A.outs(C("Ah 9h"), C("Kh 5h 2c"))["flush"], 9)
        self.assertEqual(A.outs(C("8c 9d"), C("Tc Jh 2s"))["straight"], 8)
        self.assertEqual(A.outs(C("8c 9d"), C("Jh Qs 2c"))["straight"], 4)
        # pareja de 7 en el board: cartas que solo mejoran el board no cuentan como out
        draws = A.outs(C("Ac Kd"), C("7h 7s 2c"))
        self.assertEqual(draws["improve"], 6)  # 3 ases + 3 reyes

    def test_ev(self):
        self.assertAlmostEqual(A.ev_call(0.25, 150, 50), 0.0)  # equity == pot odds -> EV 0
        self.assertAlmostEqual(A.ev_call(0.5, 100, 50), 25.0)
        # fold_eq 1: gana el bote entero sin showdown
        self.assertAlmostEqual(A.ev_bet(0.0, 100, 0, 50, 1.0), 100.0)
        # pagan siempre, equity 50%, bote final 200: 0.5*200 - 50
        self.assertAlmostEqual(A.ev_bet(0.5, 100, 0, 50, 0.0), 50.0)

    def test_risk(self):
        self.assertAlmostEqual(A.risk(100, 1000, 0.6), 0.04)
        self.assertEqual(A.risk(0, 1000, 0.1), 0.0)


class EquityTest(unittest.TestCase):
    def test_exact_cases(self):
        rng = random.Random(1)
        # escalera de color real en el river: gana siempre
        self.assertEqual(A.equity(C("As Ks"), C("Qs Js Ts 2c 3d"), 2, 200, rng=rng), 1.0)
        # escalera real en la mesa: todos empatan
        self.assertAlmostEqual(A.equity(C("2c 3d"), C("As Ks Qs Js Ts"), 1, 200, rng=rng), 0.5)

    def test_known_preflop_equities(self):
        rng = random.Random(7)
        # valores de referencia publicados: AA vs 1 mano aleatoria ~85.2%, 72o ~34.6%
        self.assertAlmostEqual(A.equity(C("As Ah"), [], 1, 4000, rng=rng), 0.852, delta=0.02)
        self.assertAlmostEqual(A.equity(C("7s 2h"), [], 1, 4000, rng=rng), 0.346, delta=0.02)

    def test_tight_opponent_lowers_equity(self):
        rng = random.Random(3)
        loose = A.equity(C("Ts 9s"), [], 1, 3000, ["loose"], rng)
        tight = A.equity(C("Ts 9s"), [], 1, 3000, ["tight"], rng)
        self.assertLess(tight, loose)


if __name__ == "__main__":
    unittest.main()


class HandMeterTest(unittest.TestCase):
    """Medidor de la mano (LED + nombre): mismo evaluador que el bote, proyectos solo con tus cartas."""

    def m(self, hole, board="", omaha=False):
        return A.hand_meter(tuple(C(hole)), tuple(C(board)) if board else (), omaha)

    def test_preflop_only_hole_cards(self):
        self.assertEqual(self.m("7c 2d"), {"made": "high_card", "draw": None, "leds": 1})
        self.assertEqual(self.m("As Kd")["leds"], 3)
        self.assertEqual([self.m(h)["leds"] for h in ("2s 2d", "9s 9d", "Qs Qd")], [4, 5, 6])

    def test_made_hands_through_the_streets(self):
        self.assertEqual(self.m("Ah 2d", "3c 4s 5d")["made"], "straight")       # escalera baja A-5
        self.assertEqual(self.m("Ah Kd", "Qc Js Td")["made"], "straight")       # escalera alta
        self.assertEqual(self.m("Ts Js", "Qs Ks As"), {"made": "royal_flush", "draw": None, "leds": 9})
        self.assertEqual(self.m("9s 8s", "7s 6s 5s")["made"], "straight_flush")
        self.assertEqual(self.m("Ac Ad", "As Kd Kh 2c 3c")["made"], "full_house")
        self.assertEqual(self.m("Ks Qd", "Kd 7c 2h")["leds"], 5)                 # pareja máxima
        self.assertEqual(self.m("Ac Ad", "Kd 7c 2h")["leds"], 6)                 # sobrepareja
        for hole, board, made in (("Kh 7d", "Kc 7c 2h 9s", "two_pair"), ("7h 7d", "Ad Kc 7c", "trips"),
                                  ("2h 3h", "Kh 9h 5h Jc 4d", "flush"), ("9h 9d", "9c 9s 2d", "quads")):
            r = self.m(hole, board)
            self.assertEqual(r["made"], made)
            self.assertGreaterEqual(r["leds"], 7)

    def test_draws_are_not_made_hands(self):
        self.assertEqual(self.m("Ah 5h", "Kh 9h 2c"), {"made": "high_card", "draw": "flush", "leds": 5})
        self.assertEqual(self.m("9s 8s", "7d 6c 2h")["draw"], "straight")
        self.assertEqual(self.m("Ah 2d", "3c 4s Kd")["draw"], "gutshot")
        self.assertEqual(self.m("9s 8s", "Ts 7s 2h")["draw"], "flush_straight")
        self.assertEqual(self.m("Qh Jh", "Qc 9h 2h"), {"made": "pair", "draw": "flush", "leds": 6})
        self.assertIsNone(self.m("Ah 5h", "Kh 9h 2c 3d 7s")["draw"])          # en el river ya no hay proyectos
        self.assertIsNone(self.m("2c 3d", "Kh Qh Jh 9h")["draw"])             # el color lo hace el board, no tus cartas

    def test_board_hands_are_shared(self):
        self.assertEqual(self.m("3s 2d", "Kd Kc 7h"), {"made": "pair", "draw": None, "leds": 3})
        self.assertEqual(self.m("2c 3d", "Ah Kh Qh Jh Th")["leds"], 7)       # escalera real del board: la tiene todo el mundo

    def test_omaha_uses_two_hole_cards(self):
        self.assertEqual(self.m("Ah Kd Qc Jc", "2h 3h 4h 5s 9s", omaha=True)["made"], "high_card")  # A-5 necesitaría 4 del board
        self.assertEqual(self.m("Ah 2d Kc Jc", "3h 4h 5s 9d Tc", omaha=True)["made"], "straight")  # A-2 propias + 3-4-5
        self.assertNotEqual(self.m("Ac Kd Qc Js", "2h 3h 4h 5h 9h", omaha=True)["made"], "flush")  # sin dos corazones propios no hay color
