"""Economía: libro contable, fichas gratis, cosméticos, pagos (desactivados por defecto), reembolsos y aislamiento."""
import json
import os
import tempfile
import threading
import unittest
from unittest import mock

from poker_ai.online import accounts, db, economy, ledger, payments

SECRET = "whsec_prueba_local"


def new_db():
    path = os.path.join(tempfile.mkdtemp(), "online.db")
    db.init(path)
    return path


def new_user(path):
    with db.transaction(path) as conn:
        return accounts.create_guest(conn)


def bal(path, uid):
    with db.connect(path) as conn:
        return ledger.balance(conn, uid)


class FakeStripe:
    """Proveedor falso: crea "sesiones" sin red. Nunca ve datos de tarjeta (tampoco el real)."""

    def __init__(self):
        self.sessions = []

    def create_session(self, order, success_url, cancel_url):
        sid = f"cs_test_{len(self.sessions) + 1}"
        self.sessions.append((sid, order))
        return {"id": sid, "url": f"https://pago.example/{sid}"}


def completed(event_id, session_id, order_id, amount, currency="eur", paid=True):
    return {"id": event_id, "type": "checkout.session.completed", "data": {"object": {
        "id": session_id, "metadata": {"order_id": order_id}, "payment_status": "paid" if paid else "unpaid",
        "amount_total": amount, "currency": currency, "payment_intent": f"pi_{session_id}"}}}


class LedgerTest(unittest.TestCase):
    def setUp(self):
        self.path = new_db()
        self.uid = new_user(self.path)

    def test_free_chips_rules(self):
        self.assertEqual(bal(self.path, self.uid), ledger.WELCOME_BONUS)
        with db.transaction(self.path) as conn:
            self.assertTrue(ledger.claim_daily(conn, self.uid, "2026-12-01"))
            self.assertFalse(ledger.claim_daily(conn, self.uid, "2026-12-01"))   # una vez al día
            self.assertTrue(ledger.claim_daily(conn, self.uid, "2026-12-02"))
            with self.assertRaises(ValueError):
                ledger.claim_rescue(conn, self.uid, "2026-12-02")                # con saldo no hay rescate
            ledger.post(conn, self.uid, -(ledger.balance(conn, self.uid) - 50), "buy_in", idem_key="b1")
            self.assertTrue(ledger.claim_rescue(conn, self.uid, "2026-12-02"))
            ledger.post(conn, self.uid, -ledger.RESCUE_BONUS, "buy_in", idem_key="b2")  # vuelve a bajar de 200
            self.assertFalse(ledger.claim_rescue(conn, self.uid, "2026-12-02"))           # pero ya lo usó hoy
            self.assertTrue(ledger.claim_rescue(conn, self.uid, "2026-12-03"))
        self.assertEqual(bal(self.path, self.uid), 50 + ledger.RESCUE_BONUS)

    def test_no_overdraft_and_unknown_kinds(self):
        with db.transaction(self.path) as conn:
            with self.assertRaises(ledger.InsufficientChips):
                ledger.post(conn, self.uid, -(ledger.WELCOME_BONUS + 1), "buy_in")
            with self.assertRaises(ValueError):
                ledger.post(conn, self.uid, 5, "regalo_a_otro_usuario")  # no existen transferencias
            with self.assertRaises(ValueError):
                ledger.post(conn, self.uid, 0, "buy_in")
        self.assertEqual(bal(self.path, self.uid), ledger.WELCOME_BONUS)

    def test_audit_detects_unexplained_negative_balance(self):
        with db.connect(self.path) as conn:
            self.assertTrue(ledger.audit(conn)["ok"])
            # simulamos una corrupción saltándose post(): el auditor debe encontrarla
            conn.execute("INSERT INTO ledger (user_id, amount, kind) VALUES (?, ?, 'buy_in')", (self.uid, -99_999))
            self.assertFalse(ledger.audit(conn)["ok"])


