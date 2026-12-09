"""Omaha High de 4 cartas (PLO4) y de 5 cartas (PLO5): evaluador, reparto, apuestas Pot-Limit y mesas del lobby."""
import itertools
import random
import unittest

from poker_ai import analysis as A
from poker_ai import lobby as L
from poker_ai.agents import ProfileBot
from poker_ai.analysis import DECK, parse_cards as C
from poker_ai.engine import Action, Game, award, shuffled_deck
from tests.test_variants import Always, Chaos, Script, deck_with


def brute(hole, board):
    """Definición literal: de todas las manos de 5 cartas, solo las que tienen exactamente 2 propias y 3 del board."""
    return max(A.hand_rank(list(five)) for five in itertools.combinations([*hole, *board], 5)
               if sum(c in hole for c in five) == 2)


class EvaluatorTest(unittest.TestCase):
    def test_plo4_and_plo5_match_the_definition(self):
        rng = random.Random(51)
        for k in (4, 5):
            for _ in range(400):
                cards = rng.sample(DECK, k + 5)
                self.assertEqual(A.omaha_rank(cards[:k], cards[k:]), brute(cards[:k], cards[k:]))

    def test_exactly_two_hole_cards_in_plo5(self):
        board = C("Ah Kh 7h 2c 3d")
        self.assertNotEqual(A.omaha_rank(C("Qh 9s 8c 4d 5s"), board)[0], 5)  # un corazón propio: sin color
        self.assertEqual(A.omaha_rank(C("Qh Jh 8c 4d 5s"), board)[0], 5)      # dos propios: color
        # tres o cuatro propias no cuentan: 5 corazones en la mano con un board sin corazones no hacen color
        self.assertNotEqual(A.omaha_rank(C("Ah Kh Qh Jh 9h"), C("2c 3d 4s 7c 8d"))[0], 5)
        # escalera del board (5 cartas comunes) no juega: hay que usar 2 propias
        self.assertEqual(A.omaha_rank(C("2s 2h 3c 3d Kc"), C("9c Td Jh Qs As"))[0], 1)

    def test_quads_and_trips_limits(self):
        # tres ases propios y uno en el board: solo dos propios valen -> full AAA-KK, nunca póker de ases
        self.assertEqual(A.omaha_rank(C("As Ah Ad 2c 3c"), C("Ac Kd Ks 7h 4s")), (6, 14, 13))
        # board con trío: con una pareja propia es full, nunca póker con una sola carta propia
        # póker en el board: solo se usan 3 -> trío de K con dos kickers propios (A y 9), nunca póker
        self.assertEqual(A.omaha_rank(C("Ah 2h 3d 4c 9c"), C("Kd Kh Kc Ks 7h")), (3, 13, 14, 9))
        self.assertEqual(A.omaha_rank(C("9s 9h 3d 4c 2c"), C("Kd Kh Kc 7s 6h"))[0], 6)  # full KKK99

    def test_ranking_order_and_kickers(self):
        board = C("2c 7d 9h Jc Ks")
        hands = {
            "high": C("Ah 4s 5d 3h 8c"), "pair": C("Ah Ad 3s 4s 6c"), "two_pair": C("Kd 9d 3s 4h 5c"),
            "trips": C("Jd Jh 3s 4c 5c"), "straight": C("Td Qh 2s 3h 4h"),
        }
        ranks = {k: A.omaha_rank(h, board) for k, h in hands.items()}
        self.assertEqual([ranks[k][0] for k in ("high", "pair", "two_pair", "trips", "straight")], [0, 1, 2, 3, 4])
        # mismo par de ases: decide el kicker (K del board ya está en las dos)
        a = A.omaha_rank(C("As Ac 3d 4d 5h"), C("Ad Kh 8s 6c 2h"))
        b = A.omaha_rank(C("Ah Qd 3c 4c 5s"), C("Ad Kh 8s 6c 2h"))
        self.assertGreater(a, b)  # trío de ases > pareja de ases
        k1 = A.omaha_rank(C("Ah Qs 3d 4h 5c"), C("Ac 9d 7s 6c 2h"))
        k2 = A.omaha_rank(C("As Js 3c 4s 5d"), C("Ac 9d 7s 6c 2h"))
        self.assertGreater(k1, k2)  # AA con Q de kicker gana a AA con J
        royal = A.omaha_rank(C("Ah Kh 2c 3d 4s"), C("Qh Jh Th 5c 6d"))
        self.assertEqual(royal[:2], (8, 14))

    def test_rejects_wrong_card_counts(self):
        for hole in ("As Kd", "As Kd Qc", "As Kd Qc Jh Th 9s"):
            with self.assertRaises(ValueError):
                A.omaha_rank(C(hole), C("2c 3d 4h"))

    def test_hand_meter_plo5_preflop_never_shows_flush(self):
        self.assertEqual(A.hand_meter(tuple(C("Ah Kh Qh Jh 9h")), (), True)["made"], "high_card")
        self.assertEqual(A.hand_meter(tuple(C("Ah Ad Kh Qh 2c")), (), True)["made"], "pair")


