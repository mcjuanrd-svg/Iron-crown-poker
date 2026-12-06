"""Regalos entre jugadores: claves estables, solo visuales (no tocan fichas), límite de ritmo y bloqueos."""
import json
import re
import time
import unittest

from poker_ai.online import db, moderation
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
        return t.seats[t.seat_of(c.me["id"])].stack, c.get("/api/me").json().get("chips")

    def bot_seat(self, table):
        return next(i for i, s in enumerate(table.seats) if s and s.is_bot)

    def test_gift_is_visual_only_and_everyone_sees_it(self):
        a, b = self.seated(), self.seated()  # b puede estar aún en cola (mano en curso): ve la mesa igual
        reg = self.app.state.registry
        table = reg.table_of(a.me["id"])
        to = self.bot_seat(table)
        before = self.chips(a)
        reg.gift({**a.me, "ip_hash": None}, to, "goat")
        self.assertEqual(self.chips(a), before)  # ni la mesa ni la cuenta cambian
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


if __name__ == "__main__":
    unittest.main()