class CosmeticsTest(unittest.TestCase):
    def setUp(self):
        self.path = new_db()
        self.a, self.b = new_user(self.path), new_user(self.path)

    def test_buy_once_equip_and_defaults(self):
        price = economy.CATALOG["avatar-tinta"]["price"]
        with db.transaction(self.path) as conn:
            self.assertEqual(economy.equipped(conn, self.a), economy.DEFAULTS)
            self.assertTrue(economy.buy_cosmetic(conn, self.a, "avatar-tinta"))
            self.assertFalse(economy.buy_cosmetic(conn, self.a, "avatar-tinta"))  # repetir no cobra
            economy.equip(conn, self.a, "avatar", "avatar-tinta")
            with self.assertRaises(economy.StoreError):
                economy.equip(conn, self.a, "theme", "avatar-tinta")              # hueco equivocado
            with self.assertRaises(economy.StoreError):
                economy.equip(conn, self.a, "outfit", "atuendo-tinta")            # no lo tiene
            with self.assertRaises(economy.StoreError):
                economy.buy_cosmetic(conn, self.a, "no-existe")
        self.assertEqual(bal(self.path, self.a), ledger.WELCOME_BONUS - price)
        with db.connect(self.path) as conn:
            self.assertEqual(economy.equipped(conn, self.a)["avatar"], "avatar-tinta")
            # aislamiento: la compra y el equipamiento de A no tocan a B
            self.assertEqual(economy.equipped(conn, self.b), economy.DEFAULTS)
            self.assertNotIn("avatar-tinta", economy.owned(conn, self.b))
        self.assertEqual(bal(self.path, self.b), ledger.WELCOME_BONUS)

    def test_insufficient_chips_leaves_no_trace(self):
        with self.assertRaises(ledger.InsufficientChips):
            with db.transaction(self.path) as conn:
                economy.buy_cosmetic(conn, self.a, "dorso-vertice")  # 50.000 > 10.000
        with db.connect(self.path) as conn:
            self.assertNotIn("dorso-vertice", economy.owned(conn, self.a))
        self.assertEqual(bal(self.path, self.a), ledger.WELCOME_BONUS)

    def test_concurrent_purchases_never_overdraw(self):
        items = [i for i, it in economy.CATALOG.items() if 0 < it["price"] <= 10_000] * 3  # repetidos a propósito
        errors = []

        def buy(item):
            try:
                with db.transaction(self.path) as conn:
                    economy.buy_cosmetic(conn, self.a, item)
            except ledger.InsufficientChips:
                pass
            except Exception as exc:  # cualquier otro error es un fallo
                errors.append(exc)

        threads = [threading.Thread(target=buy, args=(i,)) for i in items]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(errors, [])
        with db.connect(self.path) as conn:
            owned = economy.owned(conn, self.a) - {i for i, it in economy.CATALOG.items() if it["price"] == 0}
            spent = sum(economy.CATALOG[i]["price"] for i in owned)
            self.assertEqual(ledger.balance(conn, self.a), ledger.WELCOME_BONUS - spent)  # cada cosa cobrada una vez
            self.assertGreaterEqual(ledger.balance(conn, self.a), 0)
            self.assertTrue(ledger.audit(conn)["ok"])


