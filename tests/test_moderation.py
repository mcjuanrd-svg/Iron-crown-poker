"""Lanzamiento controlado: migraciones, chat, bloqueos, denuncias, sanciones, límites, auditoría y copias.

Las pruebas HTTP requieren requirements-dev.txt (se omiten si no está instalado).
"""
import os
import sqlite3
import tempfile
import unittest

from poker_ai.online import accounts, audit, db, ledger, moderation, ops

try:
    from fastapi.testclient import TestClient

    from poker_ai.online.app import create_app
    from poker_ai.online.tables import Settings
    DEPS = True
except ImportError:
    DEPS = False

FAST = dict(turn_seconds=60, bot_delay=0, hand_pause=0, max_timeouts=10_000)


def fresh_db():
    path = os.path.join(tempfile.mkdtemp(), "online.db")
    db.init(path)
    return path


class MigrationTest(unittest.TestCase):
    def test_old_database_is_migrated_and_keeps_data(self):
        path = os.path.join(tempfile.mkdtemp(), "old.db")
        with db.connect(path) as conn:          # base de la versión 0: solo el esquema inicial
            conn.executescript(db.SCHEMA)
            conn.execute("INSERT INTO users (display_name, is_guest, age_confirmed_at) VALUES ('Ana', 1, 'x')")
        db.init(path)
        db.init(path)                           # idempotente
        with db.connect(path) as conn:
            self.assertEqual(conn.execute("PRAGMA user_version").fetchone()[0], db.SCHEMA_VERSION)
            self.assertEqual(conn.execute("SELECT display_name FROM users").fetchone()[0], "Ana")
            cols = {r[1] for r in conn.execute("PRAGMA table_info(users)")}
            self.assertTrue({"banned_until", "chat_muted_until", "created_ip_hash"} <= cols)


class ChatFilterTest(unittest.TestCase):
    def test_links_rejected_insults_masked_length_limited(self):
        bl = moderation.DEFAULT_BLOCKLIST
        self.assertEqual(moderation.clean_chat("buena mano", bl), ("buena mano", None))
        self.assertIsNotNone(moderation.clean_chat("mira www.ejemplo.com", bl)[1])
        self.assertIsNotNone(moderation.clean_chat("entra en ejemplo.com/x", bl)[1])
        self.assertEqual(moderation.clean_chat("eres idiota", bl)[0], "eres ******")
        self.assertEqual(moderation.clean_chat("eres IDIOTA", bl)[0], "eres ******")
        self.assertIsNotNone(moderation.clean_chat("a" * (moderation.MAX_CHAT + 1), bl)[1])
        self.assertIsNotNone(moderation.clean_chat(" \x00 ", bl)[1])


