"""Cartera de fichas virtuales: libro contable de movimientos inmutables.

Las fichas no tienen valor real: no se retiran, no se canjean y no se transfieren entre usuarios
(no existe ninguna operación que mueva fichas de un usuario a otro).
"""
import datetime

WELCOME_BONUS = 10_000
DAILY_BONUS = 1_000
RESCUE_BONUS = 2_000
RESCUE_BELOW = 200          # el rescate solo se puede pedir con menos de 200 fichas (y sin estar en una mesa)

# Tipos de movimiento: todo lo que entra o sale de una cartera tiene un motivo explícito.
KINDS = {
    "welcome": "Fichas de bienvenida", "daily_bonus": "Bono diario", "rescue": "Rescate de fichas",
    "buy_in": "Entrada en mesa", "cash_out": "Salida de mesa", "sitgo_fee": "Inscripción Sit & Go",
    "sitgo_refund": "Reembolso de inscripción", "sitgo_prize": "Premio Sit & Go (fichas virtuales)",
    "cosmetic": "Compra de cosmético", "purchase": "Paquete de fichas", "purchase_refund": "Reembolso de paquete",
}


class InsufficientChips(ValueError):
    pass


def balance(conn, user_id):
    return conn.execute("SELECT COALESCE(SUM(amount), 0) FROM ledger WHERE user_id = ?", (user_id,)).fetchone()[0]


def post(conn, user_id, amount, kind, ref=None, idem_key=None, allow_negative=False):
    """Registra un movimiento dentro de una transacción abierta (db.transaction).

    Con idem_key, repetir la misma operación no la duplica: devuelve False la segunda vez.
    Un cargo que dejaría el saldo en negativo lanza InsufficientChips. Solo el reembolso de un paquete pagado
    (allow_negative) puede dejarlo en negativo: devuelve las fichas aunque ya se hayan gastado, y con saldo
    negativo no se puede gastar hasta recuperarlo.
    """
    if not isinstance(amount, int) or amount == 0:
        raise ValueError("El movimiento debe ser un número entero distinto de cero")
    if kind not in KINDS:
        raise ValueError(f"Tipo de movimiento desconocido: {kind}")
    if idem_key and conn.execute("SELECT 1 FROM ledger WHERE user_id = ? AND idem_key = ?",
                                 (user_id, idem_key)).fetchone():
        return False
    if amount < 0 and not allow_negative and balance(conn, user_id) + amount < 0:
        raise InsufficientChips("No tienes fichas suficientes")
    conn.execute("INSERT INTO ledger (user_id, amount, kind, ref, idem_key) VALUES (?, ?, ?, ?, ?)",
                 (user_id, amount, kind, ref, idem_key))
    return True


def history(conn, user_id, limit=50):
    rows = conn.execute("SELECT id, amount, kind, ref, created_at FROM ledger WHERE user_id = ? ORDER BY id DESC LIMIT ?",
                        (user_id, limit))
    return [{**dict(r), "label": KINDS[r["kind"]]} for r in rows]


def _today():
    return datetime.datetime.now(datetime.timezone.utc).date().isoformat()


def claim_daily(conn, user_id, today=None):
    """Bono diario: una vez por día (UTC). Devuelve True si se acreditó."""
    return post(conn, user_id, DAILY_BONUS, "daily_bonus", idem_key=f"daily:{today or _today()}")


def free_chips_status(conn, user_id, today=None):
    today = today or _today()
    taken = {r[0] for r in conn.execute("SELECT idem_key FROM ledger WHERE user_id = ? AND idem_key IN (?, ?)",
                                        (user_id, f"daily:{today}", f"rescue:{today}"))}
    return {"daily_available": f"daily:{today}" not in taken, "daily_amount": DAILY_BONUS,
            "rescue_available": f"rescue:{today}" not in taken and balance(conn, user_id) < RESCUE_BELOW,
            "rescue_amount": RESCUE_BONUS, "rescue_below": RESCUE_BELOW, "welcome_amount": WELCOME_BONUS}


def claim_rescue(conn, user_id, today=None):
    """Rescate: si te quedas con menos de 200 fichas, 2.000 gratis una vez al día."""
    if balance(conn, user_id) >= RESCUE_BELOW:
        raise ValueError(f"El rescate es para saldos por debajo de {RESCUE_BELOW} fichas")
    return post(conn, user_id, RESCUE_BONUS, "rescue", idem_key=f"rescue:{today or _today()}")


def audit(conn):
    """Comprobación del libro: totales por tipo, saldos negativos y su causa. Para el operador y las pruebas."""
    by_kind = {r[0]: r[1] for r in conn.execute("SELECT kind, SUM(amount) FROM ledger GROUP BY kind")}
    negative = [dict(r) for r in conn.execute(
        "SELECT user_id, SUM(amount) AS balance FROM ledger GROUP BY user_id HAVING SUM(amount) < 0")]
    # un saldo negativo solo puede venir de un reembolso de paquete: cualquier otro caso es un error
    unexplained = [n for n in negative if not conn.execute(
        "SELECT 1 FROM ledger WHERE user_id = ? AND kind = 'purchase_refund'", (n["user_id"],)).fetchone()]
    return {"by_kind": by_kind, "total": sum(by_kind.values()), "negative_balances": negative,
            "unexplained_negative": unexplained, "ok": not unexplained}
