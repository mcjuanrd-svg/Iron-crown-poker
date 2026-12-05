"""Bots en la sala online: estrategias aprobadas, registro de decisiones, variante y privacidad.

Requiere requirements-dev.txt (se omite si no está instalado):  .venv\\Scripts\\python -m unittest tests.test_online_bots
"""
import json
import os
import tempfile
import time
import unittest

from poker_ai import memory
from poker_ai.strategy import RuleBook

try:
    from poker_ai.bots import BotConfigError
    from poker_ai.online import accounts, botadmin, db, strategies
    from poker_ai.online.app import create_app
    from poker_ai.online.tables import Registry, Settings
    DEPS = True
except ImportError:
    DEPS = False

FAST = dict(turn_seconds=0.05, bot_delay=0, hand_pause=0, sitgo_fill_seconds=0.05, max_timeouts=10_000)


def guest(path):
    with db.transaction(path) as conn:
        uid = accounts.create_guest(conn)
    return {"id": uid, "display_name": f"Invitado {uid}", "username": None, "is_guest": True}


def play_hands(registry, user, catalog_id, buy_in, hands):
    """Una persona que nunca actúa (el servidor pasa/se retira por ella) hasta jugar `hands` manos."""
    table = registry.join_cash(user, catalog_id, buy_in)
    for _ in range(600):
        if table.hand_no > hands:
            break
        time.sleep(0.02)
    registry.leave(user)
    for _ in range(600):
        if registry.table_of(user["id"]) is None:
            return table
        time.sleep(0.02)
    raise AssertionError("no se levantó")


