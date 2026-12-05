"""Instrucciones del entrenador en lenguaje natural -> reglas estructuradas, persistentes y aplicables.

Tipos de regla (de mayor a menor autoridad):
  mandatory     obligatoria: fuerza o prohíbe acciones sin importar el EV
  preference    preferencia del entrenador: inclina la decisión si el EV es cercano
  experimental  se prueba con la mitad de peso para medir si funciona
La "recomendación matemática" es la base del motor (EV puro) y siempre se muestra aparte.
"""
import json
import re
import unicodedata
from dataclasses import dataclass, field

from . import analysis as A
from .engine import Action

KINDS = ("mandatory", "preference", "experimental")
KIND_RANK = {"mandatory": 3, "preference": 2, "experimental": 1}
KIND_WEIGHT = {"mandatory": 3.0, "preference": 1.0, "experimental": 0.5}
KIND_NAMES = {"mandatory": "obligatoria", "preference": "preferencia", "experimental": "experimental"}
POLICIES = ("ask", "priority", "newest")

# Bonus por acción de cada estilo, en unidades de 15% del bote.
STYLE_BONUS = {
    "aggressive": {Action.BET: 1, Action.RAISE: 1, Action.ALL_IN: 0.5},
    "conservative": {Action.FOLD: 1, Action.CHECK: 1, Action.CALL: 0.5,
                     Action.BET: -0.5, Action.RAISE: -0.5, Action.ALL_IN: -1},
    "bluff": {Action.BET: 1.5, Action.RAISE: 1.5},
    "exploit": {Action.CALL: 1, Action.FOLD: -0.5},  # pagar más ligero contra quien apuesta demasiado
}
STYLE_NAMES = {"aggressive": "jugar agresivo", "conservative": "jugar conservador",
               "bluff": "farolear", "exploit": "explotar la tendencia (pagar más ligero)"}
AGGRESSIVE = {Action.BET, Action.RAISE, Action.ALL_IN}
PASSIVE = {Action.FOLD, Action.CHECK, Action.CALL}

# ---------------------------------------------------------------- interpretación


def _norm(text):
    t = unicodedata.normalize("NFD", text.lower())
    t = "".join(ch for ch in t if unicodedata.category(ch) != "Mn")
    for a, b in (("pre-flop", "preflop"), ("pre flop", "preflop"), ("all-in", "allin"), ("all in", "allin")):
        t = t.replace(a, b)
    return t


def _has(text, *patterns):
    return any(re.search(p, text) for p in patterns)


RANK_WORDS = {"ases": 14, "reyes": 13, "damas": 12, "reinas": 12, "jotas": 11, "dieces": 10,
              "nueves": 9, "ochos": 8, "sietes": 7, "seises": 6, "cincos": 5, "cuatros": 4,
              "treses": 3, "doses": 2}
POSITION_PATTERNS = [  # orden: lo específico antes que lo general
    (r"ciega pequena|small blind|\bsb\b", ["SB"]),
    (r"ciega grande|big blind|\bbb\b", ["BB"]),
    (r"\bciegas\b", ["SB", "BB"]),
    (r"\bboton\b|\bbtn\b|button", ["BTN"]),
    (r"cut ?off|\bco\b", ["CO"]),
    (r"\bhj\b|hijack", ["HJ"]),
    (r"\blj\b|lojack", ["LJ"]),
    (r"\butg\b|primera posicion", ["UTG"]),
    (r"posicion (inicial|temprana)|early", ["UTG", "UTG+1", "UTG+2", "MP"]),
    (r"posicion media", ["MP", "LJ", "HJ"]),
    # "en posición" a secas = posición tardía; no si sigue "de ...", "inicial", "temprana" o "media"
    (r"posicion tardia|\ben posicion\b(?! (de|inicial|temprana|media)\b)|late position", ["CO", "BTN"]),
]
OPPONENT_PATTERNS = [
    (r"apuesta (demasiado|mucho|muy seguido|con frecuencia|frecuentemente)|rival(es)? (muy )?agresiv|maniac|sobreapuest", "aggressive"),
    (r"rival(es)? (tight|conservador|cerrado)|(se retira|foldea|abandona) mucho", "tight"),
    (r"rival(es)? (loose|suelto)|paga (todo|mucho)|calling station", "loose"),
    (r"rival(es)? pasiv", "passive"),
]
ACTION_MARKERS = r"quiero que|debes|tienes que|deberias|\bentonces\b|\bjuega\b"


