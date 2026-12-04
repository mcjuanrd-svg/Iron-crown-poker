"""Bono diario de 5.000 fichas virtuales: una vez por cuenta y día UTC, decidido por el servidor e idempotente."""
import datetime as dt
import threading
import unittest

from poker_ai.online import db, economy, ledger
from tests.test_economy import bal, new_db, new_user

UTC = dt.timezone.utc


def at(*args, tz=UTC):
    return dt.datetime(*args, tzinfo=tz)


class DailyBonusTest(unittest.TestCase):
    def setUp(self):
        self.path = new_db()
        self.uid = new_user(self.path)

    def claim(self, now, uid=None):
        with db.transaction(self.path) as conn:
            return ledger.claim_daily_at(conn, uid or self.uid, now)

    def test_amount_is_5000_virtual_chips(self):
        self.assertEqual(ledger.DAILY_BONUS, 5_000)
        self.assertIn("5.000", " ".join(economy.FREE_CHIPS_RULES))
        self.assertIn("200 fichas, puedes", " ".join(economy.FREE_CHIPS_RULES))  # las comas del texto, intactas

    def test_claim_once_and_retry_returns_the_same_state(self):
        now = at(2026, 12, 4, 15, 30)
        first = self.claim(now)
        self.assertEqual((first["credited"], first["amount"]), (True, 5_000))
        self.assertEqual(first["daily_next_at"], "2026-12-05T00:00:00+00:00")
        self.assertFalse(first["daily_available"])
        for _ in range(3):  # doble clic, red que reintenta, otra pestaña…
            again = self.claim(now + dt.timedelta(minutes=5))
            self.assertEqual((again["credited"], again["amount"]), (False, 0))
            self.assertEqual(again["daily_next_at"], first["daily_next_at"])
        self.assertEqual(bal(self.path, self.uid), ledger.WELCOME_BONUS + 5_000)

    def test_concurrent_claims_credit_once(self):
        now = at(2026, 12, 4, 9)
        results, errors = [], []

        def go():
            try:
                results.append(self.claim(now)["credited"])
            except Exception as exc:  # noqa: BLE001 - la prueba quiere ver cualquier fallo
                errors.append(exc)
        threads = [threading.Thread(target=go) for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(errors, [])
        self.assertEqual(sorted(results), [False] * 7 + [True])
        self.assertEqual(bal(self.path, self.uid), ledger.WELCOME_BONUS + 5_000)

    def test_date_boundary_is_midnight_utc(self):
        self.assertTrue(self.claim(at(2026, 12, 4, 23, 59, 59))["credited"])
        self.assertFalse(self.claim(at(2026, 12, 4, 23, 59, 59, 999999))["credited"])
        # 01:00 en UTC+2 sigue siendo el 4 en UTC: no cuenta como día nuevo aunque el reloj local diga 5
        self.assertFalse(self.claim(at(2026, 12, 5, 1, 0, tz=dt.timezone(dt.timedelta(hours=2))))["credited"])
        self.assertTrue(self.claim(at(2026, 12, 5, 0, 0, 0))["credited"])          # medianoche UTC: nuevo día
        self.assertTrue(self.claim(at(2027, 1, 1, 0, 0, 1))["credited"])           # cambio de año
        self.assertEqual(ledger.next_reset(at(2026, 12, 31, 12)), at(2027, 1, 1))
        self.assertEqual(ledger.next_reset(at(2028, 2, 28, 23)), at(2028, 2, 29))  # año bisiesto

    def test_status_shows_next_time_only_after_claiming(self):
        now = at(2026, 12, 4, 10)
        with db.connect(self.path) as conn:
            before = ledger.daily_status(conn, self.uid, now)
        self.assertTrue(before["daily_available"])
        self.assertEqual(before["daily_next_at"], before["server_now"])
        self.claim(now)
        with db.connect(self.path) as conn:
            after = ledger.daily_status(conn, self.uid, now)
        self.assertEqual((after["daily_available"], after["daily_next_at"]), (False, "2026-12-05T00:00:00+00:00"))

    def test_each_account_has_its_own_bonus(self):
        other = new_user(self.path)
        now = at(2026, 12, 4, 10)
        self.assertTrue(self.claim(now)["credited"])
        self.assertTrue(self.claim(now, other)["credited"])
        self.assertEqual(bal(self.path, other), ledger.WELCOME_BONUS + 5_000)

    def test_ledger_consistency(self):
        days = [at(2026, 12, d, 12) for d in (1, 2, 2, 3, 5)]
        for now in days:
            self.claim(now)
        with db.connect(self.path) as conn:
            rows = conn.execute("SELECT amount, kind, ref, idem_key FROM ledger WHERE user_id = ? AND kind = 'daily_bonus'"
                                " ORDER BY id", (self.uid,)).fetchall()
            check = ledger.audit(conn)
            history = ledger.history(conn, self.uid)
        self.assertEqual([r["idem_key"] for r in rows], ["daily:2026-12-01", "daily:2026-12-02", "daily:2026-12-03",
                                                          "daily:2026-12-05"])
        self.assertTrue(all(r["amount"] == 5_000 and "bono diario" in r["ref"] for r in rows))
        self.assertTrue(check["ok"])
        self.assertEqual(check["by_kind"]["daily_bonus"], 4 * 5_000)
        self.assertEqual(bal(self.path, self.uid), ledger.WELCOME_BONUS + 4 * 5_000)  # saldo == suma del libro
        self.assertEqual(history[0]["label"], "Bono diario (fichas virtuales)")

    def test_ledger_rows_are_never_edited(self):
        self.claim(at(2026, 12, 4, 10))
        with db.connect(self.path) as conn:
            before = [tuple(r) for r in conn.execute("SELECT * FROM ledger ORDER BY id")]
        self.claim(at(2026, 12, 4, 11))  # reintento: no toca nada
        with db.connect(self.path) as conn:
            self.assertEqual([tuple(r) for r in conn.execute("SELECT * FROM ledger ORDER BY id")], before)


if __name__ == "__main__":
    unittest.main()
