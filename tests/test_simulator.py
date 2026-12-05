import random
import unittest

from poker_ai.agents import EngineAgent, PROFILES_ES, ProfileBot
from poker_ai.analysis import DECK, parse_cards as C
from poker_ai.engine import Action, Game, award, format_history, position_names, shuffled_deck
from poker_ai.memory import connect
from poker_ai.simulator import StatsBook, run_session


class Script:
    """Agente que juega una lista fija de acciones y anota lo que vio."""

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


BLANK_BOARD = "2c 7d 9h 4s Jh"


class DealingTest(unittest.TestCase):
    def test_positions(self):
        self.assertEqual(position_names(2, 0), {0: "BTN", 1: "BB"})
        self.assertEqual(position_names(3, 1), {1: "BTN", 2: "SB", 0: "BB"})
        por_tamano = {  # en orden de juego desde el botón
            4: ["BTN", "SB", "BB", "UTG"],
            5: ["BTN", "SB", "BB", "UTG", "CO"],
            6: ["BTN", "SB", "BB", "UTG", "HJ", "CO"],
            7: ["BTN", "SB", "BB", "UTG", "LJ", "HJ", "CO"],
            8: ["BTN", "SB", "BB", "UTG", "UTG+1", "LJ", "HJ", "CO"],
            9: ["BTN", "SB", "BB", "UTG", "UTG+1", "UTG+2", "LJ", "HJ", "CO"],
            10: ["BTN", "SB", "BB", "UTG", "UTG+1", "UTG+2", "MP", "LJ", "HJ", "CO"],
        }
        for n, nombres in por_tamano.items():
            self.assertEqual(list(position_names(n, 0).values()), nombres, n)
            self.assertEqual(sorted(position_names(n, 3).values()), sorted(nombres), n)  # el botón en otro asiento
        todas = {p for n in range(2, 11) for p in position_names(n, 0).values()}
        self.assertLessEqual(todas, {"UTG", "UTG+1", "UTG+2", "MP", "LJ", "HJ", "CO", "BTN", "SB", "BB"})

    def test_cards_are_unique_and_complete(self):
        res = Game().play([Always(Action.CALL) for _ in range(9)], shuffled_deck(random.Random(3)))
        cards = [c for h in res.holes for c in h] + res.board
        self.assertEqual(len(cards), 23)
        self.assertEqual(len(set(cards)), 23)
        self.assertTrue(all(len(h) == 2 for h in res.holes))

    def test_rejects_bad_tables(self):
        with self.assertRaises(ValueError):
            Game().play([Always(Action.CALL)], shuffled_deck(random.Random(1)))
        with self.assertRaises(ValueError):
            Game().play([Always(Action.CALL)] * 10, shuffled_deck(random.Random(1)))
        with self.assertRaises(ValueError):
            Game().play([Always(Action.CALL)] * 2, [DECK[0]] * 52)

    def test_shuffle_is_uniform(self):
        rng, hits, n = random.Random(11), 0, 5200
        for _ in range(n):
            hits += (14, "s") in shuffled_deck(rng)[0:2]
        self.assertAlmostEqual(hits, n * 2 / 52, delta=45)  # ~3.3 desviaciones típicas