def _split(t):
    """Separa la parte de condición ('cuando...') de la parte de acción ('quiero que...')."""
    m = re.search(ACTION_MARKERS, t)
    if m and m.start() > 0:
        return t[:m.start()], t[m.start():]
    if "," in t:
        cond, act = t.split(",", 1)
        if re.match(r"\s*(cuando|si)\b", act):  # "Siempre sube, cuando estés en el botón"
            cond, act = act, cond
        return cond, act
    return t, t


def parse_conditions(t):
    c = {}
    m = re.search(r"pareja de (\w+)", t)
    if m and m.group(1) in RANK_WORDS:
        c["pair_rank"] = RANK_WORDS[m.group(1)]
    elif _has(t, r"\bpareja\b|pocket pair|\bparejas\b"):
        c["pair"] = True
    if _has(t, r"cartas? (debil|debiles|malas|basura)|mano(s)? (debil|debiles|mala|malas)|\bbasura\b"):
        c["chen_max"] = 6
    if _has(t, r"cartas? fuertes|mano(s)? fuertes?|premium"):
        c["chen_min"] = 10
    if _has(t, r"suited|mismo palo"):
        c["suited"] = True
    for pattern, positions in POSITION_PATTERNS:
        if re.search(pattern, t):
            c.setdefault("positions", [])
            c["positions"] += [p for p in positions if p not in c["positions"]]
    streets = [s for s in ("preflop", "flop", "turn", "river") if re.search(rf"\b{s}\b", t)]
    if streets:
        c["streets"] = streets
    if _has(t, r"varios (rivales|jugadores)|muchos (rivales|jugadores)|multiway"):
        c["players_min"] = 3
    if _has(t, r"heads ?up|un solo rival|mano a mano"):
        c["players_max"] = 2
    opponents = [p for pattern, p in OPPONENT_PATTERNS if re.search(pattern, t)]
    if opponents:
        c["opponents"] = opponents
    return c


def parse_action(t):
    negated = _has(t, r"\bnunca\b|\bno\b|\bjamas\b")
    styles = [s for s, p in (("aggressive", r"agresiv|presion"),
                             ("conservative", r"conservador|cautel|prudente|cuidadoso"),
                             ("bluff", r"farol|bluff"),
                             ("exploit", r"explot|aprovech")) if re.search(p, t)]
    explicit = [a for a, p in ((Action.ALL_IN, r"allin|todo el stack"),
                               (Action.RAISE, r"\bsub(e|as|ir)\b|\braise\b|resub"),
                               (Action.BET, r"\bapuest(a|es)\b|\bapostar\b|\bbet\b"),
                               (Action.CALL, r"\bpag(a|ues|ar)\b|\bigual(a|es|ar)\b|\bcall\b"),
                               (Action.CHECK, r"\bpas(a|es|ar)\b|\bcheck\b"),
                               (Action.FOLD, r"\bretir|\bfold|\btira|\babandon")) if re.search(p, t)]
    if negated:
        flip = {"aggressive": "conservative", "conservative": "aggressive", "bluff": "conservative"}
        result = {"style": flip.get(styles[0], styles[0])} if styles else {}
        if explicit:
            result["forbid"] = [a.value for a in explicit]
        return result
    if explicit:
        return {"force": explicit[0].value}
    return {"style": styles[0]} if styles else {}


def parse_kind(t):
    if _has(t, r"\bsiempre\b|\bnunca\b|\bjamas\b|obligatori|\bdebes\b|tienes que|sin excepcion"):
        return "mandatory"
    if _has(t, r"\bprueba\b|experiment|estudi|evalu|posibilidad|explora"):
        return "experimental"
    return "preference"


def interpret(text):
    """Devuelve (conditions, action, kind, questions). Si hay preguntas, la regla no está lista."""
    t = _norm(text)
    cond_part, act_part = _split(t)
    conditions = parse_conditions(cond_part)
    if act_part is not cond_part:  # "..., retírate con cartas débiles": la condición puede ir tras la acción
        for key, value in parse_conditions(act_part).items():
            conditions.setdefault(key, value)
    # solo la parte de acción: lo que hace el rival ("si el rival pasa") no es una orden para la IA
    action = parse_action(act_part)
    kind = parse_kind(t)
    questions = []
    if not action:
        questions.append("¿Qué debe hacer la IA en esa situación? (agresivo, conservador, farol, "
                         "explotar, fold, check, call, raise o all-in)")
    if not conditions and not _has(t, r"\bsiempre\b|en todas|en cualquier"):
        questions.append("¿En qué situación se aplica? Indica cartas, posición, fase, número de "
                         "rivales o tipo de rival (o escribe 'siempre').")
    if action.get("style") == "exploit" and "opponents" not in conditions:
        questions.append("¿Qué tendencia del rival hay que explotar? (apuesta demasiado, "
                         "se retira mucho, paga todo, es pasivo)")
    return conditions, action, kind, questions


