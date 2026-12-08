# herramientas/cuenta_pruebas.py (solo desarrollo): toca solo la cuenta indicada, deja el saldo exacto y el nivel,
# y el botón del perfil solo existe en modo pruebas (POKER_DEV_TOOLS=1) y desde el propio ordenador.
import importlib.util, sqlite3, tempfile, unittest
from pathlib import Path

from poker_ai.online import db, ledger, profile

RAIZ = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("cuenta_pruebas", RAIZ / "herramientas" / "cuenta_pruebas.py")
cuenta = importlib.util.module_from_spec(spec); spec.loader.exec_module(cuenta)


class CuentaPruebasTest(unittest.TestCase):
    def test_only_the_given_account_changes_and_values_are_exact(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "t.db"; db.init(path)
            with db.transaction(path) as conn:
                for nombre in ("yo", "otro"):
                    conn.execute("INSERT INTO users (display_name, is_guest, age_confirmed_at) VALUES (?, 1, 'x')", (nombre,))
                ledger.post(conn, 1, 1234, "welcome"); ledger.post(conn, 2, 500, "welcome")
            cuenta.ajustar(path, 1, 101, 100_000_000)
            cuenta.ajustar(path, 1, 101, 100_000_000)  # repetirlo no suma nada
            with db.connect(path) as conn:
                self.assertEqual((profile.level_of(conn, 1), ledger.balance(conn, 1)), (101, 100_000_000))
                self.assertEqual((profile.level_of(conn, 2), ledger.balance(conn, 2)), (1, 500))

    def test_guest_browser_session_moves_to_the_account(self):
        from poker_ai.online import accounts
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "t.db"; db.init(path)
            with db.transaction(path) as conn:
                for nombre in ("yo", "invitado"):
                    conn.execute("INSERT INTO users (display_name, is_guest, age_confirmed_at) VALUES (?, 1, 'x')", (nombre,))
                ledger.post(conn, 2, 700, "welcome")
                token = "t" * 32
                conn.execute("INSERT INTO sessions (token_hash, user_id, expires_at) VALUES (?, 2, '2999-01-01')",
                             (accounts._token_hash(token),))
            self.assertEqual(cuenta.pasar_sesiones(path, 2, 1)[2], 1)
            with db.connect(path) as conn:
                self.assertEqual(accounts.user_for_token(conn, token)["id"], 1)
                self.assertEqual(ledger.balance(conn, 2), 700)  # la cuenta del invitado no cambia

    def test_button_route_only_in_dev_mode_and_from_this_computer(self):
        import os
        from unittest import mock
        from fastapi.testclient import TestClient
        from poker_ai.online import devtools
        from poker_ai.online.app import create_app
        from poker_ai.online.tables import Settings
        app = create_app(os.path.join(tempfile.mkdtemp(), "online.db"), Settings(bot_delay=0), allowed_hosts=["testserver"])
        with TestClient(app) as http:
            http.headers.update({"Content-Type": "application/json"})
            self.assertEqual(http.post("/api/auth/guest", json={"age_confirmed": True}).status_code, 200)
            # modo normal: ni botón ni ruta
            with mock.patch.dict(os.environ, {"POKER_DEV_TOOLS": ""}):
                self.assertFalse(http.get("/api/me/profile").json()["dev_tools"])
                self.assertEqual(http.post("/api/dev/test-account").status_code, 404)
            # modo pruebas pero desde otro equipo: tampoco
            with mock.patch.dict(os.environ, {"POKER_DEV_TOOLS": "1"}):
                self.assertEqual(http.post("/api/dev/test-account").status_code, 404)
                # modo pruebas desde el propio ordenador (TestClient se presenta como "testclient")
                with mock.patch.object(devtools, "LOOPBACK", {"testclient"}):
                    self.assertTrue(http.get("/api/me/profile").json()["dev_tools"])
                    for _ in range(2):  # repetir deja los mismos valores
                        r = http.post("/api/dev/test-account")
                        self.assertEqual(r.status_code, 200)
                        self.assertEqual(r.json()["level"]["level"], 101)
                    self.assertEqual(http.get("/api/wallet").json()["balance"], 100_000_000)

    def test_dev_login_button_only_in_dev_mode_and_always_the_same_account(self):
        import os
        from unittest import mock
        from fastapi.testclient import TestClient
        from poker_ai.online import devtools
        from poker_ai.online.app import create_app
        from poker_ai.online.tables import Settings
        app = create_app(os.path.join(tempfile.mkdtemp(), "online.db"), Settings(bot_delay=0), allowed_hosts=["testserver"])
        with TestClient(app) as http:
            http.headers.update({"Content-Type": "application/json"})
            with mock.patch.dict(os.environ, {"POKER_DEV_TOOLS": ""}):  # modo normal: no existe
                self.assertEqual(http.get("/api/dev/status").status_code, 404)
                self.assertEqual(http.post("/api/dev/login", json={"age_confirmed": True}).status_code, 404)
            with mock.patch.dict(os.environ, {"POKER_DEV_TOOLS": "1"}):
                self.assertEqual(http.post("/api/dev/login", json={"age_confirmed": True}).status_code, 404)  # otro equipo
                with mock.patch.object(devtools, "LOOPBACK", {"testclient"}):
                    self.assertEqual(http.get("/api/dev/status").json(), {"enabled": True})
                    self.assertEqual(http.post("/api/dev/login", json={"age_confirmed": False}).status_code, 400)
                    ids = {http.post("/api/dev/login", json={"age_confirmed": True}).json()["id"] for _ in range(2)}
                    self.assertEqual(len(ids), 1)  # siempre la misma cuenta
                    self.assertEqual(http.get("/api/wallet").json()["balance"], 100_000_000)
                    self.assertEqual(http.get("/api/me/profile").json()["level"]["level"], 101)


if __name__ == "__main__":
    unittest.main()
