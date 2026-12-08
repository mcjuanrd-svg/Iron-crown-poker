"""API JSON + panel web de POKER AI TRAINER (solo biblioteca estándar).

Cada sección del panel llama a su módulo real: strategy (entrenador), decision (cerebro),
simulator (mesas), learning (entrenamiento y propuestas), memory (base de datos).
Las simulaciones y entrenamientos largos corren en un hilo; el panel consulta /api/job.
"""
import json
import mimetypes
import re
import sys
import threading
import traceback
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .. import analysis as A
from .. import learning as L
from ..agents import PROFILES_ES, PROFILE_PARAMS, EngineAgent, ProfileBot, QAgent, TabularQ
from ..decision import Situation, _risk_label, decide, report
from ..engine import Game
from ..interactive import TableBusy, TableManager
from ..memory import DEFAULT_DB, connect
from ..simulator import hand_class, run_session
from ..strategy import KIND_NAMES, KINDS, POLICIES, RuleBook

STATIC = Path(__file__).parent / "static"
LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1"}
SALA_MOVED = ("<!doctype html><meta charset=utf-8><title>Iron Crown Poker</title>"
              "<p style='font-family:sans-serif'>La sala Iron Crown Poker ahora es online. Arráncala con "
              "<code>.venv\Scripts\python -m poker_ai.online</code> y entra en "
              "<a href='http://127.0.0.1:8080/sala/'>http://127.0.0.1:8080/sala/</a>.</p>")
MAX_BODY = 1_000_000
BB = Game().bb
PROFILE_NAMES = {v: k for k, v in PROFILES_ES.items()}  # tight -> conservador
VALID_PROFILES = set(PROFILES_ES) | set(PROFILE_PARAMS) | {"unpredictable"}


class Busy(Exception):
    pass


class Jobs:
    """Un trabajo largo a la vez (simulación o entrenamiento)."""

    def __init__(self):
        self.lock, self.current, self.counter = threading.Lock(), None, 0

    def start(self, kind, fn):
        with self.lock:
            if self.current and self.current["status"] == "running":
                raise Busy(f"Ya hay un trabajo en marcha: {self.current['kind']}")
            self.counter += 1
            job = {"id": self.counter, "kind": kind, "status": "running", "progress": 0.0,
                   "message": "Iniciando...", "result": None, "error": None}
            self.current = job

        def run():
            try:
                job["result"] = fn(job)
                job["status"], job["progress"], job["message"] = "done", 1.0, "Terminado"
            except Exception as exc:  # el error se muestra en el panel en lugar de perderse
                job["status"], job["error"] = "error", f"{exc}"
                traceback.print_exc()

        threading.Thread(target=run, daemon=True).start()
        return job

    def wait(self, timeout=None):
        """Para pruebas: espera a que termine el trabajo actual."""
        import time
        end = None if timeout is None else time.time() + timeout
        while self.current and self.current["status"] == "running":
            if end and time.time() > end:
                raise TimeoutError("El trabajo no terminó a tiempo")
            time.sleep(0.05)
        return self.current


def _int(body, key, default, lo, hi):
    try:
        value = int(body.get(key, default))
    except (TypeError, ValueError):
        raise ValueError(f"'{key}' debe ser un número entero")
    if not lo <= value <= hi:
        raise ValueError(f"'{key}' debe estar entre {lo} y {hi}")
    return value


def _rule_json(r):
    return {"id": r.id, "name": r.name, "description": r.description, "conditions": r.conditions,
            "action": r.action, "kind": r.kind, "kind_name": KIND_NAMES[r.kind], "priority": r.priority,
            "weight": r.weight, "active": r.active, "created_at": r.created_at,
            "times_applied": r.times_applied, "result_chips": r.result_chips}


def _option_json(o):
    return {"action": o.action.name, "amount": o.amount, "ev": round(o.ev, 2), "bonus": round(o.bonus, 2),
            "risk": round(o.risk, 3), "risk_label": _risk_label(o.risk), "fold_equity": round(o.fold_equity, 3),
            "reason": o.reason}