# ---------------------------------------------------------------- reglas


@dataclass
class Rule:
    name: str
    description: str
    conditions: dict
    action: dict
    kind: str = "preference"
    priority: int = 5
    id: int = None
    weight: float = 1.0
    active: bool = True
    created_at: str = ""
    times_applied: int = 0
    result_chips: int = 0

    def matches(self, sit):
        c = self.conditions
        (r1, s1), (r2, s2) = sit.hole
        chen = A.chen_score(sit.hole)
        raises = sum(a in ("raise", "bet", "all_in") for a in sit.history)
        checks = [
            "pair_rank" not in c or r1 == r2 == c["pair_rank"],
            not c.get("pair") or r1 == r2,
            "chen_min" not in c or chen >= c["chen_min"],
            "chen_max" not in c or chen <= c["chen_max"],
            not c.get("suited") or s1 == s2,
            "positions" not in c or sit.position in c["positions"],
            "streets" not in c or sit.street in c["streets"],
            "players_min" not in c or sit.players >= c["players_min"],
            "players_max" not in c or sit.players <= c["players_max"],
            "opponents" not in c or any(p in c["opponents"] for p in sit.opponents)
            or ("aggressive" in c["opponents"] and raises >= 2),
        ]
        if "category_min" in c or "category_max" in c:  # mano hecha: solo postflop
            if not sit.board:
                return False
            cat = A.hand_rank(sit.hole + sit.board)[0]
            checks.append(c.get("category_min", 0) <= cat <= c.get("category_max", 8))
        return all(checks)

    def direction(self):
        """+1 empuja a la agresión, -1 a la pasividad, 0 neutral."""
        a = self.action
        style = a.get("style")
        force = Action(a["force"]) if "force" in a else None
        forbid = {Action(x) for x in a.get("forbid", [])}
        if style in ("aggressive", "bluff") or force in AGGRESSIVE or forbid & PASSIVE - {Action.CHECK}:
            return 1
        if style == "conservative" or force in PASSIVE or forbid & AGGRESSIVE:
            return -1
        return 0

    def bonus(self, action):
        """Ajuste (en unidades de 15% del bote) que esta regla da a una acción."""
        a, value = self.action, 0.0
        value += STYLE_BONUS.get(a.get("style"), {}).get(action, 0)
        if a.get("force") == action.value:
            value += 2
        if action.value in a.get("forbid", []):
            value -= 2
        return value * KIND_WEIGHT[self.kind] * self.weight

    def summary(self):
        a = self.action
        if "force" in a:
            what = f"forzar {Action(a['force']).name}"
        elif a.get("style"):
            what = STYLE_NAMES[a["style"]]
        else:
            what = ""
        if a.get("forbid"):
            what = (what + ", " if what else "") + "prohibir " + "/".join(Action(x).name for x in a["forbid"])
        return what


def describe_conditions(c):
    parts = []
    if "pair_rank" in c:
        parts.append("pareja de " + A.RANKS[c["pair_rank"] - 2] * 2)
    if c.get("pair"):
        parts.append("pareja")
    if "chen_max" in c:
        parts.append("cartas débiles")
    if "chen_min" in c:
        parts.append("cartas fuertes")
    if c.get("suited"):
        parts.append("mismo palo")
    if "positions" in c:
        parts.append("/".join(c["positions"]))
    if "streets" in c:
        parts.append("/".join(c["streets"]))
    if "players_min" in c:
        parts.append(f"{c['players_min']}+ jugadores")
    if "players_max" in c:
        parts.append("heads-up")
    if "opponents" in c:
        parts.append("rival " + "/".join(c["opponents"]))
    if "category_min" in c or "category_max" in c:
        lo, hi = c.get("category_min", 0), c.get("category_max", 8)
        parts.append("mano hecha " + (A.CATEGORY_NAMES[lo] if lo == hi else
                                      f"{A.CATEGORY_NAMES[lo]} a {A.CATEGORY_NAMES[hi]}"))
    return ", ".join(parts) or "siempre"


