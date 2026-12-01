"""Estrategias aprobadas para los bots de la sala: reglas del entrenador y tablas Q, como copias congeladas.

Aprobar es un acto explícito del operador (online/botadmin.py). La copia queda en la base online y no cambia
aunque el entrenador edite sus reglas después. La sala no lee nunca la base del entrenador ni datos de usuarios.
"""
import json

from .. import memory
from ..agents import TabularQ
from ..bots import BotConfigError
from ..strategy import Rule, RuleBook
from . import db

RULE_FIELDS = ("id", "name", "description", "conditions", "action", "kind", "priority", "weight")


def approve_rules(trainer_db, online_db, ruleset_id, name, rule_ids=None):
    """Copia reglas ACTIVAS del entrenador (todas o las indicadas) a un conjunto aprobado. Devuelve cuántas."""
    with memory.connect(trainer_db) as conn:
        rules = RuleBook(conn).rules()
    if rule_ids:
        missing = set(rule_ids) - {r.id for r in rules}
        if missing:
            raise BotConfigError(f"Reglas inexistentes o desactivadas: {sorted(missing)}")
        rules = [r for r in rules if r.id in set(rule_ids)]
    if not rules:
        raise BotConfigError("No hay reglas activas que aprobar")
    snapshot = [{f: getattr(r, f) for f in RULE_FIELDS} for r in rules]
    with db.transaction(online_db) as conn:
        conn.execute("INSERT OR REPLACE INTO rulesets (id, name, rules, source) VALUES (?, ?, ?, ?)",
                     (ruleset_id, name, json.dumps(snapshot, ensure_ascii=False), f"entrenador:{trainer_db}"))
    return len(snapshot)


def approve_qtable(path, online_db, table_id, name):
    table = TabularQ.load(path)
    if not table.q:
        raise BotConfigError(f"La tabla Q {path} está vacía o es de otra versión del estado")
    with db.transaction(online_db) as conn:
        conn.execute("INSERT OR REPLACE INTO qtables (id, name, data, source) VALUES (?, ?, ?, ?)",
                     (table_id, name, table.dumps(), f"archivo:{path}"))
    return len(table.q)


def load_approved(online_db):
    """({ruleset_id: [Rule]}, {qtable_id: TabularQ}) desde la base online."""
    with db.connect(online_db) as conn:
        rulesets = {r["id"]: [Rule(**rule) for rule in json.loads(r["rules"])]
                    for r in conn.execute("SELECT id, rules FROM rulesets")}
        qtables = {r["id"]: TabularQ.loads(r["data"]) for r in conn.execute("SELECT id, data FROM qtables")}
    return rulesets, qtables
