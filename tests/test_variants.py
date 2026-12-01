"""Omaha PLO-4, pot-limit, asientos eliminados y Sit & Go."""
import itertools
import random
import unittest

from poker_ai import analysis as A
from poker_ai.agents import EngineAgent, ProfileBot, quick_strength
from poker_ai.analysis import DECK, parse_cards as C
from poker_ai.engine import Action, Game, Observation, shuffled_deck
from poker_ai.interactive import InteractiveTable
from poker_ai.tournament import SitAndGo, blinds_for_hand, next_button, record_eliminations


class Script:
    def __init__(self, *moves):
        self.moves, self.seen = list(moves), []

    def act(self, obs):
        self.seen.append(obs)
        return self.moves.pop(0) if self.moves else (Action.CHECK, 0)

    def end_hand(self, result, seat):
        pass


class Always(Script):
    def __init__(self, action, amount=0):
        super().__init__()
        self.move = (action, amount)

    def act(self, obs):
        self.seen.append(obs)
        return self.move


class Chaos(Script):
    def __init__(self, seed):
        super().__init__()
        self.rng = random.Random(seed)

    def act(self, obs):
        return self.rng.choice(list(Action)), self.rng.randint(0, obs.stack)


def deck_with(*cards_text):
    cards = C(" ".join(cards_text))
    return cards + [c for c in DECK if c not in cards]


# ---------------------------------------------------------------- evaluador de Omaha

class OmahaRankTest(unittest.TestCase):
    def test_four_flush_on_board_needs_two_suited_hole_cards(self):
        board = C("2h 7h 9h Jh 3c")
        self.assertEqual(A.hand_rank(C("Ah Kd") + board)[0], 5)          # Hold'em: color con una carta
        self.assertNotEqual(A.omaha_rank(C("Ah Kd Qc 4s"), board)[0], 5)  # Omaha: no hay color
        self.assertEqual(A.omaha_rank(C("Ah Kh Qc 4s"), board)[0], 5)     # con dos corazones, sí

    def test_board_straight_does_not_play(self):
        board = C("5c 6d 7h 8s Kc")
        self.assertEqual(A.hand_rank(C("9d 2c") + board)[0], 4)
        self.assertEqual(A.omaha_rank(C("9d 2c 2d 2h"), board)[0], 1)   # solo una carta conecta: pareja de 2

    def test_quads_on_board_is_only_full_house(self):
        board = C("Ks Kh Kd Kc 2s")
        self.assertEqual(A.omaha_rank(C("As Ah Qc Qd"), board), (6, 13, 14))  # KKK + AA

    def test_exactly_two_and_three(self):
        # trío en el board + pareja propia = full; trío propio no cuenta (solo 2 cartas)
        self.assertEqual(A.omaha_rank(C("9s 9h 9d 2c"), C("Ac Kd 7h 4s 3c"))[0], 1)
        self.assertEqual(A.omaha_rank(C("2s 2h 5d 6c"), C("Ac Ad Ah 9s 3c"))[0], 6)

    def test_matches_brute_force_definition(self):
        rng = random.Random(5)
        for _ in range(500):
            cards = rng.sample(DECK, 9)
            hole, board = cards[:4], cards[4:]
            brute = max(A.hand_rank(list(five)) for five in itertools.combinations(cards, 5)
                        if sum(c in hole for c in five) == 2)
            self.assertEqual(A.omaha_rank(hole, board), brute)
            self.assertLessEqual(brute, A.hand_rank(cards))  # nunca mejor que usar libremente las 9

    def test_rejects_wrong_card_counts(self):
        with self.assertRaises(ValueError):
            A.omaha_rank(C("As Kd"), C("2c 3d 4h"))


# ---------------------------------------------------------------- reparto y apuestas de Omaha