class PaymentsTest(unittest.TestCase):
    def setUp(self):
        self.path = new_db()
        self.a, self.b = new_user(self.path), new_user(self.path)
        self.provider = FakeStripe()

    def test_disabled_by_default(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("POKER_PAYMENTS_ENABLED", None)
            self.assertFalse(payments.enabled())
            with self.assertRaises(payments.PaymentError):
                payments.start_checkout(self.path, self.a, "bolsa", self.provider, "ok", "ko")
        self.assertEqual(self.provider.sessions, [])

    def checkout(self, user, pack="cofre"):
        with mock.patch.dict(os.environ, {"POKER_PAYMENTS_ENABLED": "1"}):
            return payments.start_checkout(self.path, user, pack, self.provider, "ok", "ko")

    def test_signed_webhook_fulfills_once(self):
        order = self.checkout(self.a)
        sid = self.provider.sessions[-1][0]
        event = completed("evt_1", sid, order["order_id"], 499)
        body = json.dumps(event).encode()
        verified = payments.verify_signature(body, payments.sign(body, SECRET), SECRET)
        self.assertEqual(payments.handle_event(self.path, verified), "fulfilled")
        self.assertEqual(payments.handle_event(self.path, verified), "duplicate")                   # mismo evento
        self.assertEqual(payments.handle_event(self.path, {**verified, "id": "evt_2"}), "duplicate")  # otro aviso, mismo pago
        self.assertEqual(bal(self.path, self.a), ledger.WELCOME_BONUS + 55_000)
        self.assertEqual(bal(self.path, self.b), ledger.WELCOME_BONUS)  # el pago de A no toca a B
        with db.connect(self.path) as conn:
            row = conn.execute("SELECT * FROM orders").fetchone()
            self.assertEqual(row["status"], "paid")
            self.assertNotIn("card", " ".join(r[1] for r in conn.execute("PRAGMA table_info(orders)")))

    def test_bad_signature_old_event_and_mismatch_are_rejected(self):
        order = self.checkout(self.a)
        sid = self.provider.sessions[-1][0]
        body = json.dumps(completed("evt_x", sid, order["order_id"], 499)).encode()
        with self.assertRaises(payments.PaymentError):
            payments.verify_signature(body, payments.sign(body, "otro_secreto"), SECRET)
        with self.assertRaises(payments.PaymentError):
            payments.verify_signature(body, payments.sign(body, SECRET, timestamp=1_000_000), SECRET)
        with self.assertRaises(payments.PaymentError):
            payments.verify_signature(body, "basura", SECRET)
        self.assertEqual(payments.handle_event(self.path, completed("evt_a", sid, order["order_id"], 1)), "rejected")
        self.assertEqual(payments.handle_event(self.path, completed("evt_b", sid, order["order_id"], 499, "usd")), "rejected")
        self.assertEqual(payments.handle_event(self.path, completed("evt_c", sid, order["order_id"], 499, paid=False)), "rejected")
        self.assertEqual(payments.handle_event(self.path, completed("evt_d", "cs_desconocido", order["order_id"], 499)), "rejected")
        self.assertEqual(bal(self.path, self.a), ledger.WELCOME_BONUS)  # nada se acreditó

    def test_refund_claws_back_even_if_spent(self):
        order = self.checkout(self.a, "bolsa")
        sid = self.provider.sessions[-1][0]
        payments.handle_event(self.path, completed("evt_1", sid, order["order_id"], 99))
        with db.transaction(self.path) as conn:  # se gasta casi todo
            ledger.post(conn, self.a, -(ledger.balance(conn, self.a) - 100), "buy_in", idem_key="b")
        refund = {"id": "evt_r1", "type": "charge.refunded", "data": {"object": {"payment_intent": f"pi_{sid}"}}}
        self.assertEqual(payments.handle_event(self.path, refund), "refunded")
        self.assertEqual(payments.handle_event(self.path, {**refund, "id": "evt_r2"}), "ignored")  # no se retira dos veces
        self.assertEqual(bal(self.path, self.a), 100 - 10_000)
        with db.transaction(self.path) as conn:
            with self.assertRaises(ledger.InsufficientChips):
                economy.buy_cosmetic(conn, self.a, "avatar-tinta")  # con saldo negativo no se gasta
        with db.connect(self.path) as conn:
            audit = ledger.audit(conn)
        self.assertTrue(audit["ok"])  # el saldo negativo está explicado por el reembolso
        self.assertEqual([n["user_id"] for n in audit["negative_balances"]], [self.a])

    def test_monthly_spending_limit(self):
        for i in range(5):  # 5 x 19,99 € = 99,95 € <= 100 €
            order = self.checkout(self.a, "tesoro")
            payments.handle_event(self.path, completed(f"evt_{i}", self.provider.sessions[-1][0], order["order_id"], 1999))
        with self.assertRaises(payments.PaymentError):
            self.checkout(self.a, "bolsa")
        self.checkout(self.b, "bolsa")  # el límite es por cuenta


if __name__ == "__main__":
    unittest.main()
