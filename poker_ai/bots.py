"""Catálogo de bots de la sala: un único sitio que decide qué estrategia usa cada bot.

No hay un motor de estrategia nuevo: cada bot es un agente que ya existe en el simulador.
  profile   ProfileBot (estilos del simulador; Hold'em y Omaha), con parámetros ajustables
  engine    EngineAgent: el Cerebro (equity, pot odds, EV) + un conjunto de reglas APROBADO (solo Hold'em)
  qlearning QAgent con una tabla Q APROBADA, sin explorar ni aprender en partidas reales (solo Hold'em)

Reglas y tablas Q aprobadas: son copias congeladas que el operador aprueba (online/botadmin.py). Los bots nunca
leen la base del entrenador ni datos de usuarios: así ninguna instrucción privada llega a la partida de otro.

El operador puede cambiar estilos y la asignación de bots por mesa en data/bots.json (ver load_config).
"""
import json
from pathlib import Path

from .agents import PROFILE_PARAMS, EngineAgent, ProfileBot, QAgent, TabularQ

KINDS = {"profile": {"holdem", "omaha", "omaha5"}, "engine": {"holdem"}, "qlearning": {"holdem"}}

# Identificadores = nombres de perfil del simulador, para que las mesas y el lobby sigan igual.
DEFAULT_ROSTER = {
    "passive": {"label": "Pasivo", "kind": "profile", "profile": "passive"},
    "loose": {"label": "Suelto", "kind": "profile", "profile": "loose"},
    "tight": {"label": "Conservador", "kind": "profile", "profile": "tight"},
    "aggressive": {"label": "Agresivo", "kind": "profile", "profile": "aggressive"},
    "maniac": {"label": "Muy agresivo", "kind": "profile", "profile": "maniac"},
    "bluffer": {"label": "Farolero", "kind": "profile", "profile": "bluffer"},
    "unpredictable": {"label": "Impredecible", "kind": "profile", "profile": "unpredictable"},
    "engine": {"label": "Cerebro", "kind": "engine", "iterations": 200},
}


class BotConfigError(ValueError):
    pass


def validate_entry(bot_id, entry):
    kind = entry.get("kind")
    if kind not in KINDS:
        raise BotConfigError(f"Bot {bot_id}: tipo desconocido {kind!r} (opciones: {sorted(KINDS)})")
    if not entry.get("label"):
        raise BotConfigError(f"Bot {bot_id}: falta el nombre visible (label)")
    if kind == "profile":
        if entry.get("profile") != "unpredictable" and entry.get("profile") not in PROFILE_PARAMS:
            raise BotConfigError(f"Bot {bot_id}: perfil desconocido {entry.get('profile')!r}")
        try:
            ProfileBot(entry["profile"], params=entry.get("params"))  # valida los parámetros
        except ValueError as exc:
            raise BotConfigError(f"Bot {bot_id}: {exc}")
    if kind == "engine" and not 50 <= int(entry.get("iterations", 200)) <= 3000:
        raise BotConfigError(f"Bot {bot_id}: iterations debe estar entre 50 y 3000")
    if kind == "qlearning" and not entry.get("qtable"):
        raise BotConfigError(f"Bot {bot_id}: un bot de Q-learning necesita una tabla aprobada (qtable)")


def load_config(path=None):
    """Catálogo por defecto + data/bots.json opcional: {"roster": {...}, "tables": {catalog_id: [bot_id, ...]}}."""
    roster = {k: dict(v) for k, v in DEFAULT_ROSTER.items()}
    tables = {}
    if path and Path(path).exists():
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        for bot_id, entry in (data.get("roster") or {}).items():
            roster[bot_id] = {**roster.get(bot_id, {}), **entry}
        tables = data.get("tables") or {}
    for bot_id, entry in roster.items():
        validate_entry(bot_id, entry)
    for table_id, ids in tables.items():
        if not ids or any(i not in roster for i in ids):
            raise BotConfigError(f"Mesa {table_id}: bots desconocidos {[i for i in ids if i not in roster]}")
    return {"roster": roster, "tables": tables}


def check_variant(bot_id, roster, variant):
    kind = roster[bot_id]["kind"]
    if variant not in KINDS[kind]:
        raise BotConfigError(f"El bot {roster[bot_id]['label']} ({kind}) no sabe jugar {variant}")


def build_bot(bot_id, roster, variant, rng, rulesets=None, qtables=None):
    """Crea el agente del bot. rulesets/qtables: {id: datos aprobados} (nunca datos de usuarios)."""
    if bot_id not in roster:
        raise BotConfigError(f"Bot desconocido: {bot_id}")
    entry = roster[bot_id]
    check_variant(bot_id, roster, variant)
    if entry["kind"] == "profile":
        return ProfileBot(entry["profile"], seed=rng.randrange(1_000_000_000), params=entry.get("params"))
    if entry["kind"] == "engine":
        rules = []
        if entry.get("ruleset"):
            if not rulesets or entry["ruleset"] not in rulesets:
                raise BotConfigError(f"El conjunto de reglas aprobado {entry['ruleset']!r} no existe")
            rules = rulesets[entry["ruleset"]]
        return EngineAgent(rules, iterations=int(entry.get("iterations", 200)))  # dificultad fija: sin adapt
    table = (qtables or {}).get(entry["qtable"])
    if table is None:
        raise BotConfigError(f"La tabla Q aprobada {entry['qtable']!r} no existe")
    agent = QAgent(table, epsilon=0.0, seed=rng.randrange(1_000_000_000))
    agent.learning = False  # en partidas reales no explora ni aprende
    return agent


def label(bot_id, roster=None):
    entry = (roster or DEFAULT_ROSTER).get(bot_id)
    return entry["label"] if entry else bot_id


def load_qtable(path):
    table = TabularQ.load(path)
    if not table.q:
        raise BotConfigError(f"La tabla Q {path} está vacía o es de otra versión")
    return table
