"""Prueba de carga y contabilidad en vivo (no la ejecuta unittest). Uso:

    .venv\Scripts\python -m tests.load_online [clientes=24] [segundos=60]

Servidor real, N clientes WebSocket en Cash Hold'em, Omaha y Sit & Go,
acciones aleatorias (y algunas ilegales), cortes de red, salidas a mitad de mano. Al final, contabilidad."""
import faulthandler, json, os, random, socket, statistics, sys, tempfile, threading, time
sys.path.insert(0, ".")
import httpx, uvicorn
from websockets.sync.client import connect as ws_connect
from poker_ai.online import db, ledger
from poker_ai.online.app import create_app
from poker_ai.online.tables import Settings

N = int(sys.argv[1]) if len(sys.argv) > 1 else 24
SECONDS = float(sys.argv[2]) if len(sys.argv) > 2 else 60
path = os.path.join(tempfile.mkdtemp(), "online.db")
settings = Settings(turn_seconds=3, bot_delay=0, hand_pause=0.05, sitgo_fill_seconds=0.5, one_connection_per_table=False)
app = create_app(path, settings, accounts_per_connection_day=0)
for lim in app.state.limiters:
    lim.limit = 10**9
s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
threading.Thread(target=server.run, daemon=True).start()
while not server.started:
    time.sleep(0.05)
base = f"http://127.0.0.1:{port}"

TABLES = ["cash-1", "cash-2", "cash-3", "omaha-1", "omaha-2", "sitgo-1"]
lat, errors = [], []
stats = {"actions": 0, "illegal_sent": 0, "reconnects": 0, "leaves": 0, "foreign_cards": 0, "states": 0, "error_msgs": 0}
lock = threading.Lock()


def bump(key, n=1):
    with lock:
        stats[key] += n


def player(k):
    rng = random.Random(k)
    c = httpx.Client(base_url=base, headers={"Content-Type": "application/json", "Origin": base}, timeout=30)
    c.post("/api/auth/guest", json={"age_confirmed": True})
    end = time.time() + SECONDS
    while time.time() < end:
        tid = TABLES[k % len(TABLES)] if rng.random() < .8 else rng.choice(TABLES)
        r = (c.post(f"/api/sitgo/{tid}/register", json={}) if tid.startswith("sitgo")
             else c.post(f"/api/tables/{tid}/join", json={"buy_in": rng.choice([200, 500, 1000])}))
        if r.status_code != 200:
            c.post("/api/wallet/rescue", json={})
            time.sleep(0.3)
            continue
        session_end = time.time() + rng.uniform(5, 20)
        try:
            with ws_connect(f"ws://127.0.0.1:{port}/ws",
                            additional_headers={"Cookie": f"rp_session={c.cookies['rp_session']}"}) as ws:
                sent_at = None
                answered = set()
                while time.time() < min(end, session_end):
                    try:
                        msg = json.loads(ws.recv(timeout=0.5))
                    except TimeoutError:
                        continue
                    if msg.get("type") == "error":
                        bump("error_msgs")
                        continue
                    if msg.get("type") != "state":
                        continue
                    bump("states")
                    if not msg.get("started"):
                        break
                    showdown = msg["result"] and msg["result"]["showdown"]
                    if any(not p["hero"] and p["hole"] and not showdown for p in msg["players"]):
                        bump("foreign_cards")
                    if sent_at and not msg["your_turn"]:
                        with lock:
                            lat.append(time.perf_counter() - sent_at)
                        sent_at = None
                    if msg["your_turn"] and msg["action_id"] not in answered:
                        if rng.random() < 0.05:  # intento ilegal con el action_id correcto: el servidor debe rechazarlo
                            bump("illegal_sent")
                            bad = rng.choice([{"action": "raise", "amount": msg["max_raise"] + 10**6},
                                              {"action": "fly", "amount": 0},
                                              {"action": "raise", "amount": -5}])
                            ws.send(json.dumps({"type": "action", "action_id": msg["action_id"], **bad}))
                            continue  # la respuesta (error o nuevo estado) llega en el siguiente mensaje
                        answered.add(msg["action_id"])
                        a = rng.choice(msg["legal"])
                        amount = rng.randint(msg["min_raise"], max(msg["min_raise"], msg["max_raise"])) if a in ("raise", "bet") else 0
                        ws.send(json.dumps({"type": "action", "action_id": msg["action_id"], "action": a, "amount": amount}))
                        sent_at = time.perf_counter()
                        bump("actions")
                    if rng.random() < 0.01:  # corte de red: el asiento se conserva
                        bump("reconnects")
                        break
        except Exception as exc:
            with lock:
                errors.append(f"{k}: {type(exc).__name__} {exc}")
        if rng.random() < 0.7 and not tid.startswith("sitgo"):
            c.post("/api/tables/leave", json={})
            bump("leaves")
    c.post("/api/tables/leave", json={})


