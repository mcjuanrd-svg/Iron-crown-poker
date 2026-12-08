# Herramientas SOLO de desarrollo: dejar la cuenta con la que pruebas en un nivel y saldo fijos (fichas virtuales).
# Apagado salvo que el operador arranque su servidor con POKER_DEV_TOOLS=1, y aun así solo responde a peticiones
# desde el propio ordenador (127.0.0.1 / ::1). En un servidor normal no existe para los jugadores.
import os

from . import accounts, audit, ledger, profile

TEST_LEVEL, TEST_BALANCE = 101, 100_000_000
LOOPBACK = {"127.0.0.1", "::1", "localhost"}


def enabled(client_host):
    return os.environ.get("POKER_DEV_TOOLS") == "1" and client_host in LOOPBACK


def set_test_account(conn, user_id, level=TEST_LEVEL, balance=TEST_BALANCE):
    """En una transacción abierta: nivel `level` (progreso 0) y saldo exacto `balance` vía un movimiento dev_adjust.
    Repetirlo no suma nada: siempre deja los mismos valores."""
    antes = {"nivel": profile.level_of(conn, user_id), "saldo": ledger.balance(conn, user_id)}
    conn.execute("UPDATE users SET level = ?, level_progress = 0 WHERE id = ?", (level, user_id))
    diferencia = balance - antes["saldo"]
    if diferencia:
        ledger.post(conn, user_id, diferencia, "dev_adjust", ref="cuenta de pruebas", allow_negative=diferencia < 0)
    audit.log(conn, "dev.test_account", actor="operator", target_user_id=user_id,
              details={"antes": antes, "nivel": level, "saldo": balance})
    despues = {"nivel": profile.level_of(conn, user_id), "saldo": ledger.balance(conn, user_id)}
    assert despues == {"nivel": level, "saldo": balance}, despues
    return antes, despues


DEV_USERNAME = "desarrollo"


def dev_account(conn):
    """En una transacción abierta: la cuenta «Desarrollo» del botón de la pantalla de entrada (se crea la primera vez,
    sin contraseña: no se puede entrar en ella de otra forma), con nivel y saldo de pruebas. Si alguien registró ese
    nombre con contraseña, es de esa persona: no se toca."""
    row = conn.execute("SELECT id, password_hash FROM users WHERE username = ?", (DEV_USERNAME,)).fetchone()
    if row and row["password_hash"]:
        raise accounts.AuthError("El nombre «desarrollo» ya es de una cuenta normal")
    user_id = row["id"] if row else accounts._create(conn, DEV_USERNAME, "Desarrollo", None, False, per_day=0)
    set_test_account(conn, user_id)
    return user_id
