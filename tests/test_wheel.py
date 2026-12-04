"""Rueda de premios: sorteo seguro en el servidor, espera de 4 h atómica, reintentos idempotentes y libro."""
import collections
import datetime as dt
import random
import threading
import unittest
from unittest import mock

from poker_ai.online import db, ledger, wheel
from tests.test_economy import bal, new_db, new_user

UTC = dt.timezone.utc
T0 = dt.datetime(2026, 12, 4, 10, 0, tzinfo=UTC)


class PrizeTableTest(unittest.TestCase):
    def test_bounds_and_documented_weights(self):
        chips = [c for c, _ in wheel.PRIZES]
        self.assertEqual((min(chips), max(chips)), (100, 1_000_000))
        self.assertEqual(wheel.TOTAL_WEIGHT, 1_000_000)
        weights = [w for _, w in wheel.PRIZES]
        self.assertEqual(weights, sorted(weights, reverse=True))        # cuanto mayor el premio, más raro
        self.assertEqual(dict(wheel.PRIZES)[1_000_000] / wheel.TOTAL_WEIGHT, 1e-5)  # 1 de cada 100.000
        self.assertGreaterEqual(sum(w for c, w in wheel.PRIZES if c <= 1_000) / wheel.TOTAL_WEIGHT, 0.9)
        for c, w in wheel.PRIZES:  # la tabla del docstring es la que manda el código
            self.assertIn(f"{c:,}".replace(",", ".").rjust(10) + f"{w:,}".replace(",", ".").rjust(10), wheel.__doc__)
        self.assertEqual(sorted(wheel.SEGMENTS), sorted(chips))

    def test_draw_uses_a_cryptographic_source_by_default(self):
        import secrets
        self.assertIsInstance(wheel._rng, secrets.SystemRandom)

    def test_draw_covers_every_prize_at_the_weight_edges(self):
        edges, acc = [], 0
        for chips, w in wheel.PRIZES:  # primer y último valor de cada tramo
            edges += [(acc, chips), (acc + w - 1, chips)]
            acc += w
        for r, chips in edges:
            self.assertEqual(wheel.draw(mock.Mock(randrange=lambda n, r=r: r)), chips)

    def test_draw_distribution_follows_the_table(self):
        rng = random.Random(1)
        n = 200_000
        counts = collections.Counter(wheel.draw(rng) for _ in range(n))
        self.assertTrue(set(counts) <= set(wheel.SEGMENTS))
        for chips, w in wheel.PRIZES[:6]:  # los frecuentes, con un margen holgado
            self.assertAlmostEqual(counts[chips] / n, w / wheel.TOTAL_WEIGHT, delta=0.005)


