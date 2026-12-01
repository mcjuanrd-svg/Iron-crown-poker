"""Moderación: filtro del chat, bloqueos, denuncias, silencios y suspensiones, y detección de traspaso de fichas.

Las herramientas del moderador son de línea de comandos (sin ruta web):
    python -m poker_ai.online.moderation reports
    python -m poker_ai.online.moderation resolve 12 --note "Aviso enviado"
    python -m poker_ai.online.moderation mute 7 --hours 24 --reason "Insultos"
    python -m poker_ai.online.moderation suspend 7 --days 7 --reason "Multicuenta"
    python -m poker_ai.online.moderation unsuspend 7
    python -m poker_ai.online.moderation audit 7
    python -m poker_ai.online.moderation flows
"""
import argparse
import datetime
import re
import unicodedata

from . import audit, db

MAX_CHAT = 200
REPORT_REASONS = {"chat": "Lenguaje en el chat", "cheating": "Trampas o colusión", "name": "Nombre ofensivo",
                  "other": "Otro motivo"}
# shortcut: lista corta de ejemplo; el operador debe ampliarla por idioma y mercado (data/chat_blocklist.txt)
DEFAULT_BLOCKLIST = {"idiota", "imbecil", "gilipollas", "cabron", "puta", "mierda", "subnormal", "retrasado",
                     "idiot", "stupid", "fuck", "bitch"}
LINK_RE = re.compile(r"(https?://|www\.|\b[a-z0-9-]+\.(com|net|org|io|es|me|ly|gg)\b)", re.IGNORECASE)


class ModerationError(ValueError):
    pass


def _now():
    return datetime.datetime.now(datetime.timezone.utc)


def _fold(text):
    t = unicodedata.normalize("NFD", text.lower())
    return "".join(c for c in t if unicodedata.category(c) != "Mn")


def load_blocklist(path):
    words = set(DEFAULT_BLOCKLIST)
    try:
        with open(path, encoding="utf-8") as f:
            words |= {_fold(w.strip()) for w in f if w.strip() and not w.startswith("#")}
    except FileNotFoundError:
        pass
    return words


def clean_chat(text, blocklist):
    """Devuelve (texto limpio, motivo de rechazo o None). Enlaces: rechazados. Insultos: tapados con ***."""
    text = "".join(c for c in (text or "") if unicodedata.category(c)[0] != "C").strip()  # sin caracteres de control
    if not text:
        return None, "Mensaje vacío"
    if len(text) > MAX_CHAT:
        return None, f"Máximo {MAX_CHAT} caracteres"
    if LINK_RE.search(text):
        return None, "No se permiten enlaces en el chat"
    words = re.split(r"(\W+)", text)
    masked = ["*" * len(w) if _fold(w) in blocklist else w for w in words]
    return "".join(masked), None


# ---------------------------------------------------------------- estado de una cuenta
def sanctions(conn, user_id):
    row = conn.execute("SELECT banned_until, ban_reason, chat_muted_until FROM users WHERE id = ?", (user_id,)).fetchone()
    now = _now().isoformat()
    banned = bool(row and row["banned_until"] and row["banned_until"] > now)
    muted = bool(row and row["chat_muted_until"] and row["chat_muted_until"] > now)
    return {"banned": banned, "banned_until": row["banned_until"] if banned else None,
            "ban_reason": row["ban_reason"] if banned else None,
            "muted": muted, "muted_until": row["chat_muted_until"] if muted else None}


def blocked_by(conn, user_id):
    """Personas que este usuario ha bloqueado (no ve su chat)."""
    return {r[0] for r in conn.execute("SELECT blocked_user_id FROM blocks WHERE user_id = ?", (user_id,))}


def block(conn, user_id, other_id):
    if user_id == other_id:
        raise ModerationError("No puedes bloquearte a ti mismo")
    if not conn.execute("SELECT 1 FROM users WHERE id = ?", (other_id,)).fetchone():
        raise ModerationError("Ese jugador no existe")
    conn.execute("INSERT OR IGNORE INTO blocks (user_id, blocked_user_id) VALUES (?, ?)", (user_id, other_id))
    audit.log(conn, "user.block", actor_user_id=user_id, target_user_id=other_id)


