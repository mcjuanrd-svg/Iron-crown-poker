"""Jugadores para el simulador.

Todos cumplen la misma interfaz:
    act(obs: Observation) -> (Action, fichas)
    end_hand(result: HandResult, seat: int)   # opcional, para aprender o registrar
"""
import json
import random
from collections import defaultdict
from pathlib import Path

from . import analysis as A
from .decision import POSITION_GROUP, Situation, decide
from .engine import Action

# ---------------------------------------------------------------- bot del motor + reglas


class OpponentModel:
    """Lleva VPIP, PFR y agresión de cada asiento y lo traduce a un perfil que entiende el motor."""
    MIN_HANDS = 15

    def __init__(self):
        self.seen = defaultdict(lambda: {"hands": 0, "vpip": 0, "pfr": 0, "aggr": 0, "calls": 0})

    def observe(self, result, me):
        for seat in range(len(result.holes)):
            if seat == me:
                continue
            s = self.seen[seat]
            s["hands"] += 1
            pre = [(a, c, tc) for st_seat, st, a, c, tc in result.log if st_seat == seat and st == "preflop"]
            s["vpip"] += any(a in (Action.CALL, Action.BET, Action.RAISE, Action.ALL_IN) for a, _, _ in pre)
            s["pfr"] += any(c > tc and a != Action.CALL for a, c, tc in pre)
            for st_seat, _st, a, c, tc in result.log:
                if st_seat == seat:
                    s["aggr"] += a in (Action.BET, Action.RAISE) or (a == Action.ALL_IN and c > tc)
                    s["calls"] += a == Action.CALL

    def profile(self, seat):
        s = self.seen.get(seat)
        if not s or s["hands"] < self.MIN_HANDS:
            return "normal"
        vpip, pfr = s["vpip"] / s["hands"], s["pfr"] / s["hands"]
        af = s["aggr"] / max(1, s["calls"])  # factor de agresión
        if vpip < 0.2:
            return "tight"
        if af >= 2 or pfr >= 0.3:
            return "aggressive"
        if af < 0.7:
            return "passive"
        return "loose" if vpip > 0.45 else "normal"


class EngineAgent:
    """El cerebro de POKER AI TRAINER (fase 2) con las reglas del entrenador (fase 3).

    adapt=True: estudia a cada rival durante la sesión y ajusta su rango y su fold equity.
    """

    def __init__(self, rules=(), opponent_profile="normal", iterations=150, name="motor", adapt=False):
        self.rules, self.profile, self.iterations, self.name = list(rules), opponent_profile, iterations, name
        self.model = OpponentModel() if adapt else None
        self.rules_used = set()

    def opponent_profiles(self, obs):
        if self.model:
            return [self.model.profile(s) for s in obs.opponents]
        return [self.profile] * (obs.players - 1)

    def act(self, obs):
        if len(obs.hole) != 2:
            raise ValueError("El Cerebro solo sabe jugar Texas Hold'em: usa bots por perfil en Omaha")
        sit = Situation(hole=obs.hole, pot=obs.pot, stack=obs.stack, position=obs.position,
                        players=obs.players, board=obs.board, to_call=obs.to_call, history=obs.history,
                        opponents=self.opponent_profiles(obs))
        d = decide(sit, iterations=self.iterations, rules=self.rules, cache=True)
        self.rules_used.update(r.id for r in d.rules_applied if r.id)
        # para el registro de decisiones: lo mismo que explica el Cerebro en el panel
        self.last = {"equity": round(d.equity, 4), "pot_odds": round(d.pot_odds, 4), "ev": round(d.best.ev, 2),
                     "rules_applied": [r.id for r in d.rules_applied], "explanation": d.explanation}
        return d.best.action, d.best.amount

    def end_hand(self, result, seat):
        if self.model:
            self.model.observe(result, seat)
        self.rules_used = set()


# ---------------------------------------------------------------- rivales simples y rápidos

CATEGORY_STRENGTH = [0.15, 0.45, 0.7, 0.8, 0.88, 0.9, 0.95, 0.98, 1.0]
PROFILE_PARAMS = {  # umbral para jugar, para subir, frecuencia de farol, tolerancia a pagar
    "tight": (0.45, 0.70, 0.05, 0.10),
    "loose": (0.20, 0.75, 0.05, 0.35),
    "aggressive": (0.30, 0.38, 0.30, 0.15),  # sube preflop con Chen >= 7
    "maniac": (0.10, 0.25, 0.50, 0.30),      # sube preflop con Chen >= 5 y cualquier pareja postflop
    "passive": (0.30, 0.90, 0.00, 0.30),
    "bluffer": (0.30, 0.65, 0.60, 0.10),
}
# Los seis perfiles del simulador, con su nombre en español.
PROFILES_ES = {"conservador": "tight", "agresivo": "aggressive", "muy agresivo": "maniac",
               "pasivo": "passive", "impredecible": "unpredictable", "farolero": "bluffer"}