class Plo5GameTest(unittest.TestCase):
    def test_deals_five_unique_cards_up_to_nine_players(self):
        for n in (2, 6, 9):
            res = Game(variant="omaha5").play([Always(Action.CALL) for _ in range(n)], shuffled_deck(random.Random(n)))
            cards = [c for h in res.holes for c in h] + res.board
            self.assertTrue(all(len(h) == 5 for h in res.holes))
            self.assertEqual(len(set(cards)), 5 * n + 5)

    def test_plo4_still_deals_four(self):
        res = Game(variant="omaha").play([Always(Action.CALL)] * 6, shuffled_deck(random.Random(3)))
        self.assertTrue(all(len(h) == 4 for h in res.holes))

    def test_pot_limit_raise_sizes_are_the_same_as_plo4(self):
        utg = Script((Action.RAISE, 1000))
        sb = Script((Action.ALL_IN, 0))
        res = Game(variant="omaha5").play([utg, sb, Always(Action.FOLD)], shuffled_deck(random.Random(2)), button=0)
        self.assertEqual(utg.seen[0].max_raise, 35)       # 10 + (15 + 10)
        self.assertEqual(sb.seen[0].max_raise, 110)       # 30 + (50 + 30)
        self.assertEqual(res.log[1][2:4], (Action.RAISE, 110))
        self.assertEqual(len(utg.seen[0].hole), 5)

    def test_min_raise_is_the_big_blind_or_last_raise(self):
        p = Script((Action.RAISE, 1))
        Game(variant="omaha5").play([p, Always(Action.CALL), Always(Action.CALL)], shuffled_deck(random.Random(9)), button=0)
        self.assertEqual(p.seen[0].min_raise, 20)  # igualar 10 + subir al menos la ciega grande (10)

    def test_split_pot_with_odd_chip(self):
        # los dos juegan A-K propios con el mismo board -> la misma escalera de broadway, bote repartido
        deck = deck_with("As Kd 2c 3c 4h", "Ah Kc 2d 3d 4s", "Qs Jh Th 7c 7d")
        res = Game(variant="omaha5").play([Always(Action.CALL), Always(Action.CHECK)], deck)
        self.assertEqual(res.net, [0, 0])
        # bote impar (35) entre dos manos iguales de PLO5: la ficha sobrante va al primero a la izquierda del botón
        board = C("Qs Jh Th 7c 7d")
        ranks = [A.omaha_rank(C(h), board) for h in ("As Kd 2c 3c 4h", "Ah Kc 2d 3d 4s", "5c 6c 8h 2s 9d")]
        payout, detail = award([(35, [0, 1, 2])], ranks, order=lambda i: (i - 1) % 3)  # botón en el asiento 0
        self.assertEqual(payout, {1: 18, 0: 17})
        self.assertEqual(detail[0][2], [1, 0])

    def test_side_pots_use_two_plus_three(self):
        # asiento 0 (corto) tiene color con 2 corazones; el bote secundario se lo lleva el trío de 9 del asiento 1
        deck = deck_with("Ah Kh 2c 3d 4s", "Qs 9s 9c 4d 5c", "8s 8c 4c 3c 3s", "2h 7h Jh 9d Ts")
        res = Game(variant="omaha5").play([Always(Action.ALL_IN)] * 3, deck, button=0, stacks=[100, 300, 300])
        self.assertEqual(res.net[0], 200)  # bote principal (3 × 100) con el color
        self.assertEqual([(a, sorted(e), w) for a, e, w in res.pots], [(300, [0, 1, 2], [0]), (400, [1, 2], [1])])
        self.assertEqual(sum(res.net), 0)

    def test_uncalled_bet_returns(self):
        p0 = Script((Action.ALL_IN, 0))
        res = Game(variant="omaha5").play([p0, Always(Action.FOLD), Always(Action.FOLD)],
                                           shuffled_deck(random.Random(6)), button=0, stacks=[1000, 1000, 1000])
        self.assertEqual(res.net, [15, -5, -10])  # la subida que nadie paga vuelve: solo gana las ciegas
        self.assertFalse(res.showdown)

    def test_fuzz_conservation_and_legal_amounts(self):
        rng = random.Random(77)
        for s in range(60):
            n = rng.randint(2, 6)
            stacks = [rng.randint(5, 600) for _ in range(n)]
            res = Game(variant="omaha5").play([Chaos(s * 10 + i) for i in range(n)], shuffled_deck(rng),
                                               button=rng.randrange(n), stacks=stacks)
            self.assertEqual(sum(res.net), 0)
            self.assertTrue(all(res.net[i] >= -stacks[i] for i in range(n)))

    def test_profile_bots_play_plo5(self):
        bots = [ProfileBot(p, seed=i) for i, p in enumerate(["passive", "loose", "tight", "aggressive", "bluffer", "passive"])]
        rng = random.Random(4)
        for _ in range(30):
            res = Game(variant="omaha5").play(bots, shuffled_deck(rng), button=rng.randrange(6))
            self.assertEqual(sum(res.net), 0)


