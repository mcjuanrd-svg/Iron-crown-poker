"""Rueda de premios: fichas virtuales gratis cada 4 horas.

El premio se sortea en el servidor con un generador criptográficamente seguro (secrets) ANTES de que el cliente
anime nada; el cliente solo recibe el número de casilla y gira hasta ella. Las fichas son virtuales: no tienen
valor, no se retiran, no se canjean y no se transfieren.

Tabla de premios (pesos sobre 1.000.000; probabilidad = peso / 1.000.000):

    fichas      peso       probabilidad
       100   400.000       40 %
       250   250.000       25 %
       500   150.000       15 %
     1.000   100.000       10 %
     2.500    60.000        6 %
     5.000    25.000        2,5 %
    10.000    10.000        1 %
    25.000     4.000        0,4 %
   100.000       990        0,099 %
 1.000.000        10        0,001 %   (1 de cada 100.000 tiradas)

Media por tirada ≈ 861 fichas. Las casillas de la rueda tienen todas el mismo tamaño: el dibujo NO refleja la
probabilidad; la tabla de arriba, sí (se muestra en la tienda).
"""
import datetime
import re
import secrets

from . import audit, ledger

PRIZES = ((100, 400_000), (250, 250_000), (500, 150_000), (1_000, 100_000), (2_500, 60_000), (5_000, 25_000),
          (10_000, 10_000), (25_000, 4_000), (100_000, 990), (1_000_000, 10))
TOTAL_WEIGHT = sum(w for _, w in PRIZES)
assert TOTAL_WEIGHT == 1_000_000
# índice de casilla que viaja al cliente junto a las fichas; el dibujo (rueda medieval de 8 casillas) coloca cada
# premio según sus fichas (CASILLAS_RUEDA en rueda.js), así que este orden ya no decide dónde se ve
SEGMENTS = (100, 5_000, 250, 25_000, 500, 1_000_000, 1_000, 100_000, 2_500, 10_000)
assert sorted(SEGMENTS) == sorted(c for c, _ in PRIZES)
COOLDOWN = datetime.timedelta(hours=4)
REQUEST_ID = re.compile(r"^[A-Za-z0-9-]{8,64}$")
DISCLOSURE = ("Fichas virtuales sin valor monetario: no se pueden retirar, canjear por dinero ni por premios, ni "
              "transferir a otras personas. El premio lo sortea el servidor antes del giro; la animación solo lo muestra.")

_rng = secrets.SystemRandom()


class WheelError(ValueError):
    """Petición no válida (400)."""


class Cooldown(WheelError):
    """Aún no toca: next_at dice cuándo (409)."""

    def __init__(self, next_at):
        super().__init__("Todavía no puedes girar la rueda")
        self.next_at = next_at


def draw(rng=_rng):
    """Premio en fichas según la tabla de pesos. rng: cualquier objeto con randrange (en pruebas, uno con semilla)."""
    r = rng.randrange(TOTAL_WEIGHT)
    for chips, weight in PRIZES:
        if r < weight:
            return chips
        r -= weight
    raise AssertionError("la tabla de pesos no cubre el sorteo")


def odds():
    return [{"chips": c, "weight": w, "probability": w / TOTAL_WEIGHT} for c, w in PRIZES]


def _now():
    return datetime.datetime.now(datetime.timezone.utc)


def _iso(t):
    return t.astimezone(datetime.timezone.utc).isoformat(timespec="seconds")


def _last(conn, user_id):
    return conn.execute("SELECT * FROM wheel_spins WHERE user_id = ? ORDER BY spun_at DESC, id DESC LIMIT 1",
                        (user_id,)).fetchone()


def status(conn, user_id, now=None):
    now = now or _now()
    last = _last(conn, user_id)
    next_at = datetime.datetime.fromisoformat(last["spun_at"]) + COOLDOWN if last else now
    return {"available": next_at <= now, "next_at": _iso(max(next_at, now)), "server_now": _iso(now),
            "segments": list(SEGMENTS), "odds": odds(), "cooldown_hours": COOLDOWN.total_seconds() / 3600}


def spin(conn, user_id, request_id, now=None, rng=_rng):
    """Gira la rueda dentro de una transacción db.transaction (BEGIN IMMEDIATE: un escritor a la vez, así dos
    peticiones simultáneas no pueden saltarse la espera). Repetir el mismo request_id devuelve la misma tirada sin
    volver a sortear ni a acreditar. Con otro request_id antes de tiempo lanza Cooldown."""
    if not isinstance(request_id, str) or not REQUEST_ID.match(request_id):
        raise WheelError("Identificador de tirada no válido")
    now = now or _now()
    old = conn.execute("SELECT * FROM wheel_spins WHERE user_id = ? AND request_id = ?", (user_id, request_id)).fetchone()
    if old:
        return {"segment": old["segment"], "chips": old["chips"], "credited": False, "replay": True,
                **status(conn, user_id, now)}
    st = status(conn, user_id, now)
    if not st["available"]:
        raise Cooldown(st["next_at"])
    chips = draw(rng)
    segment = SEGMENTS.index(chips)
    spin_id = conn.execute("INSERT INTO wheel_spins (user_id, request_id, segment, chips, spun_at) VALUES (?, ?, ?, ?, ?)",
                           (user_id, request_id, segment, chips, _iso(now))).lastrowid
    ledger.post(conn, user_id, chips, "wheel", ref=f"rueda #{spin_id}", idem_key=f"wheel:{spin_id}")
    audit.log(conn, "wallet.wheel", actor="user", actor_user_id=user_id, details={"spin": spin_id, "chips": chips})
    return {"segment": segment, "chips": chips, "credited": True, "replay": False, **status(conn, user_id, now)}