class SpinTest(unittest.TestCase):
    def setUp(self):
        self.path = new_db()
        self.uid = new_user(self.path)

    def spin(self, request_id, now=T0, uid=None, rng=None):
        with db.transaction(self.path) as conn:
            return wheel.spin(conn, uid or self.uid, request_id, now=now, **({"rng": rng} if rng else {}))

    def test_spin_awards_and_segment_matches_the_prize(self):
        r = self.spin("tirada-0001")
        self.assertTrue(r["credited"])
        self.assertEqual(wheel.SEGMENTS[r["segment"]], r["chips"])   # la casilla que se anima es el premio dado
        self.assertTrue(100 <= r["chips"] <= 1_000_000)
        self.assertEqual(bal(self.path, self.uid), ledger.WELCOME_BONUS + r["chips"])
        self.assertEqual((r["available"], r["next_at"]), (False, "2026-12-04T14:00:00+00:00"))

    def test_every_prize_lands_on_its_own_segment(self):
        for i, (chips, _) in enumerate(wheel.PRIZES):
            uid = new_user(self.path)
            r = self.spin(f"tirada-{i:04d}", uid=uid, rng=mock.Mock(randrange=lambda n, c=chips: sum(
                w for p, w in wheel.PRIZES[:[p for p, _ in wheel.PRIZES].index(c)])))
            self.assertEqual((r["chips"], wheel.SEGMENTS[r["segment"]]), (chips, chips))

    def test_retry_with_same_request_is_idempotent(self):
        first = self.spin("tirada-0001")
        for later in (T0 + dt.timedelta(seconds=2), T0 + dt.timedelta(hours=5)):  # aunque ya tocara otra
            again = self.spin("tirada-0001", now=later)
            self.assertEqual((again["segment"], again["chips"], again["credited"], again["replay"]),
                             (first["segment"], first["chips"], False, True))
        self.assertEqual(bal(self.path, self.uid), ledger.WELCOME_BONUS + first["chips"])

    def test_cooldown_of_four_hours(self):
        self.spin("tirada-0001")
        with self.assertRaises(wheel.Cooldown) as ctx:
            self.spin("tirada-0002", now=T0 + dt.timedelta(hours=3, minutes=59, seconds=59))
        self.assertEqual(ctx.exception.next_at, "2026-12-04T14:00:00+00:00")
        self.assertTrue(self.spin("tirada-0003", now=T0 + dt.timedelta(hours=4))["credited"])
        with db.connect(self.path) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM wheel_spins").fetchone()[0], 2)

    def test_concurrent_spins_award_only_once(self):
        results, cooldowns, errors = [], [], []

        def go(i):
            try:
                results.append(self.spin(f"carrera-{i:04d}"))
            except wheel.Cooldown:
                cooldowns.append(i)
            except Exception as exc:  # noqa: BLE001
                errors.append(exc)
        threads = [threading.Thread(target=go, args=(i,)) for i in range(10)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(errors, [])
        self.assertEqual((len(results), len(cooldowns)), (1, 9))
        self.assertEqual(bal(self.path, self.uid), ledger.WELCOME_BONUS + results[0]["chips"])

    def test_concurrent_retries_of_the_same_request_credit_once(self):
        results = []
        threads = [threading.Thread(target=lambda: results.append(self.spin("misma-tirada"))) for _ in range(6)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(sum(r["credited"] for r in results), 1)
        self.assertEqual(len({(r["segment"], r["chips"]) for r in results}), 1)

    def test_bad_request_ids_are_rejected(self):
        for bad in ("", "corto", "x" * 65, "con espacios 123", "<script>12", None, 12345678):
            with self.assertRaises(wheel.WheelError):
                self.spin(bad)

    def test_ledger_records(self):
        r1 = self.spin("tirada-0001")
        r2 = self.spin("tirada-0002", now=T0 + dt.timedelta(hours=4))
        self.spin("tirada-0002", now=T0 + dt.timedelta(hours=4, seconds=1))  # reintento: nada nuevo
        with db.connect(self.path) as conn:
            rows = conn.execute("SELECT amount, kind, ref, idem_key FROM ledger WHERE kind = 'wheel' ORDER BY id").fetchall()
            spins = conn.execute("SELECT id, chips FROM wheel_spins ORDER BY id").fetchall()
            check = ledger.audit(conn)
            events = conn.execute("SELECT COUNT(*) FROM audit_log WHERE event = 'wallet.wheel'").fetchone()[0]
            label = ledger.history(conn, self.uid)[0]["label"]
        self.assertEqual([r["amount"] for r in rows], [r1["chips"], r2["chips"]])
        self.assertEqual([r["idem_key"] for r in rows], [f"wheel:{s['id']}" for s in spins])
        self.assertEqual([r["ref"] for r in rows], [f"rueda #{s['id']}" for s in spins])
        self.assertTrue(check["ok"])
        self.assertEqual(check["by_kind"]["wheel"], r1["chips"] + r2["chips"])
        self.assertEqual(events, 2)
        self.assertEqual(label, "Rueda de premios (fichas virtuales)")

    def test_each_account_has_its_own_cooldown(self):
        other = new_user(self.path)
        self.spin("tirada-0001")
        self.assertTrue(self.spin("tirada-0001", uid=other)["credited"])  # mismo id, otra cuenta: otra tirada


if __name__ == "__main__":
    unittest.main()