class OmahaTablesTest(unittest.TestCase):
    EXPECTED = [  # orden, nombre, variante, ciegas, buy-in, nivel mínimo
        ("omaha-1", "THE ROYAL FORGE", "omaha", 5, 10, 200, 1_000, 1),
        ("omaha-2", "GOLDEN KEEP", "omaha", 25, 50, 1_000, 5_000, 1),
        ("omaha-3", "THE IRON VAULT", "omaha", 100, 200, 4_000, 20_000, 1),
        ("omaha-4", "ROYAL ARENA", "omaha5", 100, 200, 5_000, 50_000, 1),
        ("omaha-5", "FIVE KINGDOMS", "omaha5", 250, 500, 20_000, 100_000, 1),
        ("omaha-6", "HIGH STAKES HALL", "omaha5", 500, 1_000, 50_000, 500_000, 1),
    ]

    def test_six_tables_in_order_with_exact_values(self):
        got = [(t["id"], t["name"], t["variant"], t["small_blind"], t["big_blind"], t["min_buy_in"], t["max_buy_in"],
                t["min_player_level"]) for t in L.catalog()["tables"] if t["category"] == "omaha"]
        self.assertEqual(got, self.EXPECTED)
        self.assertTrue(all(t["seats"] == 6 and t["mode"] == "cash" for t in L.TABLES if t["category"] == "omaha"))

    def test_buy_in_limits_enforced(self):
        self.assertEqual(L.validate_join("omaha-5", 20_000)["variant"], "omaha5")
        for tid, lo, hi in (("omaha-4", 5_000, 50_000), ("omaha-5", 20_000, 100_000), ("omaha-6", 50_000, 500_000)):
            L.validate_join(tid, lo), L.validate_join(tid, hi)
            for bad in (lo - 1, hi + 1):
                with self.assertRaises(ValueError):
                    L.validate_join(tid, bad)


if __name__ == "__main__":
    unittest.main()