# En Omaha las manos ganadoras son más altas: una pareja vale mucho menos que en Hold'em.
OMAHA_CATEGORY_STRENGTH = [0.05, 0.25, 0.5, 0.65, 0.78, 0.86, 0.93, 0.98, 1.0]


def quick_strength(obs):
    """Fuerza 0..1 sin Monte Carlo: Chen preflop, categoría + proyectos postflop. Entiende Omaha (4 o 5 cartas)."""
    if len(obs.hole) >= 4:
        if not obs.board:
            return A.omaha_preflop_strength(obs.hole)
        # shortcut: sin proyectos de color/escalera en Omaha; contarlos haría a los bots más precisos
        return OMAHA_CATEGORY_STRENGTH[A.omaha_rank(obs.hole, obs.board)[0]]
    if not obs.board:
        return max(0.0, min(1.0, (A.chen_score(obs.hole) + 1) / 21))
    s = CATEGORY_STRENGTH[A.hand_rank(obs.hole + obs.board)[0]]
    if len(obs.board) < 5:
        draws = A.outs(obs.hole, obs.board)
        if draws["flush"] or draws["straight"] >= 8:
            s = max(s, 0.4)
    return s


class ProfileBot:
    """Rival simulado con un estilo: tight, loose, aggressive, maniac, passive, bluffer o unpredictable.

    'unpredictable' cambia de estilo y de tamaño de apuesta en cada decisión.
    'bluffer' también sube de farol cuando le apuestan.
    """

    def __init__(self, profile, seed=0, params=None):
        """params: (jugar, subir, farol, tolerancia) para ajustar el estilo sin crear un perfil nuevo."""
        profile = PROFILES_ES.get(profile, profile)
        if profile != "unpredictable" and profile not in PROFILE_PARAMS:
            raise ValueError(f"Perfil desconocido: {profile}")
        if params is not None:
            if profile == "unpredictable" or len(params) != 4 or not all(0 <= x <= 1 for x in params):
                raise ValueError("params son 4 valores entre 0 y 1 (jugar, subir, farol, tolerancia)")
            params = tuple(float(x) for x in params)
        self.profile, self.name, self.params = profile, profile, params
        self.rng = random.Random(seed)
        self.last = None

    def act(self, obs):
        style = self.rng.choice(list(PROFILE_PARAMS)) if self.profile == "unpredictable" else self.profile
        play_th, raise_th, bluff, sticky = self.params or PROFILE_PARAMS[style]
        size = self.rng.uniform(0.33, 1.5) if self.profile == "unpredictable" else 0.75
        s = quick_strength(obs)
        pot_odds = obs.to_call / (obs.pot + obs.to_call) if obs.to_call else 0.0
        if s >= raise_th:
            choice, why = (Action.RAISE, obs.to_call + round(size * (obs.pot + obs.to_call))), "fuerza >= umbral de subida"
        elif obs.to_call == 0:
            choice, why = ((Action.BET, round(size * 0.66 * obs.pot)), "farol sin apuesta previa")                 if self.rng.random() < bluff else ((Action.CHECK, 0), "fuerza insuficiente para apostar")
        elif style == "bluffer" and self.rng.random() < bluff / 3:
            choice, why = (Action.RAISE, obs.to_call + round(obs.pot + obs.to_call)), "re-subida de farol"
        elif s >= play_th and pot_odds <= s + sticky:
            choice, why = (Action.CALL, obs.to_call), "fuerza suficiente para el precio"
        else:
            choice, why = (Action.FOLD, 0), "fuerza insuficiente para el precio"
        self.last = {"style": style, "strength": round(s, 3), "pot_odds": round(pot_odds, 3),
                     "explanation": f"Perfil {style}: fuerza {s:.2f}, pot odds {pot_odds:.2f}. {why}."}
        return choice

    def end_hand(self, result, seat):
        pass


# ---------------------------------------------------------------- aprendizaje por refuerzo

Q_ACTIONS = ("fold", "call", "half", "pot", "allin")  # call = check si no hay apuesta
STREET_INDEX = {"preflop": 0, "flop": 1, "turn": 2, "river": 3}
PREFLOP_BUCKETS = [(-99, 4), (5, 7), (8, 9), (10, 12), (13, 99)]  # rangos de Chen
POSTFLOP_BUCKETS = ["carta alta", "pareja", "doble pareja", "trío", "escalera o mejor"]


POSITION_GROUPS = ("early", "middle", "late", "blinds")
CROWD_NAMES = ("heads-up", "3-4 jugadores", "5+ jugadores")
Q_TABLE_VERSION = 2  # v2: estado con grupo de posición y tamaño de mesa


