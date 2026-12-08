"""Reacciones predefinidas: claves estables, límite de ritmo, bloqueos, y los bots nunca las reciben."""
import dataclasses
import json
import os
import re
import socket
import tempfile
import threading
import time
import unittest
from pathlib import Path

from poker_ai.engine import Observation
from poker_ai.online import db, moderation

try:
    import httpx
    import uvicorn
    from websockets.sync.client import connect as ws_connect

    from poker_ai.online.app import create_app
    from poker_ai.online.tables import Settings
    DEPS = True
except ImportError:
    DEPS = False

SALA = Path(__file__).parent.parent / "poker_ai" / "web" / "static" / "sala"


class KeysTest(unittest.TestCase):
    def test_server_and_client_share_the_same_stable_keys(self):
        js = (SALA / "reacciones.js").read_text(encoding="utf-8")
        client = re.findall(r'\["(\w+)", "', js[js.index("const REACCIONES"):js.index("];")])
        self.assertEqual(tuple(client), moderation.REACTIONS)
        i18n = (SALA / "i18n.js").read_text(encoding="utf-8")
        source = i18n[i18n.index("es: {"):i18n.index("en: {")]
        for key in moderation.REACTIONS:  # el idioma de origen tiene todas: es el respaldo
            self.assertIn(f'"reaccion.{key}"', source)

    def test_bots_never_see_table_reactions(self):
        # lo único que recibe un bot es la Observation del motor: no tiene nada de chat ni reacciones
        fields = {f.name for f in dataclasses.fields(Observation)}
        self.assertFalse({f for f in fields if "chat" in f or "react" in f or "message" in f})


@unittest.skipUnless(DEPS, "faltan las dependencias de la sala online (requirements-dev.txt)")
class ReactionsApiTest(unittest.TestCase):
    # servidor real (uvicorn): el WebSocket de TestClient no tiene tiempo de espera y se queda colgado
    def setUp(self):
        self.path = os.path.join(tempfile.mkdtemp(), "online.db")
        self.app = create_app(self.path, Settings(turn_seconds=10, bot_delay=0, hand_pause=0, max_timeouts=10_000,
                                                  one_connection_per_table=False),
                              accounts_per_connection_day=0)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            self.port = sock.getsockname()[1]
        self.base = f"http://127.0.0.1:{self.port}"
        self.server = uvicorn.Server(uvicorn.Config(self.app, host="127.0.0.1", port=self.port, log_level="error"))
        threading.Thread(target=self.server.run, daemon=True).start()
        for _ in range(200):
            if self.server.started:
                break
            time.sleep(0.02)

    def tearDown(self):
        self.server.should_exit = True

    def seated(self, table="cash-1"):
        c = httpx.Client(base_url=self.base, headers={"Content-Type": "application/json"}, timeout=20)
        c.me = c.post("/api/auth/guest", json={"age_confirmed": True}).json()
        self.assertEqual(c.post(f"/api/tables/{table}/join", json={"buy_in": 2000}).status_code, 200)
        return c

    def ws(self, c):
        return ws_connect(f"ws://127.0.0.1:{self.port}/ws", open_timeout=5,
                          additional_headers={"Cookie": f"rp_session={c.cookies['rp_session']}"})

    def recv(self, ws, want, timeout=10):
        """Primer mensaje que cumple want(msg); falla si no llega a tiempo."""
        end = time.time() + timeout
        while time.time() < end:
            try:
                msg = json.loads(ws.recv(timeout=max(0.1, end - time.time())))
            except TimeoutError:
                break
            if want(msg):
                return msg
        self.fail("el mensaje esperado no llegó a tiempo")

    def test_rate_limit_five_reactions_per_ten_seconds(self):
        c = self.seated()
        with self.ws(c) as ws:
            for _ in range(6):
                ws.send(json.dumps({"type": "reaction", "key": "good_luck"}))
            seen = {"errors": [], "chat": []}  # el error y los estados llegan en cualquier orden

            def done(m):
                if m.get("type") == "error":
                    seen["errors"].append(m["error"])
                elif m.get("type") == "state" and len(m.get("chat") or []) > len(seen["chat"]):
                    seen["chat"] = m["chat"]
                return seen["errors"] and len(seen["chat"]) >= 5
            self.recv(ws, done)
        self.assertEqual(len(seen["errors"]), 1)
        self.assertIn("Demasiadas", seen["errors"][0])
        state = seen
        time.sleep(0.3)  # ningún sexto mensaje llega tarde
        reg = self.app.state.registry
        self.assertEqual(len(reg.table_of(c.me["id"]).chat), 5)
        self.assertEqual({m["key"] for m in state["chat"]}, {"good_luck"})

    def test_free_text_and_unknown_keys_are_rejected_and_audited(self):
        c = self.seated()
        with self.ws(c) as ws:
            ws.send(json.dumps({"type": "chat", "text": "hola"}))       # el chat libre ya no existe
            self.recv(ws, lambda m: m.get("type") == "error")
            ws.send(json.dumps({"type": "reaction", "key": "<script>"}))
            self.recv(ws, lambda m: m.get("error") == "Reacción desconocida")
        with db.connect(self.path) as conn:
            rows = conn.execute("SELECT details FROM audit_log WHERE event = 'chat.rejected'").fetchall()
            stored = conn.execute("SELECT COUNT(*) FROM chat_messages").fetchone()[0]
        self.assertEqual(len(rows), 1)
        self.assertEqual(stored, 0)

    def test_only_the_key_is_stored_and_sent(self):
        a, b = self.seated(), self.seated()
        reg = self.app.state.registry
        mid = reg.react({**b.me, "ip_hash": None}, "one_more_hand")
        with db.connect(self.path) as conn:
            self.assertEqual(conn.execute("SELECT text FROM chat_messages WHERE id = ?", (mid,)).fetchone()[0],
                             "one_more_hand")
        msg = reg.view_for(reg.table_of(a.me["id"]), a.me["id"])["chat"][-1]
        self.assertEqual((msg["key"], msg["user_id"]), ("one_more_hand", b.me["id"]))

    def test_reacting_requires_a_seat(self):
        c = httpx.Client(base_url=self.base, headers={"Content-Type": "application/json"}, timeout=20)
        me = c.post("/api/auth/guest", json={"age_confirmed": True}).json()
        with self.assertRaises(Exception):
            self.app.state.registry.react({**me, "ip_hash": None}, "thanks")


if __name__ == "__main__":
    unittest.main()