def unblock(conn, user_id, other_id):
    conn.execute("DELETE FROM blocks WHERE user_id = ? AND blocked_user_id = ?", (user_id, other_id))
    audit.log(conn, "user.unblock", actor_user_id=user_id, target_user_id=other_id)


def report(conn, reporter_id, target_id, reason, details=None, message_id=None, table_id=None):
    if reason not in REPORT_REASONS:
        raise ModerationError("Motivo de denuncia desconocido")
    if reporter_id == target_id:
        raise ModerationError("No puedes denunciarte a ti mismo")
    if not conn.execute("SELECT 1 FROM users WHERE id = ?", (target_id,)).fetchone():
        raise ModerationError("Ese jugador no existe")
    if message_id is not None and not conn.execute(
            "SELECT 1 FROM chat_messages WHERE id = ? AND user_id = ?", (message_id, target_id)).fetchone():
        raise ModerationError("Ese mensaje no es de ese jugador")
    rid = conn.execute("INSERT INTO reports (reporter_id, target_user_id, reason, details, message_id, table_id)"
                       " VALUES (?, ?, ?, ?, ?, ?)",
                       (reporter_id, target_id, reason, (details or "")[:500], message_id, table_id)).lastrowid
    audit.log(conn, "report.created", actor_user_id=reporter_id, target_user_id=target_id, table_id=table_id,
              details={"report_id": rid, "reason": reason})
    return rid


# ---------------------------------------------------------------- acciones del moderador
def mute(conn, user_id, hours, reason):
    until = (_now() + datetime.timedelta(hours=hours)).isoformat()
    conn.execute("UPDATE users SET chat_muted_until = ? WHERE id = ?", (until, user_id))
    audit.log(conn, "mod.mute", actor="operator", target_user_id=user_id, details={"until": until, "reason": reason})
    return until


def suspend(conn, user_id, days, reason):
    until = (_now() + datetime.timedelta(days=days)).isoformat()
    conn.execute("UPDATE users SET banned_until = ?, ban_reason = ? WHERE id = ?", (until, reason, user_id))
    conn.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))  # cierra todas sus sesiones
    audit.log(conn, "mod.suspend", actor="operator", target_user_id=user_id, details={"until": until, "reason": reason})
    return until


def unsuspend(conn, user_id):
    conn.execute("UPDATE users SET banned_until = NULL, ban_reason = NULL WHERE id = ?", (user_id,))
    audit.log(conn, "mod.unsuspend", actor="operator", target_user_id=user_id)


def hide_message(conn, message_id, reason):
    conn.execute("UPDATE chat_messages SET hidden = 1 WHERE id = ?", (message_id,))
    audit.log(conn, "mod.hide_message", actor="operator", details={"message_id": message_id, "reason": reason})


def resolve(conn, report_id, status, note):
    if status not in ("resolved", "dismissed"):
        raise ModerationError("Estado: resolved o dismissed")
    conn.execute("UPDATE reports SET status = ?, resolution = ?, resolved_at = CURRENT_TIMESTAMP WHERE id = ?",
                 (status, note, report_id))
    audit.log(conn, "mod.report_resolved", actor="operator", details={"report_id": report_id, "status": status, "note": note})


def open_reports(conn):
    return [dict(r) for r in conn.execute(
        "SELECT r.*, u.display_name AS target_name, m.text AS message FROM reports r JOIN users u ON u.id = r.target_user_id"
        " LEFT JOIN chat_messages m ON m.id = r.message_id WHERE r.status = 'open' ORDER BY r.id")]