def _chen_range(c):
    if "pair_rank" in c:
        chen = A.chen_score([(c["pair_rank"], "s"), (c["pair_rank"], "h")])
        return chen, chen
    return c.get("chen_min", -10), c.get("chen_max", 99)


def conditions_overlap(c1, c2):
    """¿Existe alguna situación en la que se cumplan ambas condiciones?"""
    for key in ("positions", "streets"):
        if key in c1 and key in c2 and not set(c1[key]) & set(c2[key]):
            return False
    if "pair_rank" in c1 and "pair_rank" in c2 and c1["pair_rank"] != c2["pair_rank"]:
        return False
    lo1, hi1 = _chen_range(c1)
    lo2, hi2 = _chen_range(c2)
    if max(lo1, lo2) > min(hi1, hi2):
        return False
    is_pair = lambda c: "pair_rank" in c or c.get("pair")
    if (is_pair(c1) and c2.get("suited")) or (is_pair(c2) and c1.get("suited")):
        return False  # una pareja nunca es del mismo palo
    has_cat = lambda c: "category_min" in c or "category_max" in c
    if (has_cat(c1) and c2.get("streets") == ["preflop"]) or (has_cat(c2) and c1.get("streets") == ["preflop"]):
        return False
    if max(c1.get("category_min", 0), c2.get("category_min", 0)) > min(c1.get("category_max", 8),
                                                                        c2.get("category_max", 8)):
        return False
    pmin = max(c1.get("players_min", 2), c2.get("players_min", 2))
    pmax = min(c1.get("players_max", 10), c2.get("players_max", 10))
    return pmin <= pmax


def rules_conflict(r1, r2):
    if not conditions_overlap(r1.conditions, r2.conditions):
        return False
    f1, f2 = r1.action.get("force"), r2.action.get("force")
    if f1 and f2 and f1 != f2:
        return True
    if (f1 and f1 in r2.action.get("forbid", [])) or (f2 and f2 in r1.action.get("forbid", [])):
        return True
    return r1.direction() * r2.direction() < 0


def resolve(matched, policy="priority"):
    """Ordena las reglas activas por autoridad y descarta las que contradicen a una más fuerte.

    Devuelve (aplicadas, descartadas[(regla, ganadora)]).
    """
    tiebreak = (lambda r: r.priority) if policy == "priority" else (lambda r: r.id or 0)
    ordered = sorted(matched, key=lambda r: (KIND_RANK[r.kind], tiebreak(r), r.id or 0), reverse=True)
    applied, dropped = [], []
    for rule in ordered:
        winner = next((a for a in applied if rules_conflict(rule, a)), None)
        if winner:
            dropped.append((rule, winner))
        else:
            applied.append(rule)
    return applied, dropped


# ---------------------------------------------------------------- persistencia


@dataclass
class TeachResult:
    status: str                     # saved | ambiguous | conflict
    rule: Rule
    questions: list = field(default_factory=list)
    conflicts: list = field(default_factory=list)

    def message(self):
        if self.status == "ambiguous":
            return "Necesito aclarar la instrucción:\n- " + "\n- ".join(self.questions)
        lines = []
        if self.status == "saved":
            lines.append(f"Regla #{self.rule.id} guardada ({KIND_NAMES[self.rule.kind]}): {self.rule.name}")
        if self.conflicts:
            lines.append("Contradice a: " + "; ".join(f"#{c.id} {c.name}" for c in self.conflicts))
            if self.status == "conflict":
                lines.append("No la guardé. Reescríbela, cambia la prioridad, borra la regla anterior "
                             "o vuelve a enseñarla con force=True para aplicar la política de prioridades.")
        return "\n".join(lines)