class OmahaGameTest(unittest.TestCase):
    def test_deals_four_unique_cards_to_nine_players(self):
        res = Game(variant="omaha").play([Always(Action.CALL) for _ in range(9)], shuffled_deck(random.Random(1)))
        cards = [c for h in res.holes for c in h] + res.board
        self.assertTrue(all(len(h) == 4 for h in res.holes))
        self.assertEqual(len(set(cards)), 41)

    def test_pot_limit_raise_sizes(self):
        # 3 jugadores, ciegas 5/10. UTG (botón) sube el bote: 10 + (15 + 10) = 35
        utg = Script((Action.RAISE, 1000))
        sb = Script((Action.ALL_IN, 0))
        res = Game(variant="omaha").play([utg, sb, Always(Action.FOLD)], shuffled_deck(random.Random(2)), button=0)
        self.assertEqual(utg.seen[0].max_raise, 35)
        self.assertEqual(res.log[0][2:4], (Action.RAISE, 35))
        # SB: bote 50, para igualar 30 -> máximo 30 + (50 + 30) = 110 (subir a 115 en total)
        self.assertEqual(sb.seen[0].max_raise, 110)
        self.assertEqual(res.log[1][2:4], (Action.RAISE, 110))  # su "all-in" se limita al bote

    def test_short_all_in_within_pot_is_all_in(self):
        p0 = Script((Action.ALL_IN, 0))
        res = Game(variant="omaha").play([p0, Always(Action.CALL), Always(Action.CALL)],
                                          shuffled_deck(random.Random(3)), button=0, stacks=[30, 1000, 1000])
        self.assertEqual(res.log[0][2:4], (Action.ALL_IN, 30))

    def test_min_raise_and_post_flop_pot_bet(self):
        players = [Script((Action.CALL, 0), (Action.BET, 10_000)), Script((Action.CALL, 0)), Script((Action.CHECK, 0))]
        res = Game(variant="omaha").play(players, shuffled_deck(random.Random(4)), button=0)
        flop_bet = next(e for e in res.log if e[1] == "flop" and e[3] > 0)
        self.assertEqual(flop_bet[3], 30)  # bote de 30: la apuesta máxima es 30

    def test_split_pot(self):
        # los dos usan A-K propios con el mismo board: mismo color/escalera imposible, misma mano -> reparto
        deck = deck_with("As Kd 2c 3c", "Ah Kc 2d 3d", "Qs Jh Th 7c 7d")
        res = Game(variant="omaha").play([Always(Action.CALL), Always(Action.CHECK)], deck)
        self.assertEqual(res.net, [0, 0])

    def test_side_pots_use_omaha_ranking(self):
        # asiento 0 (stack corto) tiene color con 2 corazones; asiento 1 solo un corazón (no vale en Omaha)
        deck = deck_with("Ah Kh 2c 3d", "Qh 9s 9c 4d", "8s 8c 4c 5s", "2h 7h Jh 9d Ts")
        res = Game(variant="omaha").play([Always(Action.ALL_IN)] * 3, deck, button=0, stacks=[100, 300, 300])
        self.assertEqual(res.net[0], 200)                         # gana el bote principal con el color
        self.assertEqual([(a, sorted(e), w) for a, e, w in res.pots], [(300, [0, 1, 2], [0]), (400, [1, 2], [1])])
        self.assertEqual(sum(res.net), 0)

    def test_legal_actions_and_conservation_fuzz(self):
        rng = random.Random(8)
        for i in range(200):
            n = rng.randint(2, 9)
            stacks = [rng.randint(15, 2000) for _ in range(n)]
            seen = []

            class Rec(Chaos):
                def act(self, obs):
                    seen.append(obs)
                    return super().act(obs)
            res = Game(variant="omaha").play([Rec(i * 10 + s) for s in range(n)], shuffled_deck(rng),
                                              button=rng.randrange(n), rng=rng, stacks=stacks)
            self.assertEqual(sum(res.net), 0)
            self.assertAlmostEqual(sum(res.ev_net), 0, places=6)
            for obs, (seat, _st, action, chips, to_call) in zip(seen, res.log):
                if chips > to_call and action != Action.CALL:
                    self.assertLessEqual(chips, obs.max_raise, "subida por encima del bote")
                    self.assertTrue(chips >= obs.min_raise or chips == obs.stack)


# ---------------------------------------------------------------- Hold'em intacto y asientos eliminados

class HoldemUnchangedTest(unittest.TestCase):
    def test_no_limit_has_no_cap(self):
        utg = Script((Action.RAISE, 1000))
        res = Game().play([utg, Always(Action.FOLD), Always(Action.FOLD)], shuffled_deck(random.Random(2)), button=0)
        self.assertEqual(utg.seen[0].max_raise, 1000)
        self.assertEqual(res.log[0][2:4], (Action.ALL_IN, 1000))

    def test_unknown_variant(self):
        with self.assertRaises(ValueError):
            Game(variant="stud")


