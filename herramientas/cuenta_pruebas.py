# Solo desarrollo: deja UNA cuenta de pruebas con el nivel y el saldo (fichas virtuales) que indiques.
# No es una función del juego: no hay ningún endpoint ni botón que lo haga; solo se lanza a mano en la máquina
# del operador contra su propia base de datos. Toca únicamente la cuenta del --id dado; el saldo se ajusta con un
# movimiento "dev_adjust" en el libro (queda trazado) y el cambio se apunta en el registro de auditoría.
# Uso: python herramientas/cuenta_pruebas.py --db data/online.db --id 2 --nivel 101 --saldo 100000000 --confirmar
# Entrar sin contraseña: --sesion-de N hace que el navegador que hoy está como invitado N pase a ser la cuenta --id
# (mueve sus sesiones; la cuenta N y sus fichas no cambian). Ej.: --id 2 --sesion-de 3 --confirmar
import argparse, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from poker_ai.online import audit, db, devtools, ledger, profile  # noqa: E402


def ajustar(path, user_id, nivel, saldo):
    with db.transaction(path) as conn:
        u = conn.execute("SELECT id, display_name FROM users WHERE id = ?", (user_id,)).fetchone()
        if not u:
            raise SystemExit(f"No existe la cuenta {user_id}")
        return (u["display_name"], *devtools.set_test_account(conn, user_id, nivel, saldo))


def pasar_sesiones(path, de, a):
    """Las sesiones abiertas del invitado `de` pasan a la cuenta `a`: ese navegador entra en `a` al recargar."""
    with db.transaction(path) as conn:
        origen = conn.execute("SELECT display_name, is_guest FROM users WHERE id = ?", (de,)).fetchone()
        destino = conn.execute("SELECT display_name FROM users WHERE id = ?", (a,)).fetchone()
        if not origen or not destino or de == a:
            raise SystemExit("Cuentas no válidas")
        if not origen["is_guest"]:
            raise SystemExit("Solo se toman sesiones de una cuenta de invitado")
        n = conn.execute("UPDATE sessions SET user_id = ? WHERE user_id = ?", (a, de)).rowcount
        audit.log(conn, "dev.session_moved", actor="operator", target_user_id=a, details={"de": de, "sesiones": n})
        return origen["display_name"], destino["display_name"], n


if __name__ == "__main__":
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("--db", required=True); a.add_argument("--id", type=int, required=True)
    a.add_argument("--nivel", type=int); a.add_argument("--saldo", type=int)
    a.add_argument("--sesion-de", type=int, help="id del invitado cuyo navegador pasa a la cuenta --id")
    a.add_argument("--confirmar", action="store_true", help="sin esto solo enseña la cuenta, no cambia nada")
    p = a.parse_args()
    if p.sesion_de is None and (p.nivel is None or p.saldo is None):
        raise SystemExit("Indica --nivel y --saldo, o --sesion-de")
    if p.nivel is not None and p.nivel < 1 or p.saldo is not None and p.saldo < 0:
        raise SystemExit("nivel ≥ 1 y saldo ≥ 0")
    if not p.confirmar:
        with db.connect(p.db) as conn:
            u = conn.execute("SELECT display_name FROM users WHERE id = ?", (p.id,)).fetchone()
            print("cuenta:", u and u["display_name"], "| nivel", profile.level_of(conn, p.id), "| saldo", ledger.balance(conn, p.id))
            for r in conn.execute("SELECT u.id, u.display_name, COUNT(s.token_hash) FROM users u"
                                  " LEFT JOIN sessions s ON s.user_id = u.id WHERE u.is_guest = 1 GROUP BY u.id"):
                print(f"  invitado {r[0]}: {r[1]} ({r[2]} sesiones abiertas)")
        print("(añade --confirmar para aplicar)"); raise SystemExit
    if p.nivel is not None:
        nombre, antes, despues = ajustar(p.db, p.id, p.nivel, p.saldo)
        print(f"{nombre}: {antes} -> {despues}")
    if p.sesion_de is not None:
        de, a, n = pasar_sesiones(p.db, p.sesion_de, p.id)
        print(f"{n} sesiones de «{de}» pasan a «{a}»: recarga la página en ese navegador")