def q_state(obs):
    """Estado abstracto: (calle, fuerza 0-4, coste de pagar 0-2, grupo de posición 0-3,
    agresión de los rivales 0/1, jugadores en la mano 0-2)."""
    if obs.board:
        strength = min(4, A.hand_rank(obs.hole + obs.board)[0])
    else:
        chen = A.chen_score(obs.hole)
        strength = next(i for i, (lo, hi) in enumerate(PREFLOP_BUCKETS) if lo <= chen <= hi)
    cost = 0 if obs.to_call == 0 else 1 if obs.to_call * 3 <= obs.pot else 2
    aggr = int(any(a in ("bet", "raise", "all_in") for a in obs.history))
    pos = POSITION_GROUPS.index(POSITION_GROUP.get(obs.position, "middle"))
    crowd = 0 if obs.players <= 2 else 1 if obs.players <= 4 else 2
    return (STREET_INDEX[obs.street], strength, cost, pos, aggr, crowd)


def encode(state):
    """Vector numérico del estado: entrada de una red DQN (misma interfaz que la tabla Q)."""
    street, strength, cost, pos, aggr, crowd = state
    return ([float(street == i) for i in range(4)] + [strength / 4, cost / 2]
            + [float(pos == i) for i in range(4)] + [float(aggr), crowd / 2])


class TabularQ:
    """Función Q en tabla. Un DQN la sustituiría implementando values() y update() sobre encode(state)."""

    def __init__(self):
        self.q = defaultdict(lambda: [0.0] * len(Q_ACTIONS))
        self.n = defaultdict(lambda: [0] * len(Q_ACTIONS))

    def values(self, state):
        return self.q[state]

    def update(self, state, a, target, alpha=None):
        self.n[state][a] += 1
        step = alpha if alpha is not None else 1 / self.n[state][a]  # sin alpha: media Monte Carlo
        self.q[state][a] += step * (target - self.q[state][a])

    def save(self, path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(self.dumps())

    @classmethod
    def load(cls, path):
        """Carga la tabla. Una tabla de otra versión del estado no es compatible: se empieza de cero."""
        return cls.loads(Path(path).read_text())

    def dumps(self):
        states = {json.dumps(k): {"q": self.q[k], "n": self.n[k]} for k in self.q}
        return json.dumps({"version": Q_TABLE_VERSION, "states": states})

    @classmethod
    def loads(cls, text):
        t = cls()
        data = json.loads(text)
        if not isinstance(data, dict) or data.get("version") != Q_TABLE_VERSION:
            return t
        for k, v in data["states"].items():
            key = tuple(json.loads(k))
            t.q[key], t.n[key] = v["q"], v["n"]
        return t


class QAgent:
    """Agente que aprende jugando.

    method='mc': Monte Carlo every-visit (media de retornos).
    method='q':  Q-learning con recompensa terminal (gamma = 1).
    La recompensa es el EV ajustado por all-in en ciegas grandes, no el resultado bruto:
    así ganar una mano con suerte no premia una mala decisión.
    """

    def __init__(self, table=None, method="mc", epsilon=0.1, alpha=0.05, seed=0, name="q-learning"):
        self.table, self.method, self.epsilon, self.alpha = table or TabularQ(), method, epsilon, alpha
        self.rng, self.name = random.Random(seed), name
        self.trajectory = defaultdict(list)  # por asiento: permite self-play con el mismo agente
        self.learning = True

    def legal(self, obs):
        acts = [1, 4]
        if obs.to_call > 0:
            acts.insert(0, 0)
        for a, frac in ((2, 0.5), (3, 1.0)):
            if self._size(obs, frac) < obs.stack:
                acts.append(a)
        return sorted(acts)

    @staticmethod
    def _size(obs, frac):
        return max(obs.min_raise, obs.to_call + round(frac * (obs.pot + obs.to_call)))

    def act(self, obs):
        self.bb = obs.big_blind
        state, legal = q_state(obs), self.legal(obs)
        if self.learning and self.rng.random() < self.epsilon:
            a = self.rng.choice(legal)  # exploración: probar decisiones distintas
        else:
            values = self.table.values(state)
            best = max(values[i] for i in legal)
            a = self.rng.choice([i for i in legal if values[i] == best])
        self.trajectory[obs.seat].append((state, a))
        name = Q_ACTIONS[a]
        values = self.table.values(state)
        self.last = {"state": list(state), "q": {Q_ACTIONS[i]: round(values[i], 3) for i in legal},
                     "explanation": f"Q-learning: mejor valor aprendido para este estado = '{name}'."}
        if name == "fold":
            return Action.FOLD, 0
        if name == "call":
            return (Action.CALL, obs.to_call) if obs.to_call else (Action.CHECK, 0)
        if name == "allin":
            return Action.ALL_IN, obs.stack
        return (Action.RAISE if obs.to_call else Action.BET), self._size(obs, 0.5 if name == "half" else 1.0)

    def end_hand(self, result, seat):
        steps = self.trajectory.pop(seat, [])
        if not self.learning or not steps:
            return
        reward = result.ev_net[seat] / self.bb  # en ciegas grandes
        for i, (state, a) in enumerate(steps):
            if self.method == "q" and i + 1 < len(steps):
                target = max(self.table.values(steps[i + 1][0]))
                self.table.update(state, a, target, self.alpha)
            elif self.method == "q":
                self.table.update(state, a, reward, self.alpha)
            else:
                self.table.update(state, a, reward)
