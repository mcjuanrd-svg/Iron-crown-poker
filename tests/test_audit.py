"""Auditoría (fase 7): reglas, matemática, persistencia, reproducibilidad, estadísticas, seguridad.

POKER_FULL_AUDIT=1 activa además la verificación exhaustiva de las 2.598.960 manos de 5 cartas (~25 s).
"""
import http.client
import itertools
import json
import os
import random
import sqlite3
import tempfile
import threading
import time
import unittest
from collections import Counter

from poker_ai import analysis as A
from poker_ai import learning as L
from poker_ai.agents import EngineAgent, ProfileBot, QAgent
from poker_ai.engine import Action, Game, shuffled_deck
from poker_ai.memory import connect
from poker_ai.simulator import run_session
from poker_ai.strategy import RuleBook, interpret
from poker_ai.web.server import App, serve


# ---------------------------------------------------------------- 1. reglas de Texas Hold'em

class HandEvaluatorAudit(unittest.TestCase):
    @unittest.skipUnless(os.environ.get("POKER_FULL_AUDIT"), "exhaustiva: POKER_FULL_AUDIT=1")
    def test_all_five_card_hands(self):
        expected = {8: 40, 7: 624, 6: 3744, 5: 5108, 4: 10200, 3: 54912, 2: 123552, 1: 1098240, 0: 1302540}
        ranks = [A.hand_rank(list(h)) for h in itertools.combinations(A.DECK, 5)]
        self.assertEqual(Counter(r[0] for r in ranks), expected)
        self.assertEqual(len(set(ranks)), 7462)  # clases de equivalencia de póker

    def test_seven_cards_match_brute_force(self):
        rng = random.Random(1)
        for _ in range(3000):
            seven = rng.sample(A.DECK, 7)
            best = max(A.hand_rank(list(c)) for c in itertools.combinations(seven, 5))
            self.assertEqual(A.hand_rank(seven), best)


class Recorder:
    """Envuelve un agente y guarda cada observación para validar la legalidad de lo que hizo."""

    def __init__(self, seed, seen):
        self.rng, self.seen = random.Random(seed), seen

    def act(self, obs):
        self.seen.append(obs)
        return self.rng.choice(list(Action)), self.rng.randint(0, obs.stack)

    def end_hand(self, result, seat):
        pass


class BettingRulesAudit(unittest.TestCase):
    def test_every_action_is_legal(self):
        rng = random.Random(21)
        for i in range(300):
            n = rng.randint(2, 9)
            seen = []
            stacks = [rng.randint(5, 1500) for _ in range(n)]
            res = Game().play([Recorder(i * 10 + s, seen) for s in range(n)], shuffled_deck(rng),
                              button=rng.randrange(n), rng=rng, stacks=stacks)
            self.assertEqual(len(seen), len(res.log))
            folded, streets = set(), ["preflop", "flop", "turn", "river"]
            last_street = 0
            for obs, (seat, street, action, chips, to_call) in zip(seen, res.log):
                self.assertEqual(obs.seat, seat)
                self.assertNotIn(seat, folded, "un jugador retirado volvió a actuar")
                self.assertGreater(obs.stack, 0, "actuó un jugador sin fichas")
                self.assertGreaterEqual(streets.index(street), last_street, "las calles no van en orden")
                last_street = streets.index(street)
                self.assertLessEqual(chips, obs.stack)
                if action == Action.FOLD:
                    folded.add(seat)
                    self.assertGreater(to_call, 0, "fold sin apuesta que pagar")
                elif action == Action.CHECK:
                    self.assertEqual(to_call, 0)
                elif chips > to_call:  # subida: al menos el mínimo, salvo all-in
                    self.assertTrue(chips >= obs.min_raise or chips == obs.stack,
                                    f"subida ilegal {chips} < mínimo {obs.min_raise}")
            self.assertEqual(sum(res.net), 0)


# ---------------------------------------------------------------- 2. matemática

class MathAudit(unittest.TestCase):
    def test_exact_river_equity_by_enumeration(self):
        # con el turn conocido, la equity exacta es la fracción de rivers que ganan
        hero, vill, board = A.parse_cards("Ah 9h"), A.parse_cards("Kd Qc"), A.parse_cards("Kh 5h 2c 7s")
        rest = [c for c in A.DECK if c not in hero + vill + board]
        wins = sum(A.hand_rank(hero + board + [c]) > A.hand_rank(vill + board + [c]) for c in rest)
        from poker_ai.engine import heads_up_equity
        self.assertAlmostEqual(heads_up_equity(hero, vill, board, random.Random(1)), wins / len(rest))
        self.assertEqual(wins, 12)  # 9 corazones + 3 ases

    def test_ev_identities(self):
        for eq in (0.1, 0.33, 0.5, 0.9):
            po = A.pot_odds(50, 100)
            self.assertEqual(A.ev_call(eq, 100, 50) > 0, eq > po)  # pagar es +EV si equity > pot odds