class BustedSeatTest(unittest.TestCase):
    def test_busted_seat_gets_no_cards_and_never_acts(self):
        out = Always(Action.CALL)
        res = Game().play([out, Always(Action.CALL), Always(Action.CHECK)], shuffled_deck(random.Random(6)),
                          button=0, stacks=[0, 500, 500])
        self.assertEqual(res.holes[0], [])
        self.assertEqual(out.seen, [])
        self.assertEqual(res.net[0], 0)
        self.assertEqual(res.positions[0], "")
        self.assertEqual(res.button, 1)  # el botón pasa al siguiente asiento con fichas
        self.assertEqual(sorted(p for p in res.positions.values() if p), ["BB", "BTN"])

    def test_needs_two_players_with_chips(self):
        with self.assertRaises(ValueError):
            Game().play([Always(Action.CALL)] * 3, shuffled_deck(random.Random(1)), stacks=[0, 0, 500])


# ---------------------------------------------------------------- Sit & Go

class SitAndGoTest(unittest.TestCase):
    def test_blinds_double_every_two_hands(self):
        self.assertEqual([blinds_for_hand(h) for h in range(6)],
                         [(10, 20), (10, 20), (20, 40), (20, 40), (40, 80), (40, 80)])

    def test_eliminations_and_places(self):
        places = record_eliminations({}, [500, 300, 700], [0, 1500, 0])
        self.assertEqual(places, {2: 2, 0: 3, 1: 1})  # quien empezó con más fichas queda por delante
        tie = record_eliminations({}, [400, 400, 700], [0, 0, 1500])
        self.assertEqual(tie, {0: 2, 1: 2, 2: 1})  # mismo stack inicial: comparten puesto
        self.assertEqual(next_button([0, 300, 0, 200], 1), 3)

    def test_full_tournament(self):
        for seed in range(5):
            sng = SitAndGo([ProfileBot(p, seed + i) for i, p in enumerate(["loose", "aggressive", "maniac"])],
                           random.Random(seed))
            places = sng.run()
            self.assertTrue(sng.finished)
            self.assertEqual(sum(sng.stacks), 1500)                  # las fichas se conservan
            self.assertEqual(sorted(places.values())[0], 1)
            self.assertEqual(len(places), 3)
            self.assertLess(sng.hand_index, 60)                      # ciegas dobles: termina rápido

    def test_only_three_players(self):
        with self.assertRaises(ValueError):
            SitAndGo([ProfileBot("loose")] * 4, random.Random(1))


# ---------------------------------------------------------------- bots e interfaz de mesa

class BotsAndTableTest(unittest.TestCase):
    def test_profile_bots_understand_omaha_and_engine_refuses(self):
        obs = Observation(1, C("As Ah Ks Kh"), [], 15, 10, 990, "BB", [], 30, 10, "preflop", 3, [0, 2], 35, "omaha")
        self.assertGreater(quick_strength(obs), 0.8)
        with self.assertRaises(ValueError):
            EngineAgent(iterations=20).act(obs)

    def test_interactive_omaha_and_sitgo(self):
        t = InteractiveTable(6, 1000, ["passive"] * 5, variant="omaha")
        s = t.start_hand()
        self.assertEqual((s["variant"], s["hole_cards"], s["pot_limit"]), ("omaha", 4, True))
        self.assertEqual(len(s["players"][0]["hole"]), 4)

        sng = InteractiveTable(3, 500, ["maniac", "maniac"], small_blind=10, big_blind=20, mode="sitgo")
        for _ in range(200):  # el jugador humano se retira siempre; los bots muy agresivos lo eliminan
            if sng.tournament_over():
                break
            sng.start_hand()
            while True:
                st = sng.state()
                if st["status"] in ("finished", "error"):
                    break
                if st["your_turn"] and not st["action_pending"]:
                    sng.act("fold" if st["to_call"] else "check")
        st = sng.state()
        self.assertEqual(st["mode"], "sitgo")
        self.assertTrue(st["tournament"]["finished"])
        self.assertFalse(st["can_next"])
        self.assertIn(st["tournament"]["hero_place"], (1, 2, 3))
        self.assertEqual(sum(sng.stacks), 1500)


if __name__ == "__main__":
    unittest.main()
