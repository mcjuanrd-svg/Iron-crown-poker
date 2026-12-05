"""Cerebro de la IA: analiza la situación, calcula el EV de cada acción y explica la decisión."""
import random
from dataclasses import dataclass, field

from . import analysis as A
from .engine import Action
from .strategy import KIND_NAMES, resolve

POSITION_GROUP = {
    "UTG": "early", "UTG+1": "early", "UTG+2": "early", "MP": "early", "LJ": "middle", "HJ": "middle",
    "CO": "late", "BTN": "late", "SB": "blinds", "BB": "blinds",
}
POSITION_FOLD_BONUS = {"early": -0.10, "middle": 0.0, "late": 0.10, "blinds": -0.05}
POSITION_TEXT = {
    "early": "La posición inicial obliga a jugar con más cautela: quedan muchos rivales por hablar.",
    "middle": "La posición media da un margen moderado de iniciativa.",
    "late": "La posición tardía permite ejercer presión y actuar con más información.",
    "blinds": "Desde las ciegas se juega fuera de posición el resto de la mano.",
}
# Probabilidad base de que un rival de ese perfil abandone ante una apuesta del tamaño del bote.
PROFILE_FOLD = {"tight": 0.50, "passive": 0.40, "normal": 0.40, "aggressive": 0.30, "loose": 0.25}
# Fold chance per opponent against an open raise; distinct from postflop fold equity.
PREFLOP_FOLD = {"tight": 0.78, "passive": 0.62, "normal": 0.68, "aggressive": 0.52,
                "loose": 0.48, "maniac": 0.30, "bluffer": 0.55}
STREETS = {0: "preflop", 3: "flop", 4: "turn", 5: "river"}


@dataclass
class Situation:
    hole: list                      # 2 cartas: parse_cards("As Ks")
    pot: int                        # bote actual incluyendo apuestas de esta ronda
    stack: int                      # fichas disponibles del bot
    position: str = "BTN"
    players: int = 2                # jugadores activos, incluido el bot
    board: list = field(default_factory=list)
    to_call: int = 0                # fichas necesarias para igualar
    history: list = field(default_factory=list)   # acciones de los rivales: ["raise", "call"]
    opponents: list = field(default_factory=list)  # perfiles: tight/loose/aggressive/passive/normal

    def __post_init__(self):
        if len(self.hole) != 2 or len(self.board) not in STREETS:
            raise ValueError("Se necesitan 2 cartas propias y 0, 3, 4 o 5 comunitarias")
        if self.players < 2 or min(self.pot, self.stack, self.to_call) < 0:
            raise ValueError("Valores inválidos: players >= 2 y fichas no negativas")
        if set(self.hole) & set(self.board):
            raise ValueError("Una carta propia está también en el board")

    @property
    def street(self):
        return STREETS[len(self.board)]

    @property
    def profiles(self):
        n = self.players - 1
        return (list(self.opponents) + ["normal"] * n)[:n]


@dataclass
class Option:
    action: Action
    amount: int
    ev: float
    risk: float
    fold_equity: float
    reason: str
    bonus: float = 0.0              # ajuste en fichas que aportan las reglas del entrenador


@dataclass
class Decision:
    situation: Situation
    equity: float
    pot_odds: float
    outs: dict
    draw_probability: float
    options: list
    best: Option
    explanation: str
    math_best: Option = None        # lo que decide el EV puro, sin reglas
    rules_applied: list = field(default_factory=list)
    rules_dropped: list = field(default_factory=list)


def fold_equity(sit, invest):
    """Probabilidad de que todos los rivales abandonen ante una apuesta de `invest`."""
    size = invest / max(sit.pot, 1)
    size_factor = min(1.0, 2 * size / (1 + size))  # apuesta de bote completo -> 1
    bonus = POSITION_FOLD_BONUS[POSITION_GROUP.get(sit.position, "middle")]
    raises = sum(a in ("raise", "bet", "all_in") for a in sit.history)
    fe = 1.0
    for profile in sit.profiles:
        fe *= max(0.0, min(0.9, PROFILE_FOLD.get(profile, 0.4) * size_factor + bonus))
    return fe * 0.7 ** raises  # cada agresión previa muestra fuerza y reduce el fold


def _caller_counts(fold_probs):
    """Distribución de cuántos rivales pagan, suponiendo decisiones independientes."""
    counts = [1.0]
    for fold in fold_probs:
        call = 1.0 - fold
        counts = ([counts[0] * fold]
                  + [counts[k] * fold + counts[k - 1] * call for k in range(1, len(counts))]
                  + [counts[-1] * call])
    return counts


def _risk_label(r):
    return "bajo" if r < 0.15 else "medio" if r < 0.4 else "alto"


def _strength_text(sit):
    if sit.street == "preflop":
        chen = A.chen_score(sit.hole)
        tier = ("muy elevada" if chen >= 12 else "elevada" if chen >= 9
                else "media" if chen >= 7 else "baja")
        return f"La combinación tiene una fuerza inicial {tier} (Chen {chen})."
    category = A.hand_rank(sit.hole + sit.board)[0]
    return f"La mano actual es {A.CATEGORY_NAMES[category]}."