@unittest.skipUnless(DEPS, "faltan las dependencias de la sala online (requirements-dev.txt)")
class OnlineBotsTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.online = os.path.join(self.dir, "online.db")
        self.trainer = os.path.join(self.dir, "poker.db")
        db.init(self.online)

    def test_decisions_and_results_are_logged_and_explained(self):
        reg = Registry(self.online, Settings(**FAST))
        table = play_hands(reg, guest(self.online), "cash-4", 2000, hands=3)  # nivel III: el Cerebro
        with db.connect(self.online) as conn:
            decisions = conn.execute("SELECT * FROM bot_decisions").fetchall()
            per_hand = conn.execute(
                "SELECT h.id, COALESCE((SELECT SUM(net) FROM bot_results WHERE hand_id = h.id), 0)"
                " + COALESCE((SELECT SUM(net) FROM hand_players WHERE hand_id = h.id), 0) FROM hands h").fetchall()
        self.assertTrue(decisions)
        self.assertEqual({d["bot_id"] for d in decisions}, {"engine"})
        info = json.loads(decisions[0]["info"])
        self.assertIn("explanation", info)
        self.assertIn("equity", info)
        self.assertTrue(all(total == 0 for _hid, total in per_hand))  # personas + bots = 0 en cada mano
        report = botadmin.bot_report(self.online)
        self.assertGreaterEqual(report["engine"]["hands"], 3)
        self.assertTrue(report["engine"]["recent"][0]["explanation"])
        self.assertEqual(table.variant, "holdem")

    def test_omaha_table_only_uses_omaha_capable_bots(self):
        reg = Registry(self.online, Settings(**FAST))
        table = play_hands(reg, guest(self.online), "omaha-3", 5000, hands=2)
        with db.connect(self.online) as conn:
            ids = {r[0] for r in conn.execute("SELECT DISTINCT bot_id FROM bot_results")}
            variants = {r[0] for r in conn.execute("SELECT DISTINCT variant FROM hands")}
            replays = [json.loads(r[0]) for r in conn.execute("SELECT replay FROM hands")]
        self.assertEqual(variants, {"omaha"})
        self.assertTrue(all(len(h) in (0, 4) for r in replays for h in r["holes"]))
        self.assertTrue(ids)
        self.assertTrue(all(reg.roster[i]["kind"] == "profile" for i in ids))
        self.assertEqual(table.variant, "omaha")

    def test_holdem_only_bot_on_omaha_table_fails_at_startup(self):
        cfg = os.path.join(self.dir, "bots.json")
        with open(cfg, "w") as f:
            json.dump({"tables": {"omaha-1": ["engine"]}}, f)
        with self.assertRaises(BotConfigError):
            Registry(self.online, Settings(**FAST), cfg)

    def test_approved_rules_are_a_frozen_snapshot_of_selected_rules(self):
        with memory.connect(self.trainer) as conn:
            book = RuleBook(conn)
            book.set_policy("priority")
            shared = book.teach("Con cartas fuertes juega agresivo").rule
            private = book.teach("Siempre ve all-in").rule  # instrucción que NO se aprueba
        self.assertEqual(strategies.approve_rules(self.trainer, self.online, "agresivo-v1", "Agresivo v1",
                                                  [shared.id]), 1)
        with memory.connect(self.trainer) as conn:
            RuleBook(conn).update(shared.id, priority=9)  # el entrenador cambia su regla después
        rulesets, _ = strategies.load_approved(self.online)
        snapshot = rulesets["agresivo-v1"]
        self.assertEqual([r.id for r in snapshot], [shared.id])
        self.assertEqual(snapshot[0].priority, 5)  # la copia aprobada no cambia
        self.assertNotIn(private.id, [r.id for r in snapshot])
        with self.assertRaises(BotConfigError):
            strategies.approve_rules(self.trainer, self.online, "x", "x", [999])

        cfg = os.path.join(self.dir, "bots.json")
        with open(cfg, "w") as f:
            json.dump({"roster": {"cerebro_agresivo": {"label": "Cerebro agresivo", "kind": "engine",
                                                       "ruleset": "agresivo-v1"}},
                       "tables": {"cash-6": ["cerebro_agresivo"]}}, f)
        reg = Registry(self.online, Settings(**FAST), cfg)
        import random
        loaded = reg.make_bot("cerebro_agresivo", "holdem", random.Random(1)).rules
        self.assertEqual([r.id for r in loaded], [shared.id])  # el bot carga exactamente la copia aprobada
        self.assertEqual(reg.make_bot("engine", "holdem", random.Random(1)).rules, [])  # sin aprobar: sin reglas
        play_hands(reg, guest(self.online), "cash-6", 4000, hands=4)
        with db.connect(self.online) as conn:
            applied = {rid for (info,) in conn.execute("SELECT info FROM bot_decisions WHERE bot_id = 'cerebro_agresivo'")
                       for rid in json.loads(info).get("rules_applied", [])}
        self.assertLessEqual(applied, {shared.id})  # solo reglas aprobadas; nunca la privada

    def test_unknown_ruleset_fails_at_startup(self):
        cfg = os.path.join(self.dir, "bots.json")
        with open(cfg, "w") as f:
            json.dump({"roster": {"c": {"label": "C", "kind": "engine", "ruleset": "no-aprobado"}},
                       "tables": {"cash-1": ["c"]}}, f)
        with self.assertRaises(BotConfigError):
            Registry(self.online, Settings(**FAST), cfg)

    def test_players_never_see_bot_internals_or_other_users_data(self):
        app = create_app(self.online, Settings(**FAST))
        paths = [getattr(r, "path", "") for r in app.routes]
        self.assertFalse([p for p in paths if "bot" in p or "ruleset" in p or "trainer" in p or "rules" in p])
        reg = app.state.registry
        a, b = guest(self.online), guest(self.online)
        table = reg.join_cash(a, "cash-2", 1000)
        for _ in range(300):
            if table.hand_no >= 2:
                break
            time.sleep(0.02)
        view = json.dumps(table.view(a["id"]))
        for secret in ("explanation", "equity", "rules_applied", "info", "strength"):
            self.assertNotIn(secret, view)
        other = table.view(b["id"])  # alguien que no está sentado no ve cartas de nadie
        self.assertIsNone(other["my_seat"])
        self.assertIsNone(other["hand_meter"])  # el medidor de mano es solo de quien juega la mano
        self.assertTrue(all(p["hole"] is None for p in other["players"])
                        or (other["result"] and other["result"]["showdown"]))
        reg.leave(a)
        for _ in range(300):
            if reg.table_of(a["id"]) is None:
                break
            time.sleep(0.02)
        with db.connect(self.online) as conn:
            mine_a = conn.execute("SELECT COUNT(*) FROM hand_players WHERE user_id = ?", (a["id"],)).fetchone()[0]
            mine_b = conn.execute("SELECT COUNT(*) FROM hand_players WHERE user_id = ?", (b["id"],)).fetchone()[0]
        self.assertGreater(mine_a, 0)
        self.assertEqual(mine_b, 0)


if __name__ == "__main__":
    unittest.main()
