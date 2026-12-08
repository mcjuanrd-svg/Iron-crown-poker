"""Catálogo del lobby de Iron Crown Poker: modalidades, mesas y niveles de dificultad de los bots.

Las mesas son definiciones fijas (economía del PLAN_SALA_SOCIAL.md §9). La ocupación es real: sale de la mesa
que está en juego en el servidor, nunca de cifras inventadas.
"""

CATEGORIES = [
    {"id": "cash", "name": "Salón del Trono", "kind": "Cash", "game": "Texas Hold'em No-Limit",
     "blurb": "Entra y sal cuando quieras: la corte siempre tiene una silla libre."},
    {"id": "omaha", "name": "Alquimia del Farol", "kind": "Omaha", "game": "Pot-Limit Omaha · 4 cartas",
     "blurb": "Cuatro cartas propias, dos se usan. Convierte una mano débil en oro."},
    {"id": "sitgo", "name": "Justa Real", "kind": "Sit & Go", "game": "Texas Hold'em · 3 jugadores",
     "blurb": "Ciegas que se duplican cada 2 manos. Solo el ganador se lleva el premio."},
]

# Dificultad fija y publicada: los bots no se adaptan a quien juega contra ellos.
LEVELS = {
    1: {"name": "Escudero", "label": "Principiante", "bots": ["passive", "loose"],
        "description": "Rivales pasivos que pagan a menudo y casi nunca farolean."},
    2: {"name": "Paladín", "label": "Intermedio", "bots": ["tight", "aggressive", "bluffer"],
        "description": "Estilos variados: conservadores, agresivos y faroleros."},
    3: {"name": "Campeón", "label": "Experto", "bots": ["engine"],
        "description": "El Cerebro de la IA: decide por equity, pot odds y valor esperado."},
}

STAKES = {"iniciacion": "Iniciación", "medio": "Medio", "alto": "Alto"}
_BLINDS = {"iniciacion": (5, 10, 200, 1000), "medio": (25, 50, 1000, 5000), "alto": (100, 200, 4000, 20000)}

VARIANT = {"cash": "holdem", "omaha": "omaha", "sitgo": "holdem"}
PRIZE_NOTE = ("Un solo ganador. El premio se sortea al crear el torneo: 2× la inscripción (75 %) o 3×, 4× o 5× (25 %), "
              "en fichas virtuales que pone la sala.")


def _table(tid, category, stakes, level, seats):
    sb, bb, lo, hi = _BLINDS[stakes]
    return {"id": tid, "category": category, "stakes": stakes, "stakes_name": STAKES[stakes],
            "small_blind": sb, "big_blind": bb, "min_buy_in": lo, "max_buy_in": hi,
            "seats": seats, "level": level, "min_player_level": 1, "playable": True, "pending_reason": None,
            "variant": VARIANT[category], "mode": "cash"}


# Las seis mesas de Cash (Hold'em No-Limit): cada una con su nombre y el nivel de jugador que pide para sentarse.
# "level" es la dificultad de los bots (LEVELS); "min_player_level", el nivel del perfil (profile.py), que el servidor
# comprueba al entrar (tables.Registry.join_cash).
_CASH = (("cash-1", "Mesa del León Valiente", 100, 200, 1_000, 10_000, 1, 1),
         ("cash-2", "La Torre Real", 500, 1_000, 10_000, 100_000, 2, 3),
         ("cash-3", "El Dragón Esmeralda", 2_500, 5_000, 40_000, 300_000, 2, 8),
         ("cash-4", "Torre del Mago", 5_000, 10_000, 100_000, 1_000_000, 3, 15),
         ("cash-5", "El Salón del Rey", 25_000, 50_000, 500_000, 5_000_000, 2, 25),
         ("cash-6", "El Castillo Fantasma", 125_000, 250_000, 1_000_000, 20_000_000, 3, 40))

TABLES = [
    {"id": tid, "category": "cash", "name": name, "stakes": None, "stakes_name": name,
     "small_blind": sb, "big_blind": bb, "min_buy_in": lo, "max_buy_in": hi, "seats": 6, "level": bots,
     "min_player_level": need, "playable": True, "pending_reason": None, "variant": "holdem", "mode": "cash"}
    for tid, name, sb, bb, lo, hi, bots, need in _CASH
] + [
    _table("omaha-1", "omaha", "iniciacion", 1, 6), _table("omaha-2", "omaha", "medio", 2, 6),
    _table("omaha-3", "omaha", "alto", 2, 6),  # el Cerebro (nivel III) solo juega Hold'em
]
# Sit & Go: inscripción en fichas virtuales, stack de 500, ciegas 10/20 dobles cada 2 manos, premio de 2 a 5 inscripciones
# (el múltiplo exacto lo sortea cada torneo al crearse: tournament.draw_prize_multiplier).
for _i, (_fee, _lvl) in enumerate(((500, 1), (2000, 2), (10000, 3)), start=1):
    TABLES.append({"id": f"sitgo-{_i}", "category": "sitgo", "stakes": None, "stakes_name": f"Inscripción {_fee:,}".replace(",", "."),
                   "small_blind": 10, "big_blind": 20, "min_buy_in": _fee, "max_buy_in": _fee, "seats": 3,
                   "level": _lvl, "playable": True, "pending_reason": None, "variant": "holdem",
                   "mode": "sitgo", "min_player_level": 1, "starting_stack": 500, "prize_min": 2 * _fee, "prize_max": 5 * _fee, "prize_note": PRIZE_NOTE})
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