def decide(sit, iterations=3000, rng=None, rules=(), policy="priority", cache=False):
    """rules: reglas del RuleBook. policy: 'priority' o 'newest' para desempatar conflictos en juego.

    cache=True usa equity determinista memorizada (simulaciones: más rápido y comparaciones sin ruido).
    """
    rng = rng or random.Random()
    n_opp = sit.players - 1

    def eq_vs(profiles):
        if cache:
            return A.cached_equity(tuple(sit.hole), tuple(sit.board), n_opp, iterations, tuple(profiles))
        return A.equity(sit.hole, sit.board, n_opp, iterations, profiles, rng)

    eq_range = eq_vs(sit.profiles)
    eq_strong = eq_vs(["strong"] * n_opp)
    raises = sum(a in ("raise", "bet", "all_in") for a in sit.history)
    # shortcut: la agresión previa acerca el rango rival a "strong" a mitad de camino; un modelo de rangos por acción lo afinaría
    eq = (eq_range + eq_strong) / 2 if raises else eq_range
    po = A.pot_odds(sit.to_call, sit.pot)

    def eq_called(invest):
        """Quien paga una apuesta grande tiene un rango más fuerte: interpolamos hacia eq_strong."""
        commitment = invest / (sit.pot + invest)
        return eq + (min(eq, eq_strong) - eq) * commitment

    def preflop_raise_ev(invest):
        """Expected raise value: account for zero, one or several callers separately."""
        size = invest / max(sit.pot, 1)
        size_factor = min(1.25, size ** 0.5)
        bonus = POSITION_FOLD_BONUS[POSITION_GROUP.get(sit.position, "middle")]
        pressure = 0.7 ** raises
        fold_probs = [max(0.0, min(0.95, PREFLOP_FOLD.get(p, PREFLOP_FOLD["normal"]) * size_factor + bonus)) * pressure
                      for p in sit.profiles]
        probabilities = _caller_counts(fold_probs)
        likely_callers = sorted(sit.profiles,
                                key=lambda p: PREFLOP_FOLD.get(p, PREFLOP_FOLD["normal"]) * size_factor + bonus)
        commitment = invest / max(sit.pot + invest, 1)
        ev = probabilities[0] * sit.pot
        for callers in range(1, len(probabilities)):
            profiles = likely_callers[:callers]
            called_eq = eq_vs(profiles)
            called_strong = eq_vs(["strong"] * callers)
            called_eq += (min(called_eq, called_strong) - called_eq) * commitment
            final_pot = sit.pot + invest + callers * (invest - sit.to_call)
            ev += probabilities[callers] * (called_eq * final_pot - invest)
        return ev
    draws = A.outs(sit.hole, sit.board) if sit.street in ("flop", "turn") else {}
    unseen = 52 - 2 - len(sit.board)
    draw_p = A.draw_probability(draws.get("improve", 0), unseen, 5 - len(sit.board)) if draws else 0.0

    options = []

    def add(action, invest, ev, reason):
        fe = fold_equity(sit, invest) if action in (Action.BET, Action.RAISE, Action.ALL_IN) else 0.0
        options.append(Option(action, invest, ev, A.risk(invest, sit.stack, eq), fe, reason))

    def aggressive(action, invest):
        fe = fold_equity(sit, invest)
        eqc = eq_called(invest)
        ev = (preflop_raise_ev(invest) if sit.street == "preflop" and sit.players > 2
              else A.ev_bet(eqc, sit.pot, sit.to_call, invest, fe))
        add(action, invest, ev,
            f"Poner {invest} fichas: los rivales abandonan un {fe:.0%} de las veces; "
            f"si pagan, la equity baja a {eqc:.0%}. EV {ev:+.1f}.")

    if sit.to_call == 0:
        add(Action.CHECK, 0, A.ev_check(eq, sit.pot),
            f"Pasar no cuesta fichas y realiza la equity ({eq:.0%}) del bote actual.")
        bet = round(sit.pot * 0.66)
        if 0 < bet < sit.stack:
            aggressive(Action.BET, bet)
    else:
        add(Action.FOLD, 0, 0.0, "Retirarse no pierde más fichas pero renuncia al bote.")
        if sit.to_call < sit.stack:
            ev = A.ev_call(eq, sit.pot, sit.to_call)
            add(Action.CALL, sit.to_call, ev,
                f"Pagar {sit.to_call} exige {po:.0%} de equity y tenemos {eq:.0%}. EV {ev:+.1f}.")
            raise_to = round(sit.to_call + 0.75 * (sit.pot + sit.to_call))
            if raise_to < sit.stack:
                aggressive(Action.RAISE, raise_to)
    if sit.to_call >= sit.stack:  # ir all-in solo iguala: no hay fold equity
        ev = A.ev_call(eq, sit.pot, sit.stack)
        options.append(Option(Action.ALL_IN, sit.stack, ev, A.risk(sit.stack, sit.stack, eq), 0.0,
                              f"Pagar todo el stack ({sit.stack}) exige {po:.0%} de equity y tenemos {eq:.0%}. EV {ev:+.1f}."))
    elif sit.street != "preflop" or sit.stack <= 10 * max(sit.pot, 1):
        aggressive(Action.ALL_IN, sit.stack)

    # Recomendación matemática: mayor EV; en empate, la opción que arriesga menos fichas.
    math_best = max(options, key=lambda o: (round(o.ev, 1), -o.amount))

    matched = [r for r in rules if r.active and r.matches(sit)]
    applied, dropped = resolve(matched, "newest" if policy == "newest" else "priority")
    candidates, notes = list(options), []
    for r in applied:
        if r.kind != "mandatory":
            continue
        allowed = [o for o in candidates if o.action.value not in r.action.get("forbid", [])]
        if "force" in r.action:
            forced = [o for o in allowed if o.action.value == r.action["force"]]
            if forced:
                allowed = forced
            else:
                notes.append(f"La regla obligatoria #{r.id} pide {Action(r.action['force']).name}, "
                             "pero no es una acción disponible aquí.")
        if allowed:
            candidates = allowed
    unit = 0.15 * max(sit.pot, 1)
    for o in candidates:
        o.bonus = sum(r.bonus(o.action) for r in applied) * unit
    best = max(candidates, key=lambda o: (round(o.ev + o.bonus, 1), -o.amount))
    d = Decision(sit, eq, po, draws, draw_p, options, best, "", math_best, applied, dropped)
    d.explanation = _explain(d, notes)
    return d