class App:
    def __init__(self, db_path=DEFAULT_DB):
        self.db_path = str(db_path)
        if self.db_path == ":memory:":
            raise ValueError("El panel necesita una base en disco: cada petición abre su propia conexión")
        self.jobs = Jobs()
        self.table = TableManager()
        with closing(connect(self.db_path)):
            pass  # crea el esquema
        self.q_path = Path(self.db_path).parent / "q_table.json"

    def db(self):
        return closing(connect(self.db_path))

    @staticmethod
    def _setting(conn, key, default=0):
        row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return json.loads(row[0]) if row else default

    @staticmethod
    def _set(conn, key, value):
        conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (key, json.dumps(value)))

    # ------------------------------------------------------------ 1. panel principal
    def overview(self, q, body):
        with self.db() as c:
            count = lambda sql, *a: c.execute(sql, a).fetchone()[0]
            sim = c.execute("SELECT COUNT(*), COALESCE(SUM(result_chips), 0), COALESCE(SUM(ev_chips), 0)"
                            " FROM hands WHERE mode = 'simulation'").fetchone()
            last = c.execute("SELECT label, SUM(hands), SUM(ev_bb100 * hands) / SUM(hands), MAX(created_at)"
                             " FROM simulations GROUP BY label ORDER BY MAX(id) DESC LIMIT 1").fetchone()
            job = self.jobs.current
            return {
                "status": "Trabajando: " + job["kind"] if job and job["status"] == "running" else "Lista",
                "rules_active": count("SELECT COUNT(*) FROM strategies WHERE active = 1"),
                "rules_total": count("SELECT COUNT(*) FROM strategies"),
                "instructions": count("SELECT COUNT(*) FROM instructions"),
                "analyzed": count("SELECT COUNT(*) FROM hands WHERE mode = 'analysis'"),
                "decisions": count("SELECT COUNT(*) FROM decisions"),
                "errors": count("SELECT COUNT(*) FROM errors"),
                "simulated_hands": sim[0],
                "simulated_bb100": sim[1] / BB / sim[0] * 100 if sim[0] else None,
                "simulated_ev_bb100": sim[2] / BB / sim[0] * 100 if sim[0] else None,
                "training_hands": self._setting(c, "training_hands"),
                "q_states": self._setting(c, "q_states"),
                "proposals_pending": count("SELECT COUNT(*) FROM proposals WHERE status = 'pending'"),
                "proposals_accepted": count("SELECT COUNT(*) FROM proposals WHERE status = 'accepted'"),
                "last_evaluation": None if not last else
                {"label": last[0], "hands": last[1], "ev_bb100": last[2], "at": last[3]},
                "policy": RuleBook(c).policy,
            }

    # ------------------------------------------------------------ 2. entrenador
    def teach(self, q, body):
        text = (body.get("text") or "").strip()
        if not text:
            raise ValueError("Escribe una instrucción")
        kind = body.get("kind") or None
        with self.db() as c:
            res = RuleBook(c).teach(text, priority=_int(body, "priority", 5, 1, 10), kind=kind,
                                    force=bool(body.get("force")))
            return {"status": res.status, "message": res.message(), "questions": res.questions,
                    "conflicts": [_rule_json(r) for r in res.conflicts],
                    "rule": _rule_json(res.rule) if res.status == "saved" else None}

    def rules(self, q, body):
        with self.db() as c:
            book = RuleBook(c)
            return {"rules": [_rule_json(r) for r in book.rules(include_inactive=True)],
                    "conflicts": [[a.id, b.id] for a, b in book.conflicts()],
                    "policy": book.policy, "policies": POLICIES, "kinds": KINDS}

    def update_rule(self, q, body, rule_id):
        with self.db() as c:
            fields = {k: body[k] for k in ("name", "priority", "kind", "active", "weight") if k in body}
            if "priority" in fields:
                fields["priority"] = _int(fields, "priority", 5, 1, 10)
            return _rule_json(RuleBook(c).update(rule_id, **fields))

    def delete_rule(self, q, body, rule_id):
        with self.db() as c:
            RuleBook(c).delete(rule_id)
            return {"deleted": rule_id}

    def set_policy(self, q, body):
        with self.db() as c:
            RuleBook(c).set_policy(body.get("policy"))
            return {"policy": body.get("policy")}

    # ------------------------------------------------------------ 3. cerebro
    def analyze(self, q, body):
        hole = A.parse_cards(body.get("hole", ""))
        board = A.parse_cards(body.get("board", "") or "")
        history = body.get("history") or []
        if isinstance(history, str):
            history = [h.strip().lower() for h in history.split(",") if h.strip()]
        opponents = body.get("opponents") or []
        if isinstance(opponents, str):
            opponents = [opponents]
        opponents = [PROFILES_ES.get(o, o) for o in opponents]
        sit = Situation(hole=hole, board=board, position=body.get("position", "BTN"),
                        players=_int(body, "players", 2, 2, 9), pot=_int(body, "pot", 0, 0, 10**7),
                        to_call=_int(body, "to_call", 0, 0, 10**7), stack=_int(body, "stack", 1000, 1, 10**7),
                        history=history, opponents=opponents)
        iterations = _int(body, "iterations", 3000, 100, 20000)
        with self.db() as c:
            book = RuleBook(c)
            policy = book.policy
            d = decide(sit, iterations=iterations, rules=book.rules(), policy="newest" if policy == "newest" else "priority")
            hand_id = c.execute("INSERT INTO hands (mode, hole_cards, board, position) VALUES ('analysis', ?, ?, ?)",
                                (" ".join(map(A.card_str, hole)), " ".join(map(A.card_str, board)), sit.position)).lastrowid
            decision_id = c.execute(
                "INSERT INTO decisions (hand_id, street, action, amount, equity, pot_odds, ev, rules_applied, reasoning)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (hand_id, sit.street, d.best.action.value, d.best.amount, d.equity, d.pot_odds, d.best.ev,
                 json.dumps([r.id for r in d.rules_applied]), d.explanation)).lastrowid
            ev_loss = d.math_best.ev - d.best.ev
            if ev_loss > 0.5:  # las reglas eligieron algo peor que la matemática: posible error a revisar
                c.execute("INSERT INTO errors (decision_id, source, note) VALUES (?, 'ev_analysis', ?)",
                          (decision_id, f"Las reglas eligieron {d.best.action.name} en lugar de "
                                        f"{d.math_best.action.name}: {ev_loss:.1f} fichas menos de EV."))
            c.commit()
        return {
            "hand_id": hand_id, "decision_id": decision_id, "street": sit.street,
            "hole": [A.card_str(x) for x in hole], "board": [A.card_str(x) for x in board],
            "equity": d.equity, "pot_odds": d.pot_odds, "outs": d.outs, "draw_probability": d.draw_probability,
            "best": _option_json(d.best), "math_best": _option_json(d.math_best),
            "options": [_option_json(o) for o in sorted(d.options, key=lambda o: -o.ev)],
            "explanation": d.explanation, "report": report(d),
            "rules_applied": [{"id": r.id, "name": r.name, "kind": KIND_NAMES[r.kind]} for r in d.rules_applied],
            "rules_dropped": [{"id": r.id, "name": r.name, "winner": w.id} for r, w in d.rules_dropped],
            "ev_loss": ev_loss,
        }

    def mark_error(self, q, body, decision_id):
        with self.db() as c:
            if not c.execute("SELECT 1 FROM decisions WHERE id = ?", (decision_id,)).fetchone():
                raise KeyError(f"No existe la decisión #{decision_id}")
            eid = c.execute("INSERT INTO errors (decision_id, source, note) VALUES (?, 'trainer', ?)",
                            (decision_id, (body.get("note") or "Marcada por el entrenador").strip())).lastrowid
            c.commit()
            return {"error_id": eid}

    # ------------------------------------------------------------ 4. simulador
    def simulate(self, q, body):
        players = _int(body, "players", 6, 2, 9)
        hands = _int(body, "hands", 500, 1, 20000)
        seed = _int(body, "seed", 0, 0, 10**9)
        iterations = _int(body, "iterations", 100, 30, 2000)
        rivals = body.get("opponents") or list(PROFILES_ES)
        bad = [r for r in rivals if r not in VALID_PROFILES]
        if bad:
            raise ValueError(f"Perfiles desconocidos: {bad}")
        rivals = [rivals[i % len(rivals)] for i in range(players - 1)]

        def work(job):
            with self.db() as c:
                book = RuleBook(c)
                hero = EngineAgent(book.rules(), iterations=iterations, adapt=True, name="POKER AI")
                names = ["POKER AI"] + [f"{PROFILE_NAMES.get(PROFILES_ES.get(r, r), r)} {i + 1}"
                                        for i, r in enumerate(rivals)]
                agents = [hero] + [ProfileBot(r, seed=seed + i) for i, r in enumerate(rivals)]
                totals, evs = {}, []

                def progress(n, res):
                    job["progress"], job["message"] = n / hands, f"Mano {n} de {hands}"
                    evs.append(res.ev_net[0])
                    for rid in hero.rules_used:
                        t = totals.get(rid, (0, 0.0))
                        totals[rid] = (t[0] + 1, t[1] + res.ev_net[0])

                stats, _ = run_session(agents, names, hands, seed, conn=c, hero=0, keep_history=False,
                                       progress=progress)
                book.record_totals(totals)
                mean, ci = L._mean_ci(evs) if len(evs) > 1 else (evs[0], 0.0)
                s = stats.summary("POKER AI")
                c.execute("INSERT INTO simulations (label, opponent, hands, bb100, ev_bb100, ci95) VALUES (?, ?, ?, ?, ?, ?)",
                          (f"Mesa de {players}", ", ".join(names[1:]), hands, s["bb100"], s["ev_bb100"],
                           ci / BB * 100))
                c.commit()
                p = stats.players["POKER AI"]
                return {
                    "players": [{"name": n, **stats.summary(n)} for n in names],
                    "by_position": {k: {"hands": h, "bb100": stats.bb100(x, h)} for k, (h, x) in p.by_position.items()},
                    "by_hand": {k: {"hands": h, "bb100": stats.bb100(x, h)} for k, (h, x) in p.by_hand.items()},
                    "inferred": {names[s_]: hero.model.profile(s_) for s_ in range(1, players)},
                    "ev_ci95": ci / BB * 100,
                }
        return {"job": self.jobs.start("simulación", work)["id"]}

    # ------------------------------------------------------------ mesa interactiva local
    def table_state(self, q, body):
        return self.table.state()

    def table_start(self, q, body):
        players = _int(body, "players", 6, 2, 9)
        stack = _int(body, "stack", 1000, 100, 10**7)
        rivals = body.get("opponents") or list(PROFILES_ES)
        if not isinstance(rivals, list) or not rivals:
            raise ValueError("Elige al menos un perfil de rival")
        bad = [r for r in rivals if r not in VALID_PROFILES]
        if bad:
            raise ValueError(f"Perfiles desconocidos: {bad}")
        rivals = [rivals[i % len(rivals)] for i in range(players - 1)]
        return self.table.start(players, stack, rivals)

    def table_action(self, q, body):
        return self.table.act(body.get("action", ""), body.get("amount", 0))

    def table_next(self, q, body):
        return self.table.next_hand()

    def table_leave(self, q, body):
        return self.table.leave()

    def train(self, q, body):
        hands = _int(body, "hands", 20000, 100, 500000)
        deals = _int(body, "deals", 60, 2, 1000)
        method = body.get("method", "mc")
        if method not in ("mc", "q"):
            raise ValueError("method debe ser 'mc' o 'q'")
        self_play = bool(body.get("self_play", True))
        players = _int(body, "players", 2, 2, 9)

        def work(job):
            agent = QAgent(TabularQ.load(self.q_path) if self.q_path.exists() else None, method=method)
            chunk = 1000
            for done in range(0, hands, chunk):
                L.train(agent, hands=min(chunk, hands - done), seed=done, self_play=self_play, players=players)
                job["progress"] = 0.6 * min(hands, done + chunk) / hands
                job["message"] = f"Entrenando Q-learning: {min(hands, done + chunk)} de {hands} manos"
            agent.table.save(self.q_path)
            with self.db() as c:
                self._set(c, "training_hands", self._setting(c, "training_hands") + hands)
                self._set(c, "q_states", len(agent.table.q))
                c.commit()
                book = RuleBook(c)
                job["message"], job["progress"] = "Evaluando estrategias...", 0.65
                evaluation = {}
                for label, a in (("q-learning", agent), ("motor + reglas", EngineAgent(book.rules(), iterations=80))):
                    res = L.evaluate(a, deals=deals, conn=c, label=label, players=players)
                    evaluation[label] = {p: vars(s) for p, s in res.items()}
                job["message"], job["progress"] = "Buscando propuestas de mejora...", 0.8

                def log(msg):
                    job["message"] = msg

                ids = L.propose_improvements(book, agent, deals=deals, iterations=80, log=log, players=players)
                return {"patterns": [{**p, "text": L.pattern_text(p)} for p in L.patterns(agent)[:10]],
                        "evaluation": evaluation, "new_proposals": ids, "q_states": len(agent.table.q),
                        "players": players}
        return {"job": self.jobs.start("entrenamiento", work)["id"]}

    def job(self, q, body):
        j = self.jobs.current
        return j or {"status": "idle"}

    # ------------------------------------------------------------ 5. memoria y 8. historial
    def memory(self, q, body):
        limit = _int({"limit": q.get("limit", ["50"])[0]}, "limit", 50, 1, 500)
        mode = q.get("mode", [None])[0]
        with self.db() as c:
            instr = c.execute(
                "SELECT i.id, i.text, i.created_at, s.id AS rule_id, s.name, s.active FROM instructions i"
                " LEFT JOIN strategies s ON s.instruction_id = i.id ORDER BY i.id DESC LIMIT ?", (limit,)).fetchall()
            sql = ("SELECT h.id, h.mode, h.hole_cards, h.board, h.position, h.result_chips, h.ev_chips, h.played_at,"
                   " h.replay IS NOT NULL AS replayable, d.action, d.equity FROM hands h"
                   " LEFT JOIN decisions d ON d.hand_id = h.id")
            args = []
            if mode:
                sql += " WHERE h.mode = ?"
                args.append(mode)
            hands = c.execute(sql + " ORDER BY h.id DESC LIMIT ?", (*args, limit)).fetchall()
            return {"instructions": [dict(r) for r in instr], "hands": [dict(r) for r in hands]}

    def hand(self, q, body, hand_id):
        with self.db() as c:
            row = c.execute("SELECT * FROM hands WHERE id = ?", (hand_id,)).fetchone()
            if not row:
                raise KeyError(f"No existe la mano #{hand_id}")
            out = dict(row)
            out["replay"] = json.loads(row["replay"]) if row["replay"] else None
            out["decisions"] = [dict(d) for d in c.execute("SELECT * FROM decisions WHERE hand_id = ?", (hand_id,))]
            return out

    # ------------------------------------------------------------ 6. estadísticas
    def stats(self, q, body):
        with self.db() as c:
            rows = c.execute("SELECT id, hole_cards, position, result_chips, ev_chips FROM hands"
                             " WHERE mode = 'simulation' ORDER BY id").fetchall()
            step = max(1, len(rows) // 300)
            evolution, real, ev = [], 0.0, 0.0
            by_pos, by_hand = {}, {}
            for i, r in enumerate(rows):
                real += r["result_chips"] or 0
                ev += r["ev_chips"] or 0
                if i % step == 0 or i == len(rows) - 1:
                    evolution.append({"hand": i + 1, "real_bb": real / BB, "ev_bb": ev / BB})
                for bucket, key in ((by_pos, r["position"]), (by_hand, hand_class(A.parse_cards(r["hole_cards"])))):
                    h, x = bucket.get(key, (0, 0.0))
                    bucket[key] = (h + 1, x + (r["result_chips"] or 0))
            to_list = lambda b: sorted(({"key": k, "hands": h, "bb100": x / BB / h * 100} for k, (h, x) in b.items()),
                                       key=lambda d: -d["bb100"])
            return {
                "evolution": evolution,
                "by_position": to_list(by_pos), "by_hand": to_list(by_hand),
                "simulations": [dict(r) for r in c.execute("SELECT * FROM simulations ORDER BY id DESC LIMIT 60")],
                "rules": [{"id": r["id"], "name": r["name"], "active": bool(r["active"]),
                           "times_applied": r["times_applied"],
                           "bb_per_use": r["result_chips"] / BB / r["times_applied"] if r["times_applied"] else 0.0}
                          for r in c.execute("SELECT * FROM strategies ORDER BY id")],
                "errors": [dict(r) for r in c.execute(
                    "SELECT e.id, e.source, e.note, e.created_at, d.action, d.street, d.hand_id FROM errors e"
                    " JOIN decisions d ON d.id = e.decision_id ORDER BY e.id DESC LIMIT 100")],
                "actions": {r[0]: r[1] for r in c.execute("SELECT action, COUNT(*) FROM decisions GROUP BY action")},
            }

    # ------------------------------------------------------------ 7. propuestas de mejora
    def proposals(self, q, body):
        with self.db() as c:
            return {s: [dict(r) for r in L.proposals(c, s)] for s in ("pending", "accepted", "rejected")}

    def resolve_proposal(self, q, body, pid, verdict):
        with self.db() as c:
            if verdict == "accept":
                L.accept(RuleBook(c), pid)
            else:
                L.reject(c, pid)
            return {"id": pid, "status": "accepted" if verdict == "accept" else "rejected"}

    def meta(self, q, body):
        return {"profiles": [{"key": k, "label": k} for k in PROFILES_ES],
                "positions": ["UTG", "UTG+1", "UTG+2", "LJ", "HJ", "CO", "BTN", "SB", "BB"],
                "analysis_profiles": ["normal", "tight", "loose", "aggressive", "passive"]}


ROUTES = [
    ("GET", r"/api/table", "table_state"),
    ("POST", r"/api/table/start", "table_start"),
    ("POST", r"/api/table/action", "table_action"),
    ("POST", r"/api/table/next", "table_next"),
    ("POST", r"/api/table/leave", "table_leave"),
    ("GET", r"/api/overview", "overview"),
    ("GET", r"/api/meta", "meta"),
    ("POST", r"/api/teach", "teach"),
    ("GET", r"/api/rules", "rules"),
    ("POST", r"/api/rules/(\d+)", "update_rule"),
    ("DELETE", r"/api/rules/(\d+)", "delete_rule"),
    ("POST", r"/api/policy", "set_policy"),
    ("POST", r"/api/analyze", "analyze"),
    ("POST", r"/api/decisions/(\d+)/error", "mark_error"),
    ("POST", r"/api/simulate", "simulate"),
    ("POST", r"/api/train", "train"),
    ("GET", r"/api/job", "job"),
    ("GET", r"/api/memory", "memory"),
    ("GET", r"/api/hands/(\d+)", "hand"),
    ("GET", r"/api/stats", "stats"),
    ("GET", r"/api/proposals", "proposals"),
    ("POST", r"/api/proposals/(\d+)/(accept|reject)", "resolve_proposal"),
]


def make_handler(app):
    class Handler(BaseHTTPRequestHandler):
        # HTTP/1.1: el cliente cierra la conexión. Con HTTP/1.0 el servidor cierra primero y en Windows
        # ~45% de las respuestas de más de 64 KB llegaban cortadas (reset), medido en la auditoría.
        protocol_version = "HTTP/1.1"
        timeout = 30  # conexiones keep-alive inactivas se liberan

        def log_message(self, fmt, *args):
            pass  # sin ruido en la terminal

        def _send(self, status, payload, ctype="application/json; charset=utf-8"):
            data = payload if isinstance(payload, bytes) else json.dumps(payload, ensure_ascii=False, default=str).encode()
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def _forbidden(self, method):
            """Solo se aceptan peticiones dirigidas a localhost y, si cambian datos, del propio panel."""
            host = (self.headers.get("Host") or "").rsplit(":", 1)[0].strip("[]").lower()
            if host not in LOCAL_HOSTS:  # protege contra DNS rebinding
                return 403, "Host no permitido"
            if method != "GET":
                origin = self.headers.get("Origin")
                if origin and urlparse(origin).netloc.lower() != (self.headers.get("Host") or "").lower():
                    return 403, "Origen no permitido"  # otra web no puede dar órdenes al panel (CSRF)
                if not (self.headers.get("Content-Type") or "").startswith("application/json"):
                    return 415, "Se requiere Content-Type: application/json"
                if int(self.headers.get("Content-Length") or 0) > MAX_BODY:
                    return 413, "Petición demasiado grande"
            return None

        def _dispatch(self, method):
            url = urlparse(self.path)
            blocked = self._forbidden(method)
            if blocked:
                length = int(self.headers.get("Content-Length") or 0)
                if length <= MAX_BODY:
                    self.rfile.read(length)  # se descarta para que la respuesta llegue limpia
                else:
                    self.close_connection = True  # no se lee un cuerpo enorme: se cierra la conexión
                return self._send(blocked[0], {"error": blocked[1]})
            if method == "GET" and not url.path.startswith("/api/"):
                return self._static(url.path)
            for m, pattern, name in ROUTES:
                match = re.fullmatch(pattern, url.path)
                if m == method and match:
                    try:
                        length = int(self.headers.get("Content-Length") or 0)
                        body = json.loads(self.rfile.read(length) or b"{}") if length else {}
                        if not isinstance(body, dict):
                            raise ValueError("El cuerpo debe ser un objeto JSON")
                        args = [int(g) if g.isdigit() else g for g in match.groups()]
                        return self._send(200, getattr(app, name)(parse_qs(url.query), body, *args))
                    except Busy as exc:
                        return self._send(409, {"error": str(exc)})
                    except TableBusy as exc:
                        return self._send(409, {"error": str(exc)})
                    except KeyError as exc:
                        return self._send(404, {"error": str(exc).strip("'\"")})
                    except (ValueError, TypeError, json.JSONDecodeError) as exc:
                        return self._send(400, {"error": str(exc)})
                    except Exception as exc:
                        traceback.print_exc()
                        return self._send(500, {"error": f"Error interno: {exc}"})
            self._send(404, {"error": "Ruta no encontrada"})

        def _static(self, path):
            if path.startswith("/sala"):  # la sala de jugadores vive en el servidor online
                return self._send(200, SALA_MOVED.encode(), "text/html; charset=utf-8")
            rel = "index.html" if path in ("", "/") else path.lstrip("/")
            target = (STATIC / rel).resolve()
            if target.is_dir():  # /sala/ -> /sala/index.html
                target = target / "index.html"
            if STATIC.resolve() not in target.parents or not target.is_file():
                return self._send(404, {"error": "No encontrado"})
            ctype = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
            if ctype.startswith("text/") or ctype.endswith("javascript"):
                ctype += "; charset=utf-8"
            self._send(200, target.read_bytes(), ctype)

        def do_GET(self):
            self._dispatch("GET")

        def do_POST(self):
            self._dispatch("POST")

        def do_DELETE(self):
            self._dispatch("DELETE")

    return Handler


class _Server(ThreadingHTTPServer):
    def handle_error(self, request, client_address):
        # con conexiones keep-alive, que el navegador cierre una de golpe es normal: no es un error
        if isinstance(sys.exc_info()[1], (ConnectionResetError, ConnectionAbortedError, BrokenPipeError)):
            return
        super().handle_error(request, client_address)


def serve(db_path=DEFAULT_DB, host="127.0.0.1", port=8000):
    app = App(db_path)
    server = _Server((host, port), make_handler(app))
    return app, server
