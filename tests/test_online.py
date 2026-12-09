"""Integración de la sala online: servidor real (uvicorn), varios clientes HTTP + WebSocket en la misma mesa.

Requiere las dependencias de requirements-dev.txt (se omite si no están instaladas):
    .venv\\Scripts\\python -m unittest tests.test_online
"""
import json
import os
import socket
import tempfile
import threading
import time
import unittest

try:
    import httpx
    import uvicorn
    from websockets.sync.client import connect as ws_connect

    from poker_ai.online import accounts, db, ledger
    from poker_ai.online.app import create_app
    from poker_ai.online.tables import Settings
    DEPS = True
except ImportError:  # el simulador y el entrenador funcionan sin estas dependencias
    DEPS = False


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@unittest.skipUnless(DEPS, "faltan las dependencias de la sala online (requirements-dev.txt)")
class OnlineTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db_path = os.path.join(tempfile.mkdtemp(), "online.db")
        # las pruebas crean muchas cuentas desde 127.0.0.1: los límites por conexión se prueban aparte (test_moderation)
        cls.settings = Settings(turn_seconds=1.5, bot_delay=0, hand_pause=0.05, sitgo_fill_seconds=0.2,
                                one_connection_per_table=False)
        cls.app = create_app(cls.db_path, cls.settings, accounts_per_connection_day=0)
        cls.registry = cls.app.state.registry
        cls.port = free_port()
        cls.base = f"http://127.0.0.1:{cls.port}"
        cls.server = uvicorn.Server(uvicorn.Config(cls.app, host="127.0.0.1", port=cls.port, log_level="error"))
        threading.Thread(target=cls.server.run, daemon=True).start()
        for _ in range(100):
            if cls.server.started:
                break
            time.sleep(0.05)

    @classmethod
    def tearDownClass(cls):
        cls.server.should_exit = True

    def setUp(self):
        for limiter in self.app.state.limiters:  # cada prueba empieza con los límites a cero
            limiter.hits.clear()

    # ------------------------------------------------------------ ayudas
    def client(self):
        c = httpx.Client(base_url=self.base, headers={"Content-Type": "application/json"}, timeout=20)
        r = c.post("/api/auth/guest", json={"age_confirmed": True})
        self.assertEqual(r.status_code, 200, r.text)
        c.me = r.json()
        return c

    def ws(self, c):
        return ws_connect(f"ws://127.0.0.1:{self.port}/ws",
                          additional_headers={"Cookie": f"rp_session={c.cookies['rp_session']}"}, open_timeout=5)

    def until(self, sock, cond, timeout=30):
        """Lee mensajes del WebSocket hasta que cond(mensaje) sea cierto."""
        end = time.time() + timeout
        while time.time() < end:
            msg = json.loads(sock.recv(timeout=max(0.1, end - time.time())))
            if msg.get("type") == "state" and cond(msg):
                return msg
        self.fail("el estado esperado no llegó a tiempo")

    def balance(self, c):
        return c.get("/api/me").json()["balance"]

    def play_out(self, c, sock, hands=1):
        """Juega pasando/igualando por el WebSocket hasta completar `hands` manos."""
        seen = set()
        end = time.time() + 60
        while time.time() < end and len(seen) < hands:
            msg = json.loads(sock.recv(timeout=10))
            if msg.get("type") != "state" or not msg.get("started"):
                continue
            if msg.get("result"):
                seen.add(msg["hand_number"])
            if msg.get("your_turn"):
                sock.send(json.dumps({"type": "action", "action_id": msg["action_id"],
                                      "action": "check" if not msg["to_call"] else "call"}))
        return seen

    def leave_and_settle(self, c):
        c.post("/api/tables/leave", json={})
        for _ in range(200):
            if c.get("/api/me").json()["table_id"] is None:
                return
            time.sleep(0.05)
        self.fail("no se levantó de la mesa")

    # ------------------------------------------------------------ cuentas y cartera
    def test_guest_requires_age_and_gets_welcome_chips(self):
        c = httpx.Client(base_url=self.base, headers={"Content-Type": "application/json"})
        self.assertEqual(c.post("/api/auth/guest", json={"age_confirmed": False}).status_code, 400)
        c = self.client()
        self.assertEqual(c.me["balance"], ledger.WELCOME_BONUS)
        self.assertTrue(c.me["is_guest"])
        self.assertEqual(c.post("/api/wallet/daily", json={}).json()["balance"], ledger.WELCOME_BONUS + ledger.DAILY_BONUS)
        again = c.post("/api/wallet/daily", json={})  # reintento: mismo estado, sin acreditar otra vez
        self.assertEqual(again.status_code, 200)
        self.assertFalse(again.json()["daily"]["credited"])
        self.assertEqual(again.json()["balance"], ledger.WELCOME_BONUS + ledger.DAILY_BONUS)

    def test_prize_wheel_api(self):
        from poker_ai.online import wheel
        c = self.client()
        st = c.get("/api/wheel").json()
        self.assertTrue(st["available"])
        self.assertEqual(st["segments"], list(wheel.SEGMENTS))
        self.assertIn("sin valor monetario", st["disclosure"])
        r = c.post("/api/wheel/spin", json={"request_id": "prueba-api-0001"})
        self.assertEqual(r.status_code, 200, r.text)
        spin = r.json()["spin"]
        self.assertEqual(wheel.SEGMENTS[spin["segment"]], spin["chips"])
        self.assertEqual(r.json()["balance"], ledger.WELCOME_BONUS + spin["chips"])
        again = c.post("/api/wheel/spin", json={"request_id": "prueba-api-0001"}).json()["spin"]  # reintento
        self.assertEqual((again["segment"], again["credited"]), (spin["segment"], False))
        other = c.post("/api/wheel/spin", json={"request_id": "prueba-api-0002"})                # antes de 4 h
        self.assertEqual(other.status_code, 409)
        self.assertEqual(other.json()["next_at"], spin["next_at"])
        self.assertEqual(c.post("/api/wheel/spin", json={"request_id": "a b"}).status_code, 422)
        self.assertEqual(self.balance(c), ledger.WELCOME_BONUS + spin["chips"])

    def test_register_login_and_password_storage(self):
        c = httpx.Client(base_url=self.base, headers={"Content-Type": "application/json"})
        self.assertEqual(c.post("/api/auth/register", json={"username": "ana_01", "password": "corta",
                                                            "age_confirmed": True}).status_code, 422)
        r = c.post("/api/auth/register", json={"username": "ana_01", "password": "una-clave-larga",
                                               "age_confirmed": True})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(c.post("/api/auth/register", json={"username": "ANA_01", "password": "otra-clave-larga",
                                                            "age_confirmed": True}).status_code, 400)
        c2 = httpx.Client(base_url=self.base, headers={"Content-Type": "application/json"})
        self.assertEqual(c2.post("/api/auth/login", json={"username": "ana_01", "password": "mal"}).status_code, 401)
        self.assertEqual(c2.post("/api/auth/login", json={"username": "ana_01", "password": "una-clave-larga"}).status_code, 200)
        with db.connect(self.db_path) as conn:
            stored = conn.execute("SELECT password_hash FROM users WHERE username = 'ana_01'").fetchone()[0]
            tokens = [r[0] for r in conn.execute("SELECT token_hash FROM sessions")]
        self.assertTrue(stored.startswith("scrypt$"))
        self.assertNotIn("una-clave-larga", stored)
        self.assertNotIn(c2.cookies["rp_session"], tokens)  # en la base solo hay hashes de los tokens

    def test_security_checks(self):
        anon = httpx.Client(base_url=self.base, headers={"Content-Type": "application/json"})
        self.assertEqual(anon.get("/api/me").status_code, 401)
        c = self.client()
        self.assertEqual(c.post("/api/tables/cash-1/join", json={"buy_in": 2000},
                                headers={"Origin": "http://evil.example"}).status_code, 403)
        self.assertEqual(c.post("/api/tables/cash-1/join", content=b'{"buy_in": 2000}',
                                headers={"Content-Type": "text/plain"}).status_code, 415)
        self.assertEqual(c.get("/api/me", headers={"Host": "evil.example"}).status_code, 400)
        self.assertEqual(c.post("/api/tables/cash-1/join", json={"buy_in": 50}).status_code, 400)       # buy-in bajo
        self.assertEqual(c.post("/api/tables/cash-6/join", json={"buy_in": 20000}).status_code, 400)    # sin saldo
        self.assertEqual(c.post("/api/tables/nada/join", json={"buy_in": 500}).status_code, 400)
        # nivel 1 con saldo de sobra: la Torre Real (nivel 3) se rechaza en el servidor, aunque el cliente la pida
        locked = c.post("/api/tables/cash-2/join", json={"buy_in": 10_000})
        self.assertEqual((locked.status_code, locked.json()["error"]), (400, "Se necesita nivel 3 para poder acceder a esta mesa"))
        self.assertEqual(c.get("/api/lobby").json()["player_level"], 1)
        self.assertEqual(self.balance(c), ledger.WELCOME_BONUS)  # ningún intento fallido tocó la cartera

    def test_login_rate_limit(self):
        c = httpx.Client(base_url=self.base, headers={"Content-Type": "application/json"})
        codes = [c.post("/api/auth/login", json={"username": "nadie_aqui", "password": "x" * 10}).status_code
                 for _ in range(12)]
        self.assertIn(429, codes)

    # ------------------------------------------------------------ varias personas en la misma mesa
    def test_two_players_same_table_realtime(self):
        antes, self.registry.settings.max_timeouts = self.registry.settings.max_timeouts, 1000  # nadie se levanta solo
        try:
            self._two_players()
        finally:
            self.registry.settings.max_timeouts = antes

    def _two_players(self):
        a, b = self.client(), self.client()
        ra = a.post("/api/tables/cash-1/join", json={"buy_in": 1000})
        self.assertEqual(ra.status_code, 200, ra.text)
        rb = b.post("/api/tables/cash-1/join", json={"buy_in": 1500})
        self.assertEqual(rb.status_code, 200, rb.text)
        self.assertEqual(ra.json()["table_id"], rb.json()["table_id"])  # misma mesa
        self.assertEqual(self.balance(a), ledger.WELCOME_BONUS - 1000)
        self.assertEqual(a.post("/api/tables/cash-1/join", json={"buy_in": 1000}).status_code, 400)  # una mesa a la vez
        lobby = a.get("/api/lobby").json()
        row = next(t for t in lobby["tables"] if t["id"] == "cash-1")
        self.assertEqual((row["humans"], row["you_are_seated"]), (2, True))

        with self.ws(a) as wa, self.ws(b) as wb:
            sa = self.until(wa, lambda m: m.get("my_seat") is not None and m["hand_number"] >= 1)
            sb = self.until(wb, lambda m: m.get("my_seat") is not None and m["hand_number"] >= 1)  # B entra en la mano siguiente
            sa = self.until(wa, lambda m: m["players"][sb["my_seat"]]["name"] == b.me["display_name"])
            # cada persona ve sus cartas y nunca las del otro (salvo en el showdown)
            self.assertNotEqual(sa["my_seat"], sb["my_seat"])
            self.assertEqual(len(sa["players"][sa["my_seat"]]["hole"] or []), 2 if sa["players"][sa["my_seat"]]["hole"] else 0)
            if not sa["result"]:
                self.assertIsNone(sa["players"][sb["my_seat"]]["hole"])
            self.assertTrue(all(p["bot"] for p in sa["players"] if p["seat"] not in (sa["my_seat"], sb["my_seat"])
                                and not p["empty"]))

            # fuera de turno, duplicada y caducada
            turn = self.until(wa, lambda m: m["your_turn"])
            wb.send(json.dumps({"type": "action", "action_id": turn["action_id"], "action": "call"}))
            err = json.loads(wb.recv(timeout=5))
            while err.get("type") != "error":
                err = json.loads(wb.recv(timeout=5))
            self.assertTrue(err["stale"])  # b no puede actuar en el turno de a
            wa.send(json.dumps({"type": "action", "action_id": turn["action_id"],
                                "action": "check" if not turn["to_call"] else "call"}))
            wa.send(json.dumps({"type": "action", "action_id": turn["action_id"], "action": "fold"}))
            dup = json.loads(wa.recv(timeout=5))
            while dup.get("type") != "error":
                dup = json.loads(wa.recv(timeout=5))
            self.assertTrue(dup["stale"])  # la segunda vez con el mismo action_id se rechaza
            wa.send(json.dumps({"type": "action", "action_id": 1, "action": "fly"}))
            bad = json.loads(wa.recv(timeout=5))
            while bad.get("type") != "error":
                bad = json.loads(wa.recv(timeout=5))
            self.assertEqual(bad["error"], "Mensaje no válido")

            self.play_out(a, wa, hands=2)

            # privacidad: en TODOS los mensajes que recibió B, ninguna carta ajena antes del showdown
            checked = 0
            while True:
                try:
                    m = json.loads(wb.recv(timeout=0.3))
                except TimeoutError:
                    break
                if m.get("type") != "state" or not m.get("started"):
                    continue
                for p in m["players"]:
                    if not p["hero"] and p["hole"] is not None:
                        self.assertTrue(m["result"] and m["result"]["showdown"] and not p["folded"],
                                        f"B vio cartas del asiento {p['seat']} fuera del showdown")
                checked += 1
            self.assertGreater(checked, 5)

        # reconexión: un socket nuevo recibe la mesa y el mismo asiento
        with self.ws(a) as wa2:
            again = self.until(wa2, lambda m: m.get("started"))
            self.assertEqual(again["my_seat"], sa["my_seat"])

        self.leave_and_settle(a)
        self.leave_and_settle(b)
        with db.connect(self.db_path) as conn:
            for c in (a, b):
                s = conn.execute("SELECT buy_in, stack, closed_at FROM table_sessions WHERE user_id = ?",
                                 (c.me["id"],)).fetchone()
                self.assertIsNotNone(s["closed_at"])
                # la cartera final = bienvenida - buy-in + lo que se llevó de la mesa
                self.assertEqual(self.balance(c), ledger.WELCOME_BONUS - s["buy_in"] + s["stack"])
            hands = conn.execute("SELECT COUNT(*) FROM hand_players WHERE user_id = ?", (a.me["id"],)).fetchone()[0]
        self.assertGreaterEqual(hands, 2)
        mine = a.get("/api/me/hands").json()["hands"]
        self.assertEqual(len(mine), hands)  # solo sus manos

    def test_turn_timeout_and_auto_leave(self):
        c = self.client()
        self.assertEqual(c.post("/api/tables/cash-1/join", json={"buy_in": 2000}).status_code, 200)
        # no actúa nunca: el servidor pasa/se retira por él y, tras max_timeouts (5) manos sin responder, lo levanta
        for _ in range(400):
            if c.get("/api/me").json()["table_id"] is None:
                break
            time.sleep(0.05)
        self.assertIsNone(c.get("/api/me").json()["table_id"])
        with db.connect(self.db_path) as conn:
            s = conn.execute("SELECT stack, closed_at FROM table_sessions WHERE user_id = ?", (c.me["id"],)).fetchone()
        self.assertIsNotNone(s["closed_at"])
        self.assertEqual(self.balance(c), ledger.WELCOME_BONUS - 2000 + s["stack"])

    def test_sit_and_go_two_people_one_bot(self):
        a, b = self.client(), self.client()
        ra = a.post("/api/sitgo/sitgo-1/register", json={})
        self.assertEqual(ra.status_code, 200, ra.text)
        rb = b.post("/api/sitgo/sitgo-1/register", json={})
        self.assertEqual(ra.json()["table_id"], rb.json()["table_id"])
        self.assertEqual(self.balance(a), ledger.WELCOME_BONUS - 500)
        with self.ws(a) as wa, self.ws(b) as wb:
            end = time.time() + 90
            finished = None
            while time.time() < end and not finished:
                for sock in (wa, wb):
                    try:
                        msg = json.loads(sock.recv(timeout=0.2))
                    except TimeoutError:
                        continue
                    if msg.get("type") != "state" or not msg.get("started"):
                        continue
                    if msg["tournament"]["finished"]:
                        finished = msg
                    elif msg["your_turn"]:  # juegan agresivo para que el torneo acabe pronto
                        sock.send(json.dumps({"type": "action", "action_id": msg["action_id"], "action": "all_in"}))
        self.assertIsNotNone(finished, "el Sit & Go no terminó")
        self.assertEqual(sum(1 for p in finished["players"] if p["bot"]), 1)
        with db.connect(self.db_path) as conn:
            entries = conn.execute("SELECT user_id, status, place, prize FROM sitgo_entries WHERE sitgo_id = ?",
                                   (finished["table_id"],)).fetchall()
        self.assertEqual({e["status"] for e in entries}, {"finished"})
        prize = finished["tournament"]["prize"]  # sorteado al crear el torneo: 2× a 5× la inscripción, un solo premio
        self.assertEqual(prize, finished["tournament"]["prize_multiplier"] * 500)
        self.assertIn(finished["tournament"]["prize_multiplier"], (2, 3, 4, 5))
        for e, c in zip(sorted(entries, key=lambda e: e["user_id"]), sorted((a, b), key=lambda c: c.me["id"])):
            expected = ledger.WELCOME_BONUS - 500 + (prize if e["place"] == 1 else 0)
            self.assertEqual(e["prize"], prize if e["place"] == 1 else 0)
            self.assertEqual(self.balance(c), expected)

    def test_leave_between_hands_is_immediate(self):
        # entre manos: «left» al momento y las fichas de la mesa ya están en la cartera (sin esperar a la mano siguiente)
        c = self.client()
        self.registry.settings.hand_pause = 4
        try:
            self.assertEqual(c.post("/api/tables/cash-1/join", json={"buy_in": 2000}).status_code, 200)
            with self.ws(c) as sock:
                end = time.time() + 60
                while time.time() < end:
                    msg = json.loads(sock.recv(timeout=10))
                    if msg.get("type") != "state" or not msg.get("started"):
                        continue
                    if msg["status"] == "between":
                        break
                    if msg.get("your_turn"):
                        sock.send(json.dumps({"type": "action", "action_id": msg["action_id"],
                                              "action": "check" if not msg["to_call"] else "call"}))
                stack = msg["players"][msg["my_seat"]]["stack"]
                hand = msg["hand_number"]
                self.assertEqual(c.post("/api/tables/leave", json={}).json()["status"], "left")
                me = c.get("/api/me").json()
                self.assertIsNone(me["table_id"])
                self.assertEqual(me["balance"], ledger.WELCOME_BONUS - 2000 + stack)
            time.sleep(0.3)
            with db.connect(self.db_path) as conn:  # nada se cobra dos veces al vaciar el asiento antes de repartir
                rows = conn.execute("SELECT COUNT(*) FROM ledger WHERE user_id = ? AND kind = 'cash_out'", (c.me["id"],)).fetchone()[0]
            self.assertEqual(rows, 1)
            self.assertEqual(self.balance(c), ledger.WELCOME_BONUS - 2000 + stack)
            self.assertGreaterEqual(hand, 1)
        finally:
            self.registry.settings.hand_pause = 0.05

    def test_leave_during_hand_folds_and_settles_after(self):
        # durante la mano: el servidor tira la mano por ti (aunque pasar fuera gratis), los demás la terminan
        # y tus fichas vuelven a la cartera antes de la mano siguiente
        c = self.client()
        self.assertEqual(c.post("/api/tables/cash-1/join", json={"buy_in": 2000}).status_code, 200)
        with self.ws(c) as sock:
            turn = self.until(sock, lambda m: m.get("started") and m.get("your_turn"))
            self.assertEqual(c.post("/api/tables/leave", json={}).json()["status"], "leaving")
            done = self.until(sock, lambda m: m.get("started") is False or (
                m.get("hand_number") == turn["hand_number"] and m.get("result")))
            if done.get("started"):
                mine = [h for h in done["history"] if h["seat"] == turn["my_seat"]]
                self.assertEqual(mine[-1]["action"], "fold")
                stack = done["players"][turn["my_seat"]]["stack"]
            self.leave_and_settle(c)
        with db.connect(self.db_path) as conn:
            s = conn.execute("SELECT stack, closed_at FROM table_sessions WHERE user_id = ?", (c.me["id"],)).fetchone()
        self.assertIsNotNone(s["closed_at"])
        self.assertEqual(self.balance(c), ledger.WELCOME_BONUS - 2000 + s["stack"])
        if done.get("started"):
            self.assertEqual(s["stack"], stack)

    def test_sit_and_go_unregister_refunds(self):
        c = self.client()
        self.registry.settings.sitgo_fill_seconds = 30  # que no arranque mientras probamos
        try:
            self.assertEqual(c.post("/api/sitgo/sitgo-3/register", json={}).status_code, 200)
            self.assertEqual(self.balance(c), ledger.WELCOME_BONUS - 10000)
            self.assertEqual(c.post("/api/tables/leave", json={}).json()["status"], "left")
            self.assertEqual(self.balance(c), ledger.WELCOME_BONUS)
        finally:
            self.registry.settings.sitgo_fill_seconds = 0.2

    def test_omaha_plo4_and_plo5_tables(self):
        """Dos personas en FIVE KINGDOMS (PLO5) y otra en THE ROYAL FORGE (PLO4) a la vez: cada una con sus cartas,
        mesas independientes, buy-in comprobado por el servidor y reconexión al mismo asiento."""
        antes, self.registry.settings.max_timeouts = self.registry.settings.max_timeouts, 1000
        try:
            a, b, c = self.client(), self.client(), self.client()
            with db.transaction(self.db_path) as conn:  # base de pruebas temporal: fichas para el buy-in de 20.000
                for x in (a, b):
                    ledger.post(conn, x.me["id"], 30_000, "dev_adjust", idem_key=f"plo5:{x.me['id']}")
            # buy-in fuera de límites o mayor que la cartera: rechazado sin cobrar nada
            for tid, buy in (("omaha-4", 4_999), ("omaha-4", 50_001), ("omaha-6", 50_000)):
                self.assertEqual(a.post(f"/api/tables/{tid}/join", json={"buy_in": buy}).status_code, 400)
            for buy in (19_999, 100_001):
                self.assertEqual(a.post("/api/tables/omaha-5/join", json={"buy_in": buy}).status_code, 400)
            self.assertEqual(self.balance(a), ledger.WELCOME_BONUS + 30_000)  # nada cobrado en los rechazos

            ra = a.post("/api/tables/omaha-5/join", json={"buy_in": 20_000})
            rb = b.post("/api/tables/omaha-5/join", json={"buy_in": 25_000})
            rc = c.post("/api/tables/omaha-1/join", json={"buy_in": 1_000})
            for r in (ra, rb, rc):
                self.assertEqual(r.status_code, 200, r.text)
            self.assertEqual(ra.json()["table_id"], rb.json()["table_id"])
            self.assertNotEqual(ra.json()["table_id"], rc.json()["table_id"])

            with self.ws(a) as wa, self.ws(b) as wb, self.ws(c) as wc:
                sb = self.until(wb, lambda m: m.get("my_seat") is not None and m["hand_number"] >= 1
                                and m["players"][m["my_seat"]]["hole"])
                sa = self.until(wa, lambda m: m["hand_number"] == sb["hand_number"] and m["players"][m["my_seat"]]["hole"])
                sc = self.until(wc, lambda m: m.get("my_seat") is not None and m["players"][m["my_seat"]]["hole"])
                for s, k, variant in ((sa, 5, "omaha5"), (sb, 5, "omaha5"), (sc, 4, "omaha")):
                    self.assertEqual((s["variant"], s["hole_cards"], s["pot_limit"]), (variant, k, True))
                    self.assertEqual(len(s["players"][s["my_seat"]]["hole"]), k)
                self.assertEqual(sa["blinds"], [250, 500])
                self.assertEqual(sc["blinds"], [5, 10])
                # mismas manos en la misma mesa, sin cartas repetidas entre las dos personas
                self.assertFalse(set(sa["players"][sa["my_seat"]]["hole"]) & set(sb["players"][sb["my_seat"]]["hole"]))
                # una acción de A llega sincronizada a B (mismo action_id avanza en los dos)
                turn = self.until(wa, lambda m: m["your_turn"])
                wa.send(json.dumps({"type": "action", "action_id": turn["action_id"],
                                    "action": "check" if not turn["to_call"] else "call"}))
                self.until(wb, lambda m: any(h["seat"] == sa["my_seat"] for h in m.get("history") or [])
                           or m["hand_number"] > turn["hand_number"])

                # las tres juegan a la vez; cada una sigue leyendo hasta que todas acaban (un socket sin leer frena la mesa)
                done, fin, errores = {k: set() for k in "abc"}, threading.Event(), []
                fuera = set()
                def jugar(nombre, sock):
                    end = time.time() + 90
                    while not fin.is_set() and time.time() < end:
                        try:
                            msg = json.loads(sock.recv(timeout=0.5))
                        except TimeoutError:
                            continue
                        except Exception as exc:
                            errores.append(f"{nombre}: {exc!r}")
                            return
                        if msg.get("type") != "state":
                            continue
                        if msg.get("my_seat") is None:  # se quedó sin fichas (pagar siempre puede costarlas todas)
                            fuera.add(nombre)
                        if not msg.get("started"):
                            continue
                        if msg.get("result"):
                            done[nombre].add(msg["hand_number"])
                        if all(len(v) >= 2 or k in fuera for k, v in done.items()):
                            fin.set()
                        if nombre in fuera:
                            continue
                        if msg.get("your_turn"):
                            sock.send(json.dumps({"type": "action", "action_id": msg["action_id"],
                                                  "action": "check" if not msg["to_call"] else "call"}))
                hilos = [threading.Thread(target=jugar, args=args) for args in (("a", wa), ("b", wb), ("c", wc))]
                for h in hilos:
                    h.start()
                for h in hilos:
                    h.join(100)
                self.assertFalse(errores, errores)
                mesas = {t.id: (t.status, t.hand_no, t.pending and (t.pending["seat"], round(t.pending["deadline"] - time.monotonic(), 1)), [s and (s.is_bot, s.stack) for s in t.seats])
                         for t in self.registry.tables.values()}
                self.assertTrue(all(len(v) >= 2 or k in fuera for k, v in done.items()), (done, mesas))
                self.assertTrue(len(done["a"]) >= 2 or len(done["b"]) >= 2)  # en la mesa PLO5 se jugaron manos

            # reconexión: socket nuevo, misma mesa y mismo asiento (con quien siga sentado en cada mesa)
            for nombre, x, antes_, variant in (("a", a, sa, "omaha5"), ("b", b, sb, "omaha5"), ("c", c, sc, "omaha")):
                if nombre in fuera:
                    continue
                with self.ws(x) as again_ws:
                    again = self.until(again_ws, lambda m: m.get("started"))
                    self.assertEqual((again["my_seat"], again["variant"]), (antes_["my_seat"], variant))

            for x in (a, b, c):
                self.leave_and_settle(x)
            with db.connect(self.db_path) as conn:
                for nombre, x in (("a", a), ("b", b), ("c", c)):
                    s = conn.execute("SELECT buy_in, stack FROM table_sessions WHERE user_id = ? ORDER BY id DESC",
                                     (x.me["id"],)).fetchone()
                    if nombre in fuera:
                        self.assertEqual(s["stack"], 0)  # solo sale de la mesa sola si se queda sin fichas
                    extra = 30_000 if x is not c else 0
                    self.assertEqual(self.balance(x), ledger.WELCOME_BONUS + extra - s["buy_in"] + s["stack"])
                variants = {r[0] for r in conn.execute(
                    "SELECT DISTINCT h.variant FROM hands h JOIN hand_players hp ON hp.hand_id = h.id WHERE hp.user_id IN (?, ?)",
                    (a.me["id"], c.me["id"]))}
            self.assertEqual(variants, {"omaha", "omaha5"})
        finally:
            self.registry.settings.max_timeouts = antes

    def test_restart_recovers_chips(self):
        # una sesión abierta (servidor caído a mitad de mesa) se devuelve a la cartera al arrancar
        path = os.path.join(tempfile.mkdtemp(), "crash.db")
        db.init(path)
        with db.transaction(path) as conn:
            uid = accounts.create_guest(conn)
            ledger.post(conn, uid, -800, "buy_in", idem_key="buyin:1")
            conn.execute("INSERT INTO table_sessions (id, user_id, table_id, buy_in, stack) VALUES (1, ?, 'cash-1', 800, 950)",
                         (uid,))
        create_app(path, Settings())
        with db.connect(path) as conn:
            self.assertEqual(ledger.balance(conn, uid), ledger.WELCOME_BONUS - 800 + 950)
        create_app(path, Settings())  # arrancar otra vez no lo duplica
        with db.connect(path) as conn:
            self.assertEqual(ledger.balance(conn, uid), ledger.WELCOME_BONUS - 800 + 950)


if __name__ == "__main__":
    unittest.main()
