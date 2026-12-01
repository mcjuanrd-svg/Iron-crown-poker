"""Registro de auditoría del servidor: cuentas, mesas, acciones de juego, chat y moderación.

La economía tiene su propio rastro inmutable (ledger, orders, payment_events); aquí va todo lo demás.
Nunca se guardan contraseñas, tokens ni IP en claro (solo un hash con sal del servidor).
"""
import hashlib
import json
import os
import secrets

# La sal se genera una vez por instalación (data/ip_salt) para que los hashes de IP no sean reversibles por diccionario.
_SALT = None


def ip_hash(ip, data_dir):
    global _SALT
    if _SALT is None:
        path = os.path.join(data_dir, "ip_salt")
        if not os.path.exists(path):
            with open(path, "w") as f:
                f.write(secrets.token_hex(16))
        with open(path) as f:
            _SALT = f.read().strip()
    return hashlib.sha256(f"{_SALT}:{ip}".encode()).hexdigest()[:32] if ip else None


def log(conn, event, actor="user", actor_user_id=None, target_user_id=None, table_id=None, details=None, ip=None):
    conn.execute("INSERT INTO audit_log (actor, actor_user_id, event, target_user_id, table_id, details, ip_hash)"
                 " VALUES (?, ?, ?, ?, ?, ?, ?)",
                 (actor, actor_user_id, event, target_user_id, table_id,
                  json.dumps(details or {}, ensure_ascii=False, default=str), ip))


def recent(conn, user_id=None, limit=50):
    if user_id is None:
        rows = conn.execute("SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (limit,))
    else:
        rows = conn.execute("SELECT * FROM audit_log WHERE actor_user_id = ? OR target_user_id = ? ORDER BY id DESC LIMIT ?",
                            (user_id, user_id, limit))
    return [dict(r) for r in rows]
