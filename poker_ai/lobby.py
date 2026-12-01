"""Catálogo del lobby de Reyes Poker: modalidades, mesas y niveles de dificultad de los bots.

Las mesas son definiciones fijas (economía del PLAN_SALA_SOCIAL.md §9). La ocupación es real: sale de la mesa
que está en juego en el servidor, nunca de cifras inventadas.
"""

CATEGORIES = [
    {"id": "cash", "name": "Péndulo", "kind": "Cash", "game": "Texas Hold'em No-Limit",
     "blurb": "Entra y sal cuando quieras. El ritmo de la mano marca el compás."},
    {"id": "omaha", "name": "Alquimia del Farol", "kind": "Omaha", "game": "Pot-Limit Omaha · 4 cartas",
     "blurb": "Cuatro cartas propias, dos se usan. Convierte una mano débil en oro."},
    {"id": "sitgo", "name": "Cuerda Floja", "kind": "Sit & Go", "game": "Texas Hold'em · 3 jugadores",
     "blurb": "Ciegas que se duplican cada 2 manos. Solo el ganador se lleva el premio."},
]

# Dificultad fija y publicada: los bots no se adaptan a quien juega contra ellos.
LEVELS = {
    1: {"name": "Contrapeso I", "label": "Principiante", "bots": ["passive", "loose"],
        "description": "Rivales pasivos que pagan a menudo y casi nunca farolean."},
    2: {"name": "Contrapeso II", "label": "Intermedio", "bots": ["tight", "aggressive", "bluffer"],
        "description": "Estilos variados: conservadores, agresivos y faroleros."},
    3: {"name": "Contrapeso III", "label": "Experto", "bots": ["engine"],
        "description": "El Cerebro de la IA: decide por equity, pot odds y valor esperado."},
}

STAKES = {"iniciacion": "Iniciación", "medio": "Medio", "alto": "Alto"}
_BLINDS = {"iniciacion": (5, 10, 200, 1000), "medio": (25, 50, 1000, 5000), "alto": (100, 200, 4000, 20000)}

VARIANT = {"cash": "holdem", "omaha": "omaha", "sitgo": "holdem"}
PRIZE_NOTE = ("El premio (3 inscripciones en fichas virtuales) se acreditará cuando exista la cartera. "
              "Por ahora el torneo se juega sin descontar ni pagar fichas.")


def _table(tid, category, stakes, level, seats):
    sb, bb, lo, hi = _BLINDS[stakes]
    return {"id": tid, "category": category, "stakes": stakes, "stakes_name": STAKES[stakes],
            "small_blind": sb, "big_blind": bb, "min_buy_in": lo, "max_buy_in": hi,
            "seats": seats, "level": level, "playable": True, "pending_reason": None,
            "variant": VARIANT[category], "mode": "cash"}


TABLES = [
    _table("cash-1", "cash", "iniciacion", 1, 6), _table("cash-2", "cash", "iniciacion", 2, 6),
    _table("cash-3", "cash", "medio", 2, 6), _table("cash-4", "cash", "medio", 3, 6),
    _table("cash-5", "cash", "alto", 2, 6), _table("cash-6", "cash", "alto", 3, 6),
    _table("omaha-1", "omaha", "iniciacion", 1, 6), _table("omaha-2", "omaha", "medio", 2, 6),
    _table("omaha-3", "omaha", "alto", 2, 6),  # el Cerebro (nivel III) solo juega Hold'em
]
# Sit & Go: inscripción en fichas virtuales, stack de 500, ciegas 10/20 dobles cada 2 manos, premio = 3 inscripciones.
for _i, (_fee, _lvl) in enumerate(((500, 1), (2000, 2), (10000, 3)), start=1):
    TABLES.append({"id": f"sitgo-{_i}", "category": "sitgo", "stakes": None, "stakes_name": f"Inscripción {_fee:,}".replace(",", "."),
                   "small_blind": 10, "big_blind": 20, "min_buy_in": _fee, "max_buy_in": _fee, "seats": 3,
                   "level": _lvl, "playable": True, "pending_reason": None, "variant": "holdem",
                   "mode": "sitgo", "starting_stack": 500, "prize": 3 * _fee, "prize_note": PRIZE_NOTE})
TABLE_BY_ID = {t["id"]: t for t in TABLES}


def bot_profiles(table, assignments=None):
    """Bot de cada asiento libre. assignments: {catalog_id: [bot_id, ...]} del operador (data/bots.json);
    si la mesa no tiene asignación propia, se reparten los bots de su nivel."""
    styles = (assignments or {}).get(table["id"]) or LEVELS[table["level"]]["bots"]
    return [styles[i % len(styles)] for i in range(table["seats"] - 1)]


def catalog(live=None):
    """Lobby completo. live: estado de la mesa en juego (o None) para la ocupación real."""
    tables = []
    for t in TABLES:
        here = bool(live and live.get("table_id") == t["id"] and live.get("status") != "error")
        humans = 1 if here else 0
        bots = t["seats"] - 1 if here else 0
        tables.append({**t, "level_name": LEVELS[t["level"]]["name"], "level_label": LEVELS[t["level"]]["label"],
                       "humans": humans, "bots": bots, "occupied": humans + bots,
                       "open": t["seats"] - humans - bots, "you_are_seated": here})
    return {"categories": CATEGORIES, "levels": LEVELS, "stakes": STAKES, "tables": tables}


def validate_join(table_id, buy_in):
    """Devuelve la mesa si se puede entrar con ese buy-in; si no, ValueError con el motivo."""
    table = TABLE_BY_ID.get(table_id)
    if table is None:
        raise KeyError(f"No existe la mesa {table_id!r}")
    if not table["playable"]:
        raise ValueError(table["pending_reason"])
    if table["variant"] == "omaha" and "engine" in bot_profiles(table):
        raise ValueError("El Cerebro solo juega Hold'em")  # defensa: ninguna mesa de Omaha debe usarlo
    if not table["min_buy_in"] <= buy_in <= table["max_buy_in"]:
        raise ValueError(f"El buy-in debe estar entre {table['min_buy_in']} y {table['max_buy_in']} fichas")
    return table
