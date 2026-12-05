"""Cuentas: invitados y usuarios registrados, contraseñas con scrypt, sesiones con token opaco."""
import datetime
import hashlib
import hmac
import re
import secrets

from . import ledger

SESSION_DAYS = 30
USERNAME_RE = re.compile(r"^[A-Za-z0-9_]{3,20}$")
_SCRYPT = {"n": 2 ** 14, "r": 8, "p": 1, "dklen": 32}


class AuthError(ValueError):
    pass


def hash_password(password):
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, **_SCRYPT)
    return f"scrypt${salt.hex()}${digest.hex()}"


def verify_password(password, stored):
    try:
        _, salt, digest = stored.split("$")
    except (AttributeError, ValueError):
        return False
    candidate = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), **_SCRYPT)
    return hmac.compare_digest(candidate.hex(), digest)


def _now():
    return datetime.datetime.now(datetime.timezone.utc)


MAX_ACCOUNTS_PER_CONNECTION_DAY = 5  # evita fabricar cuentas en serie para acumular fichas gratis


def _create(conn, username, display_name, password_hash, is_guest, ip_hash=None, per_day=MAX_ACCOUNTS_PER_CONNECTION_DAY):
    if ip_hash and per_day and conn.execute(
            "SELECT COUNT(*) FROM users WHERE created_ip_hash = ? AND created_at > datetime('now', '-1 day')",
            (ip_hash,)).fetchone()[0] >= per_day:
        raise AuthError("Se han creado demasiadas cuentas desde esta conexión hoy. Inténtalo mañana.")
    user_id = conn.execute(
        "INSERT INTO users (username, display_name, password_hash, is_guest, age_confirmed_at, created_ip_hash)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        (username, display_name, password_hash, int(is_guest), _now().isoformat(), ip_hash)).lastrowid
    ledger.post(conn, user_id, ledger.WELCOME_BONUS, "welcome", idem_key="welcome")
    return user_id


def create_guest(conn, ip_hash=None, per_day=MAX_ACCOUNTS_PER_CONNECTION_DAY):
    return _create(conn, None, f"Invitado {secrets.randbelow(9000) + 1000}", None, True, ip_hash, per_day)


def register(conn, username, password, ip_hash=None, per_day=MAX_ACCOUNTS_PER_CONNECTION_DAY):
    if not USERNAME_RE.match(username or ""):
        raise AuthError("El usuario debe tener de 3 a 20 letras, números o guiones bajos")
    if username.lower().startswith(("bot", "ia_", "ai_")):  # nadie puede hacerse pasar por un bot (ni al revés)
        raise AuthError("Ese nombre está reservado para los bots")
    if len(password or "") < 10:
        raise AuthError("La contraseña debe tener al menos 10 caracteres")
    if conn.execute("SELECT 1 FROM users WHERE username = ?", (username,)).fetchone():
        raise AuthError("Ese nombre de usuario ya existe")
    return _create(conn, username, username, hash_password(password), False, ip_hash, per_day)


# hash fijo para gastar el mismo tiempo cuando el usuario no existe (no revela qué usuarios existen)
_DUMMY_HASH = hash_password(secrets.token_hex(8))


def login(conn, username, password):
    row = conn.execute("SELECT id, password_hash FROM users WHERE username = ? AND is_guest = 0",
                       (username or "",)).fetchone()
    ok = verify_password(password or "", row["password_hash"] if row else _DUMMY_HASH)
    if not row or not ok:
        raise AuthError("Usuario o contraseña incorrectos")
    return row["id"]


def _token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def new_session(conn, user_id):
    token = secrets.token_urlsafe(32)
    expires = (_now() + datetime.timedelta(days=SESSION_DAYS)).isoformat()
    conn.execute("INSERT INTO sessions (token_hash, user_id, expires_at) VALUES (?, ?, ?)",
                 (_token_hash(token), user_id, expires))
    return token


def user_for_token(conn, token):
    if not token:
        return None
    row = conn.execute(
        "SELECT u.id, u.username, u.display_name, u.is_guest, u.avatar, s.expires_at FROM sessions s"
        " JOIN users u ON u.id = s.user_id WHERE s.token_hash = ?", (_token_hash(token),)).fetchone()
    if not row or row["expires_at"] < _now().isoformat():
        return None
    return {"id": row["id"], "username": row["username"], "display_name": row["display_name"],
            "is_guest": bool(row["is_guest"]), "avatar": row["avatar"]}


def end_session(conn, token):
    conn.execute("DELETE FROM sessions WHERE token_hash = ?", (_token_hash(token or ""),))