# ---------------------------------------------------------------- 3 y 4. instrucciones y persistencia

class PersistenceAudit(unittest.TestCase):
    def test_everything_survives_a_restart(self):
        path = os.path.join(tempfile.mkdtemp(), "poker.db")
        app = App(path)
        app.teach({}, {"text": "Cuando tenga una pareja de ases quiero que juegues agresivamente."})
        app.analyze({}, {"hole": "As Ah", "pot": 30, "to_call": 20, "stack": 1000, "iterations": 200})
        app.simulate({}, {"players": 3, "hands": 10, "iterations": 30})
        app.jobs.wait(120)
        app.train({}, {"hands": 200, "deals": 3})
        app.jobs.wait(300)
        before = app.overview({}, {})

        restarted = App(path)  # nuevo proceso lógico: nada en memoria, todo desde disco
        after = restarted.overview({}, {})
        for key in ("rules_active", "instructions", "analyzed", "decisions", "simulated_hands",
                    "training_hands", "q_states", "proposals_pending"):
            self.assertEqual(before[key], after[key], key)
        self.assertEqual(after["training_hands"], 200)
        self.assertTrue(restarted.q_path.exists())
        # la regla enseñada se aplica tras reiniciar
        d = restarted.analyze({}, {"hole": "As Ah", "pot": 30, "to_call": 20, "stack": 1000, "iterations": 200})
        self.assertEqual([r["id"] for r in d["rules_applied"]], [1])

    def test_old_database_is_upgraded(self):
        path = os.path.join(tempfile.mkdtemp(), "old.db")
        c = sqlite3.connect(path)
        c.execute("CREATE TABLE hands (id INTEGER PRIMARY KEY, mode TEXT NOT NULL, hole_cards TEXT NOT NULL,"
                  " board TEXT NOT NULL DEFAULT '', position TEXT, result_chips INTEGER,"
                  " played_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)")
        c.execute("INSERT INTO hands (mode, hole_cards) VALUES ('analysis', 'A♠ A♥')")
        c.commit()
        c.close()
        hands = App(path).memory({"mode": ["analysis"]}, {})["hands"]
        self.assertEqual(len(hands), 1)  # el dato antiguo sigue ahí

    def test_memory_only_db_is_rejected_by_panel(self):
        with self.assertRaises(ValueError):
            App(":memory:")


# ---------------------------------------------------------------- 5 y 6. aprendizaje y reproducibilidad

class ReproducibilityAudit(unittest.TestCase):
    def session(self, seed):
        agents = [EngineAgent(iterations=40, adapt=True)] + [ProfileBot(p, seed=i) for i, p in
                                                               enumerate(["impredecible", "farolero", "muy agresivo"])]
        _stats, hist = run_session(agents, ["ia", "a", "b", "c"], hands=40, seed=seed, persistent=True)
        return [(r.net, [(s, st, a.value, c) for s, st, a, c, _ in r.log]) for r in hist]

    def test_same_seed_same_session(self):
        self.assertEqual(self.session(7), self.session(7))
        self.assertNotEqual(self.session(7), self.session(8))

    def test_same_seed_same_learning(self):
        a, b = QAgent(seed=3), QAgent(seed=3)
        L.train(a, hands=1500, seed=5)
        L.train(b, hands=1500, seed=5)
        self.assertEqual(dict(a.table.q), dict(b.table.q))
        c1 = L.compare(EngineAgent(iterations=40), a, opponents=("loose",), deals=15, seed=2)
        c2 = L.compare(EngineAgent(iterations=40), b, opponents=("loose",), deals=15, seed=2)
        self.assertEqual(c1, c2)

    def test_recommendation_needs_interval_above_zero(self):
        doubtful = L.Comparison(100, 0, 1, 1.05, -0.1, 2.2, 0.959)
        clear = L.Comparison(100, 0, 3, 3.0, 0.5, 5.5, 0.99)
        self.assertTrue(L._recommendation(doubtful).startswith("Prometedora"))
        self.assertTrue(L._recommendation(clear).startswith("Aceptar"))


# ---------------------------------------------------------------- 7. estadísticas

class StatsAudit(unittest.TestCase):
    def test_breakdowns_add_up(self):
        names = ["a", "b", "c", "d"]
        stats, hist = run_session([ProfileBot(p, i) for i, p in enumerate(["tight", "maniac", "bluffer", "passive"])],
                                  names, hands=300, seed=4)
        for i, n in enumerate(names):
            p = stats.players[n]
            total = sum(r.net[i] for r in hist)
            self.assertAlmostEqual(p.chips, total)
            self.assertAlmostEqual(sum(c for _h, c in p.by_position.values()), total)
            self.assertAlmostEqual(sum(c for _h, c in p.by_hand.values()), total)
            self.assertEqual(sum(h for h, _c in p.by_position.values()), 300)
            self.assertAlmostEqual(stats.summary(n)["bb100"], total / 10 / 300 * 100)
            self.assertLessEqual(p.pfr, p.vpip)  # quien sube preflop también pone dinero voluntario
            self.assertLessEqual(p.threebet, p.threebet_opp)