DUMP = open(os.path.join(tempfile.gettempdir(), "reyes_load_stacks.txt"), "w")  # volcado de hilos si algo se bloquea
faulthandler.dump_traceback_later(SECONDS + 90, repeat=True, file=DUMP)
threads = [threading.Thread(target=player, args=(k,)) for k in range(N)]
t0 = time.time()
for t in threads:
    t.start()
for t in threads:
    t.join()
print("clientes terminados", round(time.time() - t0), flush=True)
deadline = time.time() + 180  # que terminen manos en curso, salidas pendientes y Sit & Go
while time.time() < deadline:
    with db.connect(path) as conn:
        open_cash = conn.execute("SELECT COUNT(*) FROM table_sessions WHERE closed_at IS NULL").fetchone()[0]
        open_sng = conn.execute("SELECT COUNT(*) FROM sitgo_entries WHERE status NOT IN ('finished','refunded')").fetchone()[0]
    if not open_cash and not open_sng:
        break
    time.sleep(1)
elapsed = time.time() - t0

with db.connect(path) as conn:
    audit = ledger.audit(conn)
    hands = conn.execute("SELECT COUNT(*) FROM hands").fetchone()[0]
    by_mode = dict(conn.execute("SELECT mode, COUNT(*) FROM hands GROUP BY mode").fetchall())
    variants = dict(conn.execute("SELECT variant, COUNT(*) FROM hands GROUP BY variant").fetchall())
    mism = []
    for (uid,) in conn.execute("SELECT id FROM users").fetchall():
        moved = conn.execute("SELECT COALESCE(SUM(l.amount),0) FROM ledger l WHERE l.user_id=? AND l.kind IN ('buy_in','cash_out')"
                             " AND l.ref NOT LIKE 'sitgo%'", (uid,)).fetchone()[0]
        net = conn.execute("SELECT COALESCE(SUM(hp.net),0) FROM hand_players hp JOIN hands h ON h.id=hp.hand_id"
                           " WHERE hp.user_id=? AND h.mode='cash'", (uid,)).fetchone()[0]
        if moved != net:
            mism.append((uid, moved, net))
    sng = [tuple(r) for r in conn.execute("SELECT status, COUNT(*) FROM sitgo_entries GROUP BY status")]
    bad_sng = [tuple(r) for r in conn.execute(
        "SELECT sitgo_id, SUM(place=1), SUM(prize), MAX(prize) FROM sitgo_entries WHERE status='finished' GROUP BY sitgo_id")
        if r[1] > 1 or r[2] != r[3]]
    kinds = dict(conn.execute("SELECT kind, COUNT(*) FROM ledger GROUP BY kind").fetchall())
    rejected = conn.execute("SELECT COUNT(*) FROM audit_log WHERE event='game.action_rejected'").fetchone()[0]
    accepted = conn.execute("SELECT COUNT(*) FROM audit_log WHERE event='game.action'").fetchone()[0]
    reasons = conn.execute("SELECT json_extract(details,'$.error') e, COUNT(*) n FROM audit_log WHERE event='game.action_rejected'"
                           " GROUP BY e ORDER BY n DESC LIMIT 8").fetchall()
    timeouts = conn.execute("SELECT COUNT(*) FROM audit_log WHERE event='game.timeout'").fetchone()[0]

print(f"clientes={N} duración={elapsed:.0f}s manos={hands} {by_mode} {variants}")
print("stats:", stats, f"| auditadas: aceptadas={accepted} rechazadas={rejected} timeouts={timeouts}")
if lat:
    lat.sort()
    print(f"latencia acción->siguiente estado: p50={statistics.median(lat)*1000:.0f}ms "
          f"p95={lat[int(len(lat)*.95)]*1000:.0f}ms máx={lat[-1]*1000:.0f}ms (n={len(lat)})")
print("libro:", {"ok": audit["ok"], "negativos": len(audit["negative_balances"])}, "movimientos:", kinds)
print("Sit & Go:", sng, "| terminados con !=1 ganador o premio repartido:", bad_sng)
print("sesiones de cash abiertas:", open_cash, "| descuadres cash (user, movido, neto):", mism[:10], "total", len(mism))
print("motivos de rechazo:", [tuple(r) for r in reasons])
print("errores de cliente:", errors[:5], len(errors))
server.should_exit = True