def _explain(d, notes):
    sit, eq, po, draws, draw_p, best = d.situation, d.equity, d.pot_odds, d.outs, d.draw_probability, d.best
    parts = [_strength_text(sit), POSITION_TEXT[POSITION_GROUP.get(sit.position, "middle")]]
    rivals = sit.players - 1
    raises = sum(a in ("raise", "bet", "all_in") for a in sit.history)
    parts.append(f"Hay {rivals} rival{'es' if rivals > 1 else ''} activo{'s' if rivals > 1 else ''}"
                 + (f" y {raises} agresión(es) previa(s) en esta ronda." if raises else "."))
    if draws.get("flush") or draws.get("straight"):
        parts.append(f"Proyectos: {draws['flush']} outs a color y {draws['straight']} a escalera; "
                     f"probabilidad de mejorar {draw_p:.0%}.")
    if sit.to_call:
        verdict = "supera" if eq > po else "no alcanza"
        parts.append(f"La equity estimada ({eq:.0%}) {verdict} las pot odds ({po:.0%}).")
    else:
        parts.append(f"La equity estimada es {eq:.0%}.")
    m = d.math_best
    if best is m:
        parts.append(f"{best.action.name} es la acción de mayor valor esperado (EV {best.ev:+.1f}) "
                     f"con riesgo {_risk_label(best.risk)}.")
    else:
        parts.append(f"La recomendación matemática era {m.action.name} (EV {m.ev:+.1f}); "
                     f"las reglas del entrenador la cambian a {best.action.name} "
                     f"(EV {best.ev:+.1f}, riesgo {_risk_label(best.risk)}).")
    for r in d.rules_applied:
        parts.append(f"Regla #{r.id} ({KIND_NAMES[r.kind]}, prioridad {r.priority}) aplicada: {r.name}.")
    for r, winner in d.rules_dropped:
        parts.append(f"Regla #{r.id} descartada: contradice a la #{winner.id}, que tiene más autoridad.")
    return " ".join(parts + notes)


def report(d):
    s = d.situation
    lines = [
        f"CARTAS: {' '.join(map(A.card_str, s.hole))}",
        f"BOARD: {' '.join(map(A.card_str, s.board)) or '-'}",
        f"POSICIÓN: {s.position}",
        f"FASE: {s.street.upper()}",
        f"JUGADORES: {s.players}",
        f"BOTE: {s.pot}   PARA IGUALAR: {s.to_call}   STACK: {s.stack}",
        "",
        f"EQUITY: {d.equity:.1%}   POT ODDS: {d.pot_odds:.1%}",
    ]
    if d.outs:
        lines.append(f"OUTS: {d.outs['improve']} (color {d.outs['flush']}, escalera {d.outs['straight']})"
                     f"   PROB. MEJORAR: {d.draw_probability:.1%}")
    lines += ["", f"DECISIÓN RECOMENDADA: {d.best.action.name}"
              + (f" ({d.best.amount})" if d.best.amount else ""),
              f"RECOMENDACIÓN MATEMÁTICA: {d.math_best.action.name}", "", "EXPLICACIÓN:", d.explanation,
              "", "OPCIONES EVALUADAS:"]
    for o in sorted(d.options, key=lambda o: -o.ev):
        rule_txt = f"  reglas {o.bonus:+.1f}" if o.bonus else ""
        lines.append(f"  {o.action.name:<7} EV {o.ev:+8.1f}  riesgo {_risk_label(o.risk):<5}{rule_txt}  {o.reason}")
    return "\n".join(lines)