# ---------------------------------------------------------------- 3 (parser) y 9. errores encontrados

class ParserAudit(unittest.TestCase):
    def test_rival_actions_are_not_orders(self):
        c, a, _k, _q = interpret("Si el rival pasa en el river, apuesta")
        self.assertEqual(a, {"force": "bet"})  # antes: CHECK (tomaba el "pasa" del rival)
        self.assertEqual(interpret("Siempre sube, cuando estés en el botón")[:2],
                         ({"positions": ["BTN"]}, {"force": "raise"}))

    def test_position_phrases_do_not_leak_into_late_position(self):
        early = ["UTG", "UTG+1", "UTG+2", "MP"]
        self.assertEqual(interpret("Si estoy en posición inicial, ser más conservador.")[0], {"positions": early})
        self.assertEqual(interpret("Si estoy en posición temprana, sé prudente")[0], {"positions": early})
        self.assertEqual(interpret("Si estoy en posición media, sé prudente")[0], {"positions": ["MP", "LJ", "HJ"]})
        self.assertEqual(interpret("Si estoy en el hijack, sube")[0], {"positions": ["HJ"]})
        self.assertEqual(interpret("Si estoy en LJ, sube")[0], {"positions": ["LJ"]})
        self.assertEqual(interpret("Cuando juegue en posición, sé agresivo")[0], {"positions": ["CO", "BTN"]})


class CrashAudit(unittest.TestCase):
    def test_engine_agent_full_ring_random_stacks(self):
        rng = random.Random(9)
        for k in range(3):
            n = rng.randint(6, 9)
            agents = [EngineAgent(iterations=30, adapt=True)] + [ProfileBot(p, k * 10 + i) for i, p in
                                                                   zip(range(n - 1), itertools.cycle(
                                                                       ["impredecible", "muy agresivo", "farolero", "pasivo"]))]
            game = Game(stack=rng.randint(30, 3000))
            stats, hist = run_session(agents, [f"p{i}" for i in range(n)], hands=40, seed=k, game=game, persistent=True)
            self.assertTrue(all(sum(r.net) == 0 for r in hist))


# ---------------------------------------------------------------- 8 y seguridad: servidor real

class ServerAudit(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app, cls.server = serve(os.path.join(tempfile.mkdtemp(), "poker.db"), port=0)
        cls.port = cls.server.server_address[1]
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def req(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=120)
        h = {"Content-Type": "application/json"} if body is not None else {}
        h.update(headers or {})
        conn.request(method, path, body=body, headers=h)
        res = conn.getresponse()
        data = res.read()
        conn.close()
        return res.status, data

    def test_dns_rebinding_blocked(self):
        self.assertEqual(self.req("GET", "/api/overview", headers={"Host": "evil.example:8000"})[0], 403)

    def test_csrf_blocked(self):
        body = json.dumps({"text": "Siempre retírate"})
        self.assertEqual(self.req("POST", "/api/teach", body, {"Origin": "http://evil.example"})[0], 403)
        self.assertEqual(self.req("POST", "/api/teach", body, {"Content-Type": "text/plain"})[0], 415)
        ok = self.req("POST", "/api/teach", body, {"Origin": f"http://127.0.0.1:{self.port}"})
        self.assertEqual(ok[0], 200)

    def test_limits(self):
        # el servidor responde 413 sin leer el cuerpo; según el sistema el cliente ve el 413 o un reset
        try:
            self.assertEqual(self.req("POST", "/api/teach", "x" * 1_000_001)[0], 413)
        except ConnectionError:
            pass
        self.assertEqual(self.req("GET", "/api/overview")[0], 200)  # el servidor sigue vivo
        self.assertEqual(self.req("GET", "/api/memory?limit=-1")[0], 400)
        self.assertEqual(self.req("GET", "/%2e%2e/server.py")[0], 404)
        self.assertEqual(self.req("POST", "/api/analyze", "[1, 2]")[0], 400)

    def test_writes_during_simulation_do_not_block(self):
        status, _ = self.req("POST", "/api/simulate", json.dumps({"players": 6, "hands": 300, "iterations": 60}))
        self.assertEqual(status, 200)
        time.sleep(0.5)
        t = time.time()
        status, _ = self.req("POST", "/api/teach", json.dumps({"text": "Con cartas fuertes juega agresivo"}))
        self.assertEqual(status, 200)
        self.assertLess(time.time() - t, 2.0)
        self.app.jobs.wait(300)


if __name__ == "__main__":
    unittest.main()