class RuleBook:
    def __init__(self, conn):
        self.db = conn

    # política de conflictos ------------------------------------------------
    @property
    def policy(self):
        row = self.db.execute("SELECT value FROM settings WHERE key = 'conflict_policy'").fetchone()
        return row[0] if row else "ask"

    def set_policy(self, policy):
        if policy not in POLICIES:
            raise ValueError(f"Política inválida: {policy}. Opciones: {POLICIES}")
        self.db.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('conflict_policy', ?)", (policy,))
        self.db.commit()

    # enseñar ---------------------------------------------------------------
    def teach(self, text, priority=5, kind=None, force=False):
        """Interpreta la instrucción. Solo la guarda si es clara y (con política 'ask') sin conflictos."""
        # la instrucción original se guarda siempre: el historial del entrenador nunca se olvida
        instruction_id = self.db.execute("INSERT INTO instructions (text) VALUES (?)", (text,)).lastrowid
        self.db.commit()
        conditions, action, parsed_kind, questions = interpret(text)
        kind = kind or parsed_kind
        if kind not in KINDS:
            raise ValueError(f"Tipo inválido: {kind}. Opciones: {KINDS}")
        rule = Rule(name="", description=text, conditions=conditions, action=action,
                    kind=kind, priority=priority)
        if questions:
            return TeachResult("ambiguous", rule, questions)
        rule.name = f"{describe_conditions(conditions)} → {rule.summary()}"
        conflicts = [r for r in self.rules() if rules_conflict(rule, r)]
        if conflicts and self.policy == "ask" and not force:
            return TeachResult("conflict", rule, conflicts=conflicts)
        return TeachResult("saved", self.add(rule, instruction_id), conflicts=conflicts)

    def add(self, rule, instruction_id=None):
        """Guarda una regla ya estructurada (enseñada o propuesta aceptada por el entrenador)."""
        rule_id = self.db.execute(
            "INSERT INTO strategies (instruction_id, name, description, conditions, action, priority, kind)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (instruction_id, rule.name, rule.description, json.dumps(rule.conditions),
             json.dumps(rule.action), rule.priority, rule.kind),
        ).lastrowid
        self.db.commit()
        return self.get(rule_id)

    # consultar / modificar -------------------------------------------------
    def _row(self, row):
        return Rule(name=row["name"], description=row["description"],
                    conditions=json.loads(row["conditions"]), action=json.loads(row["action"]),
                    kind=row["kind"], priority=row["priority"], id=row["id"], weight=row["weight"],
                    active=bool(row["active"]), created_at=row["created_at"],
                    times_applied=row["times_applied"], result_chips=row["result_chips"])

    def get(self, rule_id):
        row = self.db.execute("SELECT * FROM strategies WHERE id = ?", (rule_id,)).fetchone()
        if not row:
            raise KeyError(f"No existe la regla #{rule_id}")
        return self._row(row)

    def rules(self, include_inactive=False):
        sql = "SELECT * FROM strategies" + ("" if include_inactive else " WHERE active = 1") + " ORDER BY id"
        return [self._row(r) for r in self.db.execute(sql)]

    def update(self, rule_id, name=None, priority=None, kind=None, active=None, weight=None):
        """Cambios explícitos del entrenador. Para cambiar el contenido, enseña una regla nueva y borra la vieja."""
        self.get(rule_id)
        if kind is not None and kind not in KINDS:
            raise ValueError(f"Tipo inválido: {kind}")
        changes = {k: v for k, v in (("name", name), ("priority", priority), ("kind", kind),
                                     ("active", None if active is None else int(active)),
                                     ("weight", weight)) if v is not None}
        if changes:
            sets = ", ".join(f"{k} = ?" for k in changes)
            self.db.execute(f"UPDATE strategies SET {sets} WHERE id = ?", (*changes.values(), rule_id))
            self.db.commit()
        return self.get(rule_id)

    def delete(self, rule_id):
        self.get(rule_id)
        self.db.execute("DELETE FROM strategies WHERE id = ?", (rule_id,))
        self.db.commit()

    def record_result(self, rule_ids, chips):
        """Suma el resultado de una mano a cada regla que intervino."""
        self.db.executemany(
            "UPDATE strategies SET times_applied = times_applied + 1, result_chips = result_chips + ? WHERE id = ?",
            [(chips, rid) for rid in rule_ids])
        self.db.commit()

    def record_totals(self, totals):
        """totals: {rule_id: (veces, fichas)} acumulado de una sesión; un solo commit."""
        self.db.executemany(
            "UPDATE strategies SET times_applied = times_applied + ?, result_chips = result_chips + ? WHERE id = ?",
            [(n, round(chips), rid) for rid, (n, chips) in totals.items()])
        self.db.commit()

    def conflicts(self):
        """Todos los pares de reglas activas que se contradicen."""
        rules = self.rules()
        return [(a, b) for i, a in enumerate(rules) for b in rules[i + 1:] if rules_conflict(a, b)]