def chip_flows(conn, min_hands=5, min_share=0.6, min_chips=2000):
    """Parejas de personas donde las fichas van casi siempre en un sentido cuando juegan juntas (posible traspaso).

    Aproximación: en cada mano compartida, lo que pierde una persona se atribuye a quien gana. Es una señal para
    revisar, no una prueba: puede ser simplemente que una juega mucho mejor.
    """
    rows = conn.execute(
        "SELECT a.user_id AS loser, b.user_id AS winner, COUNT(*) AS hands, SUM(MIN(-a.net, b.net)) AS chips"
        " FROM hand_players a JOIN hand_players b ON a.hand_id = b.hand_id AND a.user_id != b.user_id"
        " WHERE a.net < 0 AND b.net > 0 GROUP BY a.user_id, b.user_id").fetchall()
    shared = {(min(r[0], r[1]), max(r[0], r[1])): r[2] for r in conn.execute(
        "SELECT a.user_id, b.user_id, COUNT(*) FROM hand_players a JOIN hand_players b"
        " ON a.hand_id = b.hand_id AND a.user_id < b.user_id GROUP BY a.user_id, b.user_id")}
    flags = []
    for r in rows:
        together = shared.get((min(r["loser"], r["winner"]), max(r["loser"], r["winner"])), 0)
        if r["hands"] >= min_hands and together and r["hands"] / together >= min_share and r["chips"] >= min_chips:
            flags.append({"from_user": r["loser"], "to_user": r["winner"], "hands": r["hands"],
                          "shared_hands": together, "chips": r["chips"]})
    return sorted(flags, key=lambda f: -f["chips"])


# ---------------------------------------------------------------- línea de comandos
def main(argv=None):
    ap = argparse.ArgumentParser(description="Moderación de Reyes Poker")
    ap.add_argument("--online-db", default=str(db.DEFAULT_ONLINE_DB))
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("reports", help="denuncias abiertas")
    r = sub.add_parser("resolve", help="cerrar una denuncia")
    r.add_argument("report_id", type=int)
    r.add_argument("--dismiss", action="store_true")
    r.add_argument("--note", required=True)
    m = sub.add_parser("mute", help="silenciar el chat de un usuario")
    m.add_argument("user_id", type=int)
    m.add_argument("--hours", type=float, default=24)
    m.add_argument("--reason", required=True)
    s = sub.add_parser("suspend", help="suspender una cuenta (cierra sus sesiones)")
    s.add_argument("user_id", type=int)
    s.add_argument("--days", type=float, default=7)
    s.add_argument("--reason", required=True)
    u = sub.add_parser("unsuspend")
    u.add_argument("user_id", type=int)
    h = sub.add_parser("hide", help="ocultar un mensaje del chat")
    h.add_argument("message_id", type=int)
    h.add_argument("--reason", required=True)
    a = sub.add_parser("audit", help="registro de auditoría de un usuario (o general)")
    a.add_argument("user_id", type=int, nargs="?")
    sub.add_parser("flows", help="posibles traspasos de fichas entre cuentas")
    args = ap.parse_args(argv)
    db.init(args.online_db)

    with db.transaction(args.online_db) as conn:
        if args.cmd == "reports":
            rows = open_reports(conn)
            print("No hay denuncias abiertas." if not rows else "")
            for x in rows:
                print(f"#{x['id']} {x['created_at']} · {REPORT_REASONS[x['reason']]} · contra {x['target_name']} (id {x['target_user_id']})"
                      f" · mesa {x['table_id'] or '-'}\n    {x['details'] or ''} {('· mensaje: ' + x['message']) if x['message'] else ''}")
        elif args.cmd == "resolve":
            resolve(conn, args.report_id, "dismissed" if args.dismiss else "resolved", args.note)
            print("Denuncia cerrada.")
        elif args.cmd == "mute":
            print(f"Chat silenciado hasta {mute(conn, args.user_id, args.hours, args.reason)}.")
        elif args.cmd == "suspend":
            print(f"Cuenta suspendida hasta {suspend(conn, args.user_id, args.days, args.reason)}; sesiones cerradas."
                  " Si está en una mesa, se le retira al terminar la mano (la sala lo comprueba en cada acción).")
        elif args.cmd == "unsuspend":
            unsuspend(conn, args.user_id)
            print("Suspensión retirada.")
        elif args.cmd == "hide":
            hide_message(conn, args.message_id, args.reason)
            print("Mensaje ocultado.")
        elif args.cmd == "audit":
            for e in audit.recent(conn, args.user_id):
                print(f"{e['at']} {e['actor']:<8} {e['event']:<22} user={e['actor_user_id']} target={e['target_user_id']}"
                      f" mesa={e['table_id']} {e['details']}")
        else:
            flows = chip_flows(conn)
            print("Sin señales de traspaso de fichas." if not flows else "")
            for f in flows:
                print(f"usuario {f['from_user']} -> {f['to_user']}: {f['chips']} fichas en {f['hands']} de"
                      f" {f['shared_hands']} manos compartidas")


if __name__ == "__main__":
    main()
