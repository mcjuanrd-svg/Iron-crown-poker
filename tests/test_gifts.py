"""Regalos entre jugadores: claves estables, solo visuales (no tocan fichas), límite de ritmo y bloqueos."""
import json
import re
import time
import unittest

from poker_ai.online import db, ledger, moderation
from tests.test_reactions import DEPS, SALA, ReactionsApiTest


class GiftKeysTest(unittest.TestCase):
    def test_server_and_client_share_the_same_keys(self):
        js = (SALA / "regalos.js").read_text(encoding="utf-8")
        self.assertEqual(tuple(re.findall(r'key: "(\w+)"', js)), moderation.GIFTS)
        i18n = (SALA / "i18n.js").read_text(encoding="utf-8")
        for idioma in ("es: {", "en: {"):
            bloque = i18n[i18n.index(idioma):]
            for key in moderation.GIFTS:
                self.assertIn(f'"regalo.{key}"', bloque[:bloque.index("\n  },")], f"{idioma} {key}")


@unittest.skipUnless(DEPS, "faltan las dependencias de la sala online (requirements-dev.txt)")
class GiftsApiTest(unittest.TestCase):
    setUp, tearDown, seated, ws, recv = (ReactionsApiTest.setUp, ReactionsApiTest.tearDown, ReactionsApiTest.seated,
                                         ReactionsApiTest.ws, ReactionsApiTest.recv)

    def chips(self, c):
        reg = self.app.state.registry
        t = reg.table_of(c.me["id"])
        return t.seats[t.seat_of(c.me["id"])].stack, c.get("/api/me").json()["balance"]

    def bot_seat(self, table):
        return next(i for i, s in enumerate(table.seats) if s and s.is_bot)

    def test_gift_is_visual_only_and_everyone_sees_it(self):
        a, b = self.seated(), self.seated()  # b puede estar aún en cola (mano en curso): ve la mesa igual
        reg = self.app.state.registry
        table = reg.table_of(a.me["id"])
        to = self.bot_seat(table)
        before = self.chips(a)
        reg.gift({**a.me, "ip_hash": None}, to, "goat")
        # cuesta GIFT_PRICE de la cartera; las fichas en juego no cambian
        self.assertEqual(self.chips(a), (before[0], before[1] - ledger.GIFT_PRICE))
        for c in (a, b):
            g = reg.view_for(table, c.me["id"])["gifts"][-1]
            self.assertEqual((g["key"], g["from_seat"], g["to_seat"]), ("goat", table.seat_of(a.me["id"]), to))
            self.assertNotIn("user_id", g)
        with db.connect(self.path) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM audit_log WHERE event = 'gift.sent'").fetchone()[0], 1)

    def test_bots_can_receive_but_not_self_empty_or_unknown(self):
        a = self.seated()
        reg = self.app.state.registry
        table = reg.table_of(a.me["id"])
        me = table.seat_of(a.me["id"])
        bot = self.bot_seat(table)
        reg.gift({**a.me, "ip_hash": None}, bot, "tomato")
        for seat, key in ((me, "egg"), (bot, "<script>"), (99, "egg")):
            with self.assertRaises(Exception):
                reg.gift({**a.me, "ip_hash": None}, seat, key)
        self.assertEqual(len(table.gifts), 1)

    def test_blocked_sender_gifts_are_hidden(self):
        a, b = self.seated(), self.seated()
        reg = self.app.state.registry
        with db.transaction(self.path) as conn:
            moderation.block(conn, b.me["id"], a.me["id"])
        table = reg.table_of(a.me["id"])
        reg.gift({**a.me, "ip_hash": None}, self.bot_seat(table), "kisses")
        self.assertEqual(reg.view_for(table, b.me["id"])["gifts"], [])
        self.assertEqual(len(reg.view_for(table, a.me["id"])["gifts"]), 1)

    def test_rate_limit_three_gifts_per_ten_seconds(self):
        c = self.seated()
        table = self.app.state.registry.table_of(c.me["id"])
        bot = self.bot_seat(table)
        with self.ws(c) as ws:
            for _ in range(4):
                ws.send(json.dumps({"type": "gift", "key": "beer", "to_seat": bot}))
            err = self.recv(ws, lambda m: m.get("type") == "error")
        self.assertIn("Demasiadas", err["error"])
        time.sleep(0.3)
        self.assertEqual(len(table.gifts), 3)

    def test_each_gift_costs_ten_chips_and_needs_them(self):
        a = self.seated()
        reg = self.app.state.registry
        table = reg.table_of(a.me["id"])
        bot = self.bot_seat(table)
        wallet = a.get("/api/me").json()["balance"]
        reg.gift({**a.me, "ip_hash": None}, bot, "beer")
        reg.gift({**a.me, "ip_hash": None}, bot, "axe")
        self.assertEqual(a.get("/api/me").json()["balance"], wallet - 2 * ledger.GIFT_PRICE)
        with db.transaction(self.path) as conn:  # cartera casi vacía: no se envía ni se cobra
            ledger.post(conn, a.me["id"], -(ledger.balance(conn, a.me["id"]) - ledger.GIFT_PRICE + 1), "cosmetic")
        with self.assertRaises(Exception) as err:
            reg.gift({**a.me, "ip_hash": None}, bot, "egg")
        self.assertIn("10 fichas", str(err.exception))
        self.assertEqual(a.get("/api/me").json()["balance"], ledger.GIFT_PRICE - 1)
        self.assertEqual(len(table.gifts), 2)
        js = (SALA / "regalos.js").read_text(encoding="utf-8")
        self.assertIn(f"const REGALO_PRECIO = {ledger.GIFT_PRICE};", js)

    def test_repeated_clicks_charge_and_deliver_once(self):
        """TEST C: el mismo envío (mismo request_id) repetido: un solo cobro y un solo regalo."""
        a = self.seated()
        table = self.app.state.registry.table_of(a.me["id"])
        bot = self.bot_seat(table)
        wallet = a.get("/api/me").json()["balance"]
        with self.ws(a) as ws:
            for _ in range(3):
                ws.send(json.dumps({"type": "gift", "key": "milk", "to_seat": bot, "request_id": "pedido-leche-1"}))
            sent = [self.recv(ws, lambda m: m.get("type") == "gift_sent") for _ in range(3)]
        self.assertEqual([m["charged"] for m in sent], [True, False, False])
        self.assertEqual({m["balance"] for m in sent}, {wallet - ledger.GIFT_PRICE})  # TEST A: exactamente 10 menos
        self.assertEqual(a.get("/api/me").json()["balance"], wallet - ledger.GIFT_PRICE)
        self.assertEqual([g["key"] for g in table.gifts], ["milk"])
        with db.connect(self.path) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM audit_log WHERE event = 'gift.sent'").fetchone()[0], 1)

    def test_insufficient_wallet_rejects_over_websocket_without_charging(self):
        """TEST B: sin fichas en la cartera: error claro, nada cobrado y nada entregado."""
        a = self.seated()
        table = self.app.state.registry.table_of(a.me["id"])
        with db.transaction(self.path) as conn:
            ledger.post(conn, a.me["id"], -(ledger.balance(conn, a.me["id"]) - 5), "cosmetic")
        with self.ws(a) as ws:
            ws.send(json.dumps({"type": "gift", "key": "milk", "to_seat": self.bot_seat(table), "request_id": "pedido-leche-2"}))
            err = self.recv(ws, lambda m: m.get("type") == "error")
        self.assertIn("Necesitas 10 fichas", err["error"])
        self.assertIn("tienes 5", err["error"])
        self.assertEqual(a.get("/api/me").json()["balance"], 5)
        self.assertEqual(table.gifts, [])

    def test_gift_stays_in_front_of_the_avatar_for_three_hands(self):
        a, b = self.seated(), self.seated()
        reg = self.app.state.registry
        table = reg.table_of(a.me["id"])
        bot = self.bot_seat(table)
        with table.cond:  # la mesa no avanza mientras se comprueba: todo con el mismo contador de manos
            reg.gift({**a.me, "ip_hash": None}, bot, "beer")
            for left in (3, 2, 1):
                for c in (a, b):  # todos ven lo mismo y lo que queda
                    shown = reg.view_for(table, c.me["id"])["gifts_shown"]
                    self.assertEqual([(g["seat"], g["key"], g["hands_left"]) for g in shown], [(bot, "beer", left)])
                table._hand_done()
            self.assertEqual(reg.view_for(table, a.me["id"])["gifts_shown"], [])  # tras la tercera mano, fuera
            self.assertEqual(table.gift_shown, {})

    def test_new_gift_replaces_the_one_shown_and_leaving_hides_it(self):
        a, b = self.seated(), self.seated()
        reg = self.app.state.registry
        table = reg.table_of(a.me["id"])
        bot = self.bot_seat(table)
        with table.cond:
            reg.gift({**a.me, "ip_hash": None}, bot, "egg")
            table._hand_done()
            reg.gift({**a.me, "ip_hash": None}, bot, "goat")  # el nuevo sustituye al anterior y empieza de cero
            shown = reg.view_for(table, b.me["id"])["gifts_shown"]
            self.assertEqual([(g["key"], g["hands_left"]) for g in shown], [("goat", 3)])
            table.seats[bot] = None  # quien lo tenía deja el asiento: el regalo ya no se ve
            self.assertEqual(reg.view_for(table, b.me["id"])["gifts_shown"], [])

    def test_gift_to_a_human_opponent(self):
        a, b = self.seated(), self.seated()
        reg = self.app.state.registry
        table = reg.table_of(a.me["id"])
        reg.settings.turn_seconds = 0.3  # a no juega: su turno pasa enseguida y b se sienta al acabar la mano
        try:
            for _ in range(300):
                if table.seat_of(b.me["id"]) is not None:
                    break
                time.sleep(0.1)
        finally:
            reg.settings.turn_seconds = 10
        to = table.seat_of(b.me["id"])
        self.assertIsNotNone(to)
        with self.ws(a) as ws:
            ws.send(json.dumps({"type": "gift", "key": "tomato", "to_seat": to}))
            seen = self.recv(ws, lambda m: any(g.get("seat") == to for g in (m.get("table") or m).get("gifts_shown", [])))
        g = next(g for g in (seen.get("table") or seen)["gifts_shown"] if g["seat"] == to)
        self.assertEqual((g["key"], g["from_name"]), ("tomato", a.me["display_name"]))

if __name__ == "__main__":
    unittest.main()
