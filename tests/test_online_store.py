"""Tienda por HTTP: pagos desactivados, peticiones duplicadas, aislamiento y cosméticos en la mesa.

Requiere requirements-dev.txt (se omite si no está instalado).
"""
import json
import os
import tempfile
import time
import unittest
from unittest import mock

try:
    from fastapi.testclient import TestClient

    from poker_ai.online import ledger, payments
    from poker_ai.online.app import create_app
    from poker_ai.online.tables import Settings
    DEPS = True
except ImportError:
    DEPS = False


@unittest.skipUnless(DEPS, "faltan las dependencias de la sala online (requirements-dev.txt)")
class StoreApiTest(unittest.TestCase):
    def setUp(self):
        os.environ.pop("POKER_PAYMENTS_ENABLED", None)
        self.app = create_app(os.path.join(tempfile.mkdtemp(), "online.db"),
                              Settings(turn_seconds=0.05, bot_delay=0, hand_pause=0, max_timeouts=10_000),
                              allowed_hosts=["testserver"], accounts_per_connection_day=0)
        self.http = TestClient(self.app)
        self.http.__enter__()

    def tearDown(self):
        self.http.__exit__(None, None, None)

    def user(self):
        c = TestClient(self.app)
        c.headers.update({"Content-Type": "application/json"})
        self.assertEqual(c.post("/api/auth/guest", json={"age_confirmed": True}).status_code, 200)
        return c

    def test_payments_disabled_by_default(self):
        c = self.user()
        store = c.get("/api/store").json()
        self.assertFalse(store["payments_enabled"])
        self.assertTrue(store["payments_note"])
        self.assertEqual(c.post("/api/store/checkout", json={"pack_id": "bolsa"}).status_code, 403)
        body = json.dumps({"id": "evt", "type": "checkout.session.completed", "data": {"object": {}}}).encode()
        r = c.post("/api/payments/webhook", content=body, headers={"stripe-signature": payments.sign(body, "x")})
        self.assertEqual(r.status_code, 404)
        self.assertEqual(c.get("/api/me").json()["balance"], ledger.WELCOME_BONUS)

    def test_duplicate_requests_charge_once(self):
        c = self.user()
        price = 5_000
        codes = [c.post("/api/store/cosmetics/avatar-espejo/buy", json={}).status_code for _ in range(4)]
        self.assertEqual(codes, [200] * 4)
        self.assertEqual(c.get("/api/me").json()["balance"], ledger.WELCOME_BONUS - price)
        entries = [e for e in c.get("/api/wallet").json()["entries"] if e["kind"] == "cosmetic"]
        self.assertEqual(len(entries), 1)
        self.assertEqual(c.post("/api/store/equip", json={"slot": "avatar", "item_id": "avatar-espejo"}).status_code, 200)
        self.assertEqual(c.get("/api/me").json()["equipped"]["avatar"], "avatar-espejo")

    def test_account_isolation(self):
        a, b = self.user(), self.user()
        a.post("/api/store/cosmetics/avatar-tinta/buy", json={})
        self.assertEqual(b.post("/api/store/equip", json={"slot": "avatar", "item_id": "avatar-tinta"}).status_code, 400)
        self.assertFalse(next(i for i in b.get("/api/store").json()["items"] if i["id"] == "avatar-tinta")["owned"])
        self.assertEqual(b.get("/api/me").json()["balance"], ledger.WELCOME_BONUS)
        self.assertTrue(all(e["kind"] == "welcome" for e in b.get("/api/wallet").json()["entries"]))  # solo lo suyo
        anon = TestClient(self.app)
        self.assertEqual(anon.get("/api/store").status_code, 401)
        self.assertEqual(anon.get("/api/wallet").status_code, 401)

    def test_cosmetics_visible_at_table_and_rescue_rules(self):
        a = self.user()
        uid = a.get("/api/me").json()["id"]
        from poker_ai.online import db
        with db.transaction(self.app.state.registry.db_path) as conn:  # como si hubiera comprado un paquete
            ledger.post(conn, uid, 10_000, "purchase", idem_key="test-pack")
        for path, body in (("/api/store/cosmetics/avatar-insomnio/buy", {}), ("/api/store/cosmetics/atuendo-insomnio/buy", {}),
                           ("/api/store/equip", {"slot": "avatar", "item_id": "avatar-insomnio"}),
                           ("/api/store/equip", {"slot": "outfit", "item_id": "atuendo-insomnio"})):
            self.assertEqual(a.post(path, json=body).status_code, 200, path)
        self.assertEqual(a.post("/api/store/cosmetics/fieltro-tinta/buy", json={}).status_code, 400)  # 20.000: no le llega
        self.assertEqual(a.post("/api/tables/cash-1/join", json={"buy_in": 1000}).status_code, 200)
        for _ in range(100):
            view = a.get("/api/tables/current").json()
            if view["my_seat"] is not None:
                break
            time.sleep(0.02)
        me = view["players"][view["my_seat"]]
        self.assertEqual(me["cosmetics"], {"avatar": "avatar-insomnio", "outfit": "atuendo-insomnio", "character": None})
        self.assertTrue(all(p["cosmetics"] is None for p in view["players"] if p["bot"]))  # los bots no visten de persona
        self.assertEqual(a.post("/api/wallet/rescue", json={}).status_code, 400)  # sentado no hay rescate
        self.assertEqual(a.post("/api/tables/leave", json={}).status_code, 200)


if __name__ == "__main__":
    unittest.main()