class ModerationDbTest(unittest.TestCase):
    def setUp(self):
        self.path = fresh_db()
        with db.transaction(self.path) as conn:
            self.a = accounts.create_guest(conn)
            self.b = accounts.create_guest(conn)

    def test_reports_validate_target_and_message(self):
        with db.transaction(self.path) as conn:
            mid = conn.execute("INSERT INTO chat_messages (table_id, user_id, text) VALUES ('t', ?, 'hola')", (self.b,)).lastrowid
            with self.assertRaises(moderation.ModerationError):
                moderation.report(conn, self.a, self.a, "chat")
            with self.assertRaises(moderation.ModerationError):
                moderation.report(conn, self.a, self.b, "inventado")
            with self.assertRaises(moderation.ModerationError):
                moderation.report(conn, self.b, self.a, "chat", message_id=mid)  # el mensaje no es de a
            rid = moderation.report(conn, self.a, self.b, "chat", message_id=mid)
            self.assertEqual([r["id"] for r in moderation.open_reports(conn)], [rid])
            moderation.resolve(conn, rid, "resolved", "aviso enviado")
            self.assertEqual(moderation.open_reports(conn), [])
            events = [r["event"] for r in conn.execute("SELECT event FROM audit_log")]
        self.assertIn("report.created", events)
        self.assertIn("mod.report_resolved", events)

    def test_suspend_closes_sessions_and_mute_expires(self):
        with db.transaction(self.path) as conn:
            accounts.new_session(conn, self.a)
            moderation.suspend(conn, self.a, 1, "spam")
            moderation.mute(conn, self.b, 1, "insultos")
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM sessions WHERE user_id = ?", (self.a,)).fetchone()[0], 0)
            self.assertTrue(moderation.sanctions(conn, self.a)["banned"])
            self.assertTrue(moderation.sanctions(conn, self.b)["muted"])
            moderation.unsuspend(conn, self.a)
            conn.execute("UPDATE users SET chat_muted_until = '2000-01-01' WHERE id = ?", (self.b,))
            self.assertFalse(moderation.sanctions(conn, self.a)["banned"])
            self.assertFalse(moderation.sanctions(conn, self.b)["muted"])

    def test_chip_flows_flags_one_way_transfers(self):
        with db.transaction(self.path) as conn:
            for i in range(6):  # a pierde siempre contra b
                hid = conn.execute("INSERT INTO hands (table_id, hand_no, variant, mode, history, replay) VALUES ('t', ?, 'holdem', 'cash', '[]', '{}')",
                                   (i,)).lastrowid
                conn.execute("INSERT INTO hand_players (hand_id, user_id, seat, net) VALUES (?, ?, 0, -500)", (hid, self.a))
                conn.execute("INSERT INTO hand_players (hand_id, user_id, seat, net) VALUES (?, ?, 1, 500)", (hid, self.b))
            flags = moderation.chip_flows(conn)
        self.assertEqual([(f["from_user"], f["to_user"]) for f in flags], [(self.a, self.b)])

    def test_account_cap_per_connection(self):
        with db.transaction(self.path) as conn:
            for _ in range(2):
                accounts.create_guest(conn, ip_hash="h1", per_day=2)
            with self.assertRaises(accounts.AuthError):
                accounts.create_guest(conn, ip_hash="h1", per_day=2)
            accounts.create_guest(conn, ip_hash="h2", per_day=2)  # otra conexión sí puede

    def test_bot_names_are_reserved(self):
        with db.transaction(self.path) as conn:
            for name in ("Bot1", "bot_rey", "BOTX", "IA_pro"):
                with self.assertRaises(accounts.AuthError):
                    accounts.register(conn, name, "una-clave-larga")
            accounts.register(conn, "Roberto", "una-clave-larga")  # empieza por "Ro", no por "Bot"

    def test_ip_is_never_stored_in_clear(self):
        d = tempfile.mkdtemp()
        h = audit.ip_hash("203.0.113.7", d)
        self.assertNotIn("203.0.113.7", h)
        self.assertEqual(h, audit.ip_hash("203.0.113.7", d))
        self.assertNotEqual(h, audit.ip_hash("203.0.113.8", d))


class OpsTest(unittest.TestCase):
    def test_backup_verify_status_and_rotation(self):
        path = fresh_db()
        with db.transaction(path) as conn:
            accounts.create_guest(conn)
        dest = os.path.join(tempfile.mkdtemp(), "backups")
        for _ in range(3):
            target = ops.backup(path, dest, keep=2)
        self.assertEqual(len(os.listdir(dest)), 2)
        result = ops.verify(target)
        self.assertTrue(result["ok"], result)
        self.assertEqual(result["users"], 1)
        st = ops.status(path)
        self.assertTrue(st["ledger_ok"])
        self.assertEqual(st["chips_in_wallets"], ledger.WELCOME_BONUS)

    def test_verify_detects_broken_ledger(self):
        path = fresh_db()
        with db.transaction(path) as conn:
            uid = accounts.create_guest(conn)
        conn = sqlite3.connect(path)  # saldo negativo escrito a mano: el libro ya no cuadra
        conn.execute("INSERT INTO ledger (user_id, amount, kind) VALUES (?, ?, 'buy_in')", (uid, -ledger.WELCOME_BONUS - 1))
        conn.commit()
        conn.close()
        self.assertFalse(ops.verify(path)["ok"])


