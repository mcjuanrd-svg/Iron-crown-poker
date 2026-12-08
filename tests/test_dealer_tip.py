"""Propina al crupier: 10 fichas virtuales de la cartera, una vez por propina confirmada, nunca dos por un reintento."""
import os
import tempfile
import unittest

from poker_ai.online import db, ledger
from tests.test_economy import bal, new_db, new_user

try:
    from fastapi.testclient import TestClient

    from poker_ai.online.app import create_app
    from poker_ai.online.tables import Settings
    DEPS = True
except ImportError:
    DEPS = False


class TipLedgerTest(unittest.TestCase):
    def test_charges_once_per_request_and_needs_chips(self):
        path = new_db()
        uid = new_user(path)
        start = bal(path, uid)
        with db.transaction(path) as conn:
            self.assertTrue(ledger.tip_dealer(conn, uid, "propina-0001"))
            self.assertFalse(ledger.tip_dealer(conn, uid, "propina-0001"))  # doble clic / reintento: no cobra otra vez
        self.assertEqual(bal(path, uid), start - 10)
        with db.transaction(path) as conn:  # deja la cartera en 9: ya no llega
            ledger.post(conn, uid, -(start - 10 - 9), "buy_in")
        with self.assertRaises(ledger.InsufficientChips), db.transaction(path) as conn:
            ledger.tip_dealer(conn, uid, "propina-0002")
        self.assertEqual(bal(path, uid), 9)


@unittest.skipUnless(DEPS, "faltan las dependencias de la sala online (requirements-dev.txt)")
class TipApiTest(unittest.TestCase):
    def setUp(self):
        self.app = create_app(os.path.join(tempfile.mkdtemp(), "online.db"),
                              Settings(turn_seconds=0.05, bot_delay=0, hand_pause=0, max_timeouts=10_000),
                              allowed_hosts=["testserver"], accounts_per_connection_day=0)
        self.http = TestClient(self.app)
        self.http.__enter__()
        self.addCleanup(self.http.__exit__, None, None, None)
        self.http.headers.update({"Content-Type": "application/json"})
        self.assertEqual(self.http.post("/api/auth/guest", json={"age_confirmed": True}).status_code, 200)

    def test_only_seated_players_tip_and_a_retry_is_not_charged_twice(self):
        tip = lambda rid: self.http.post("/api/tables/tip", json={"request_id": rid})
        self.assertEqual(tip("propina-aaaa").status_code, 409)  # sin mesa no hay crupier
        self.assertEqual(self.http.post("/api/tables/cash-1/join", json={"buy_in": 1000}).status_code, 200)
        before = self.http.get("/api/me").json()["balance"]
        first = tip("propina-bbbb").json()
        self.assertEqual((first["balance"], first["tip"]), (before - 10, {"chips": 10, "charged": True}))
        again = tip("propina-bbbb").json()
        self.assertEqual((again["balance"], again["tip"]["charged"]), (before - 10, False))
        self.assertEqual(tip("propina-cccc").json()["balance"], before - 20)
        self.assertEqual(tip("x").status_code, 422)  # identificador inválido