class BettingTest(unittest.TestCase):
    def test_blinds_and_walk(self):
        # todos se retiran hasta la ciega grande
        res = Game().play([Always(Action.FOLD), Always(Action.FOLD), Always(Action.FOLD)],
                          shuffled_deck(random.Random(2)), button=0)
        self.assertEqual(res.blinds, ((1, 5), (2, 10)))
        self.assertEqual(res.net, [0, -5, 5])  # la apuesta no igualada de la BB se devuelve

    def test_action_order(self):
        agents = [Always(Action.CALL) for _ in range(6)]
        res = Game().play(agents, shuffled_deck(random.Random(5)), button=0)
        order = lambda street: [seat for seat, st, *_ in res.log if st == street]
        self.assertEqual(order("preflop"), [3, 4, 5, 0, 1, 2])  # UTG primero; la BB cierra con su opción
        self.assertEqual(order("flop"), [1, 2, 3, 4, 5, 0])     # postflop empieza la SB
        self.assertEqual(agents[2].seen[0].to_call, 0)           # la BB puede pasar

    def test_min_raise_enforced(self):
        utg = Script((Action.RAISE, 12))
        game = Game()
        res = game.play([Always(Action.FOLD), Always(Action.FOLD), Always(Action.FOLD), utg],
                        shuffled_deck(random.Random(6)), button=0)
        self.assertEqual(utg.seen[0].min_raise, 20)
        self.assertEqual(res.log[0][2:4], (Action.RAISE, 20))

    def test_uncalled_all_in_is_refunded(self):
        res = Game().play([Always(Action.ALL_IN), Always(Action.FOLD), Always(Action.FOLD)],
                          shuffled_deck(random.Random(7)), button=0)
        self.assertEqual(res.net, [15, -5, -10])

    def test_short_all_in_does_not_reopen_action(self):
        p0 = Script((Action.RAISE, 100), (Action.RAISE, 500))
        res = Game().play([p0, Always(Action.FOLD), Always(Action.ALL_IN)],
                          shuffled_deck(random.Random(8)), button=0, stacks=[1000, 1000, 150])
        self.assertEqual(p0.seen[1].min_raise, p0.seen[1].to_call)  # ya no puede re-subir
        self.assertEqual(res.log[3][0], 0)
        self.assertEqual(res.log[3][2:4], (Action.CALL, 50))

    def test_side_pots(self):
        deck = deck_with("As Ah", "Kd Kc", "Qs Qh", BLANK_BOARD)
        res = Game().play([Always(Action.ALL_IN)] * 3, deck, button=0, stacks=[100, 300, 300])
        self.assertEqual([(a, sorted(e)) for a, e, _w in res.pots], [(300, [0, 1, 2]), (400, [1, 2])])
        self.assertEqual(res.net, [200, 100, -300])

    def test_split_pot_with_odd_chip(self):
        payout, _ = award([(25, [0, 2])], {0: (4, 9), 2: (4, 9)}, order=lambda s: (s - 1 - 1) % 3)
        self.assertEqual(payout, {2: 13, 0: 12})

    def test_split_pot_on_board(self):
        deck = deck_with("2c 3d", "2d 3c", "As Ks Qs Js Ts")
        res = Game().play([Always(Action.CALL), Always(Action.CHECK)], deck)
        self.assertEqual(res.net, [0, 0])

    def test_chips_are_conserved_in_random_multiway_hands(self):
        rng = random.Random(9)
        for i in range(400):
            n = rng.randint(2, 9)
            stacks = [rng.randint(15, 2000) for _ in range(n)]
            res = Game().play([Chaos(i * 10 + s) for s in range(n)], shuffled_deck(rng),
                              button=rng.randrange(n), rng=rng, stacks=stacks)
            self.assertEqual(sum(res.net), 0)
            self.assertAlmostEqual(sum(res.ev_net), 0, places=6)
            self.assertTrue(all(res.net[s] >= -stacks[s] for s in range(n)))
            self.assertGreaterEqual(sum(a for a, _e, _w in res.pots), sum(x for x in res.net if x > 0))


class StatsTest(unittest.TestCase):
    def test_vpip_pfr_threebet_bluff(self):
        deck = deck_with("As Kd", "7s 2h", "9c 9d", BLANK_BOARD)
        res = Game().play([Script((Action.RAISE, 30), (Action.FOLD, 0)), Script((Action.RAISE, 90)),
                           Always(Action.FOLD)], deck, button=0)
        book = StatsBook()
        book.add(res, ["a", "b", "c"])
        a, b, c = (book.summary(x) for x in "abc")
        self.assertEqual((a["vpip"], a["pfr"], a["3bet"]), (1, 1, 0))
        self.assertEqual((b["vpip"], b["pfr"], b["3bet"], b["faroles"]), (1, 1, 1, 1))  # 72o: farol
        self.assertEqual((c["vpip"], c["pfr"]), (0, 0))
        self.assertGreater(b["fichas"], 0)


class SessionTest(unittest.TestCase):
    def test_all_six_profiles_play_and_history_is_saved(self):
        conn = connect(":memory:")
        names = list(PROFILES_ES)
        agents = [ProfileBot(p, seed=i) for i, p in enumerate(names)]
        stats, history = run_session(agents, names, hands=150, seed=1, persistent=True, conn=conn, hero=0)
        self.assertEqual(len(history), 150)
        self.assertEqual(sum(stats.summary(n)["manos"] for n in names), 150 * 6)
        self.assertAlmostEqual(sum(stats.summary(n)["fichas"] for n in names), 0)
        row = conn.execute("SELECT COUNT(*), MAX(history) FROM hands").fetchone()
        self.assertEqual(row[0], 150)
        self.assertIn("Resultado", row[1])
        self.assertGreater(stats.summary("muy agresivo")["pfr"], stats.summary("conservador")["pfr"])
        self.assertIn("BTN", format_history(history[0], names))

    def test_engine_agent_adapts_to_opponents(self):
        hero = EngineAgent(iterations=40, adapt=True)
        run_session([hero, ProfileBot("tight", 1), ProfileBot("maniac", 2)], ["ia", "tight", "maniac"],
                    hands=60, seed=3)
        self.assertEqual(hero.model.profile(1), "tight")
        self.assertEqual(hero.model.profile(2), "aggressive")


if __name__ == "__main__":
    unittest.main()