@unittest.skipUnless(DEPS, "faltan las dependencias de la sala online (requirements-dev.txt)")
class ApiModerationTest(unittest.TestCase):
    def make(self, **kw):
        self.path = os.path.join(tempfile.mkdtemp(), "online.db")
        settings = Settings(**{**FAST, **kw.pop("settings", {})})
        self.app = create_app(self.path, settings, allowed_hosts=["testserver"], **kw)
        self.http = TestClient(self.app)
        self.http.__enter__()
        for lim in self.app.state.limiters:
            lim.hits.clear()

    def tearDown(self):
        for t in list(self.app.state.registry.tables.values()):
            t.close() if hasattr(t, "close") else None
        self.http.__exit__(None, None, None)

    def guest(self):
        c = TestClient(self.app)
        c.headers.update({"Content-Type": "application/json"})
        r = c.post("/api/auth/guest", json={"age_confirmed": True})
        c.status = r.status_code
        c.me = r.json() if r.status_code == 200 else None
        return c

    def events(self):
        with db.connect(self.path) as conn:
            return [r["event"] for r in conn.execute("SELECT event FROM audit_log ORDER BY id")]

    def test_account_cap_returns_429_and_is_logged(self):
        self.make(accounts_per_connection_day=2)
        self.assertEqual([self.guest().status for _ in range(3)], [200, 200, 429])
        self.assertIn("auth.guest_refused", self.events())

    def test_ban_blocks_api_and_login(self):
        self.make(accounts_per_connection_day=0)
        c = TestClient(self.app)
        c.headers.update({"Content-Type": "application/json"})
        creds = {"username": "maria_r", "password": "una-clave-larga"}
        self.assertEqual(c.post("/api/auth/register", json={**creds, "age_confirmed": True}).status_code, 200)
        uid = c.get("/api/me").json()["id"]
        with db.transaction(self.path) as conn:
            moderation.suspend(conn, uid, 2, "trampas")
        self.assertEqual(c.get("/api/me").status_code, 401)           # sesión cerrada
        r = c.post("/api/auth/login", json=creds)
        self.assertEqual(r.status_code, 403)
        self.assertIn("trampas", r.json()["error"])
        ev = self.events()
        self.assertIn("auth.register", ev)
        self.assertIn("mod.suspend", ev)

    def test_failed_login_is_audited_without_password(self):
        self.make(accounts_per_connection_day=0)
        c = TestClient(self.app)
        c.headers.update({"Content-Type": "application/json"})
        self.assertEqual(c.post("/api/auth/login", json={"username": "nadie", "password": "secreto-123456"}).status_code, 401)
        with db.connect(self.path) as conn:
            rows = [dict(r) for r in conn.execute("SELECT * FROM audit_log")]
        self.assertTrue(any(r["event"] == "auth.login_failed" for r in rows))
        self.assertNotIn("secreto-123456", repr(rows))

    def test_anti_collusion_separates_same_connection(self):
        self.make(accounts_per_connection_day=0)  # one_connection_per_table activo por defecto
        a, b = self.guest(), self.guest()       # TestClient: misma conexión para las dos
        self.assertEqual(a.post("/api/tables/cash-1/join", json={"buy_in": 500}).status_code, 200)
        self.assertEqual(b.post("/api/tables/cash-1/join", json={"buy_in": 500}).status_code, 200)
        reg = self.app.state.registry
        self.assertNotEqual(reg.table_of(a.me["id"]).id, reg.table_of(b.me["id"]).id)
        self.assertIn("table.join", self.events())

    def test_chat_block_hide_mute_and_reports(self):
        self.make(accounts_per_connection_day=0, settings={"one_connection_per_table": False})
        a, b = self.guest(), self.guest()
        for c in (a, b):
            self.assertEqual(c.post("/api/tables/cash-1/join", json={"buy_in": 500}).status_code, 200)
        reg = self.app.state.registry
        ua = {**a.me, "ip_hash": None}
        ub = {**b.me, "ip_hash": None}
        table = reg.table_of(ua["id"])
        self.assertIs(table, reg.table_of(ub["id"]))
        bl = moderation.DEFAULT_BLOCKLIST

        mid = reg.chat(ub, "hola idiota", bl)
        seen = reg.view_for(table, ua["id"])["chat"]
        self.assertEqual([(m["id"], m["text"]) for m in seen], [(mid, "hola ******")])
        with self.assertRaises(Exception):
            reg.chat(ub, "visita www.ejemplo.com", bl)

        # denuncia por HTTP con el mensaje adjunto; motivo inválido rechazado
        self.assertEqual(a.post("/api/reports", json={"target_user_id": ub["id"], "reason": "x"}).status_code, 422)
        r = a.post("/api/reports", json={"target_user_id": ub["id"], "reason": "chat", "message_id": mid})
        self.assertEqual(r.status_code, 200, r.text)

        # bloquear: a deja de ver a b; b sigue viendo su propio mensaje
        self.assertEqual(a.post("/api/blocks", json={"user_id": ub["id"]}).json()["blocked"], [ub["id"]])
        self.assertEqual(reg.view_for(table, ua["id"])["chat"], [])
        self.assertEqual(len(reg.view_for(table, ub["id"])["chat"]), 1)
        self.assertEqual(a.delete(f"/api/blocks/{ub['id']}").json()["blocked"], [])

        # ocultar por moderación: nadie lo ve
        with db.transaction(self.path) as conn:
            moderation.hide_message(conn, mid, "insulto")
            moderation.mute(conn, ub["id"], 1, "insultos")
        self.assertEqual(reg.view_for(table, ub["id"])["chat"], [])
        with self.assertRaises(Exception):
            reg.chat(ub, "otra vez", bl)                # silenciado

        ev = self.events()
        for e in ("chat.rejected", "report.created", "user.block", "user.unblock", "mod.hide_message", "mod.mute"):
            self.assertIn(e, ev)

    def test_healthz_has_no_personal_data(self):
        self.make(accounts_per_connection_day=0)
        self.guest()
        r = self.http.get("/healthz")
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertEqual(body["status"], "ok")
        self.assertEqual(body["schema_version"], db.SCHEMA_VERSION)
        self.assertEqual(set(body), {"status", "schema_version", "expected_schema", "tables_running", "uptime_s"})

    def test_suspended_player_is_stood_up_and_paid_out(self):
        import time
        self.make(accounts_per_connection_day=0, settings={"turn_seconds": 0.05, "max_timeouts": 10_000})
        c = self.guest()
        self.assertEqual(c.post("/api/tables/cash-1/join", json={"buy_in": 500}).status_code, 200)
        reg = self.app.state.registry
        uid = c.me["id"]
        with db.transaction(self.path) as conn:
            moderation.suspend(conn, uid, 1, "trampas")
        for _ in range(500):
            if reg.table_of(uid) is None:
                break
            time.sleep(0.02)
        self.assertIsNone(reg.table_of(uid))
        with db.connect(self.path) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM table_sessions WHERE closed_at IS NULL").fetchone()[0], 0)
            self.assertTrue(ledger.audit(conn)["ok"])

    def test_security_headers(self):
        self.make(accounts_per_connection_day=0)
        for path in ("/sala/", "/healthz"):
            h = self.http.get(path).headers
            self.assertIn("frame-ancestors 'none'", h["content-security-policy"])
            self.assertEqual(h["x-frame-options"], "DENY")
            self.assertEqual(h["x-content-type-options"], "nosniff")

    def test_me_never_exposes_ip_hash(self):
        self.make(accounts_per_connection_day=0)
        c = self.guest()
        self.assertNotIn("ip_hash", c.get("/api/me").json())


if __name__ == "__main__":
    unittest.main()
