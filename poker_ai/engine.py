"""Motor del juego de 2 a 9 jugadores: Texas Hold'em No-Limit y Omaha High Pot-Limit
de 4 cartas (PLO4) y de 5 cartas (PLO5).

Incluye ciegas, cuatro calles, mínimos de subida, límite de bote, all-in corto que no reabre la acción,
devolución de apuestas no igualadas, side pots, reparto de botes con fichas impares, asientos sin fichas
que se quedan fuera de la mano (torneos) y EV ajustado por equity cuando un all-in decide la mano.
"""
import random
from dataclasses import dataclass, field
from enum import Enum

from . import analysis as A


class Action(str, Enum):
    FOLD = "fold"
    CHECK = "check"
    CALL = "call"
    BET = "bet"
    RAISE = "raise"
    ALL_IN = "all_in"


STREET_CARDS = (("preflop", 0), ("flop", 3), ("turn", 4), ("river", 5))
EV_BUDGET = 2500  # evaluaciones de mano por all-in para el EV ajustado (exacto si cabe, Monte Carlo si no)
OMAHA_EV_BUDGET = 400  # cada evaluación de Omaha son 60 combinaciones (100 en PLO5): se reduce el presupuesto

# variante: (cartas propias, límite de apuesta)
VARIANTS = {"holdem": (2, "no_limit"), "omaha": (4, "pot_limit"), "omaha5": (5, "pot_limit")}


def holdem_rank(hole, board):
    return A.hand_rank(list(hole) + list(board))


RANKERS = {"holdem": holdem_rank, "omaha": A.omaha_rank, "omaha5": A.omaha_rank}
# Asientos entre la BB y el botón: los primeros se cuentan desde UTG y los últimos (hasta 3) hacia atrás desde el botón.
# 6-max: UTG HJ CO · 7: UTG LJ HJ CO · 8: UTG UTG+1 LJ HJ CO · 9: UTG UTG+1 UTG+2 LJ HJ CO · 10: … UTG+2 MP LJ HJ CO
EARLY_ORDER = ["UTG", "UTG+1", "UTG+2", "MP"]
LATE_ORDER = ["LJ", "HJ", "CO"]


def position_names(n, button):
    """{asiento: posición abreviada}. Heads-up: el botón es la ciega pequeña."""
    if n == 2:
        return {button: "BTN", 1 - button: "BB"}
    middle = n - 3
    late = min(max(middle - 1, 0), len(LATE_ORDER))
    names = ["BTN", "SB", "BB"] + EARLY_ORDER[:middle - late] + LATE_ORDER[len(LATE_ORDER) - late:]
    return {(button + i) % n: names[i] for i in range(n)}


def deal(deck, stacks, hole_count):
    """Cartas propias por asiento ({asiento: cartas}) y board: solo reciben los asientos con fichas, en orden."""
    seated = [i for i, s in enumerate(stacks) if s > 0]
    holes = {seat: deck[hole_count * pos:hole_count * pos + hole_count] for pos, seat in enumerate(seated)}
    return holes, deck[hole_count * len(seated):hole_count * len(seated) + 5]


def seat_positions(stacks, button):
    """Botón efectivo y {asiento: posición} contando solo los asientos con fichas ("" para los demás)."""
    seated = [i for i, s in enumerate(stacks) if s > 0]
    if button not in seated:
        button = next((s for s in seated if s > button), seated[0])
    names = position_names(len(seated), seated.index(button))
    positions = {i: "" for i in range(len(stacks))}
    positions.update({seated[j]: name for j, name in names.items()})
    return button, positions


@dataclass
class Observation:
    """Lo que ve un jugador cuando le toca actuar."""
    seat: int
    hole: list
    board: list
    pot: int                # bote total, incluidas las apuestas de esta calle
    to_call: int
    stack: int
    position: str
    history: list           # acciones de los demás jugadores en esta calle, en orden
    min_raise: int          # fichas mínimas a poner para subir (incluye to_call); == to_call si no puede subir
    big_blind: int
    street: str
    players: int = 2        # jugadores que siguen en la mano, incluido este
    opponents: list = field(default_factory=list)  # asientos de los rivales que siguen en la mano
    max_raise: int = None   # fichas máximas a poner (pot-limit); None = todo el stack (no-limit)
    variant: str = "holdem"


@dataclass
class HandResult:
    net: list                       # fichas ganadas/perdidas por asiento
    ev_net: list                    # igual, pero un all-in con cartas por salir se cuenta por equity
    board: list
    holes: list
    log: list = field(default_factory=list)   # (seat, street, action, fichas, to_call)
    positions: dict = field(default_factory=dict)
    pots: list = field(default_factory=list)  # (fichas, elegibles, ganadores)
    button: int = 0
    blinds: tuple = ()              # ((seat, fichas), (seat, fichas))
    folded: list = field(default_factory=list)
    showdown: bool = False
    payout: dict = field(default_factory=dict)  # fichas cobradas por asiento (botes ganados)


def _runouts(rest, to_come, rng, samples):
    if to_come == 0:
        return [()]
    if to_come == 1:
        return [(c,) for c in rest]
    if to_come == 2:
        return [(rest[i], rest[j]) for i in range(len(rest)) for j in range(i + 1, len(rest))]
    return [rng.sample(rest, to_come) for _ in range(samples)]


def award(pots, ranks, order):
    """Reparte cada bote entre los mejores elegibles. Fichas impares al primero a la izquierda del botón."""
    payout = {}
    detail = []
    for amount, eligible in pots:
        best = max(ranks[i] for i in eligible)
        winners = sorted((i for i in eligible if ranks[i] == best), key=order)
        share, odd = divmod(amount, len(winners))
        for k, w in enumerate(winners):
            payout[w] = payout.get(w, 0) + share + (1 if k < odd else 0)
        detail.append((amount, eligible, winners))
    return payout, detail


def pot_equity(holes, folded, board, pots, rng, samples=800, budget=None, rank=holdem_rank):
    """Fichas esperadas por asiento con las cartas que faltan: exacto con <= 2 cartas, Monte Carlo si no.

    budget: máximo de evaluaciones de mano. Si la enumeración exacta lo supera (all-in multijugador en el
    flop), se usa Monte Carlo con ese presupuesto: sigue siendo insesgado y mucho más rápido.
    """
    known = {c for i, h in enumerate(holes) for c in h} | set(board)
    rest = [c for c in A.DECK if c not in known]
    alive = [i for i in range(len(holes)) if not folded[i]]
    to_come = 5 - len(board)
    exact_size = {0: 1, 1: len(rest), 2: len(rest) * (len(rest) - 1) // 2}.get(to_come)
    if budget:
        samples = min(samples, max(100, budget // len(alive)))
    if budget and exact_size and exact_size * len(alive) > budget:
        runouts = [rng.sample(rest, to_come) for _ in range(samples)]
    else:
        runouts = _runouts(rest, to_come, rng, samples)
    expected = [0.0] * len(holes)
    for extra in runouts:
        full = list(board) + list(extra)
        ranks = {i: rank(holes[i], full) for i in alive}
        for amount, eligible in pots:
            best = max(ranks[i] for i in eligible)
            winners = [i for i in eligible if ranks[i] == best]
            for w in winners:
                expected[w] += amount / len(winners)
    return [e / len(runouts) for e in expected]


def heads_up_equity(hole_a, hole_b, board, rng, samples=1500):
    """Equity de hole_a contra una mano conocida."""
    return pot_equity([hole_a, hole_b], [False, False], board, [(1, [0, 1])], rng, samples)[0]


class Game:
    def __init__(self, stack=1000, small_blind=5, big_blind=10, variant="holdem"):
        if variant not in VARIANTS:
            raise ValueError(f"Variante desconocida: {variant}")
        self.stack, self.sb, self.bb, self.variant = stack, small_blind, big_blind, variant
        self.hole_count, limit = VARIANTS[variant]
        self.pot_limit = limit == "pot_limit"
        self.rank = RANKERS[variant]

    def play(self, agents, deck, button=0, rng=None, stacks=None, on_action=None):
        """Juega una mano. agents[i].act(Observation) -> (Action, fichas a poner ahora).

        deck: baraja ya mezclada. Los asientos con fichas reciben las cartas en orden de asiento
        (Hold'em 2, Omaha 4, Omaha de 5 cartas 5); el board son las 5 cartas siguientes. Un asiento con 0 fichas no recibe
        cartas ni actúa (jugador eliminado de un torneo).
        """
        n = len(agents)
        if not 2 <= n <= 9:
            raise ValueError("La mesa admite de 2 a 9 jugadores")
        rng = rng or random.Random(0)
        start = list(stacks) if stacks else [self.stack] * n
        stacks = list(start)
        if min(stacks) < 0:
            raise ValueError("Un stack no puede ser negativo")
        seated = [i for i in range(n) if stacks[i] > 0]
        if len(seated) < 2:
            raise ValueError("Hacen falta al menos 2 jugadores con fichas")
        k = self.hole_count
        used = deck[:k * len(seated) + 5]
        if len(set(used)) != len(used):
            raise ValueError("La baraja tiene cartas repetidas")
        dealt, full_board = deal(deck, stacks, k)
        holes = [dealt.get(i, []) for i in range(n)]
        invested, log = [0] * n, []
        folded = [stacks[i] == 0 for i in range(n)]  # sin fichas = fuera de la mano

        def next_in(seat):
            return next(s for s in seated if s > seat) if any(s > seat for s in seated) else seated[0]

        button, positions = seat_positions(stacks, button)
        if len(seated) == 2:
            sb_seat, bb_seat = button, next_in(button)
        else:
            sb_seat = next_in(button)
            bb_seat = next_in(sb_seat)
        order = lambda seat: (seat - button - 1) % n

        def put(seat, chips):
            chips = min(chips, stacks[seat])
            stacks[seat] -= chips
            invested[seat] += chips
            return chips

        blinds = ()
        ev_payout = None
        for street, n_board in STREET_CARDS:
            board = full_board[:n_board]
            bets = [0] * n
            if street == "preflop":
                blinds = ((sb_seat, put(sb_seat, self.sb)), (bb_seat, put(bb_seat, self.bb)))
                bets[sb_seat], bets[bb_seat] = blinds[0][1], blinds[1][1]
                if on_action:  # las ciegas también cambian stacks y bote: la mesa en vivo debe verlas
                    for (seat, chips), name in zip(blinds, ("small_blind", "big_blind")):
                        on_action({"seat": seat, "street": street, "action": name, "chips": chips, "to_call": 0,
                                   "pot": sum(invested), "bets": list(bets), "stacks": list(stacks),
                                   "folded": list(folded), "board": [], "positions": dict(positions)})
                first = (bb_seat + 1) % n
            else:
                first = (button + 1) % n
            self._betting_round(agents, holes, board, street, first, bets, stacks, invested, folded,
                                positions, log, put, on_action)
            self._refund_uncalled(bets, stacks, invested)
            if folded.count(False) == 1:
                break
            if ev_payout is None and n_board < 5 and sum(1 for i in range(n) if not folded[i] and stacks[i]) <= 1:
                ev_payout = pot_equity(holes, folded, board, self._pots(invested, folded), rng,
                                       budget=OMAHA_EV_BUDGET if self.pot_limit else EV_BUDGET, rank=self.rank)

        pots = self._pots(invested, folded)
        if folded.count(False) == 1:
            winner = folded.index(False)
            payout, detail, showdown = {winner: sum(invested)}, [(sum(invested), [winner], [winner])], False
        else:
            ranks = {i: self.rank(holes[i], full_board) for i in range(n) if not folded[i]}
            payout, detail = award(pots, ranks, order)
            showdown = True
        net = [payout.get(i, 0) - invested[i] for i in range(n)]
        ev_net = [ev_payout[i] - invested[i] for i in range(n)] if ev_payout and showdown else list(net)
        return HandResult(net, ev_net, list(full_board), holes, log, positions, detail, button, blinds,
                          folded, showdown, payout=dict(payout))

    def _betting_round(self, agents, holes, board, street, first, bets, stacks, invested, folded,
                       positions, log, put, on_action=None):
        n = len(agents)
        last_raise, acted, history, seat = self.bb, [False] * n, [], first
        while True:
            active = [i for i in range(n) if not folded[i]]
            if len(active) == 1:
                return
            can_act = [i for i in active if stacks[i] > 0]
            current = max(bets)
            needs = [i for i in can_act if not acted[i] or bets[i] < current]
            if len(can_act) == 1 and bets[can_act[0]] >= current:
                needs = []  # nadie con fichas contra quien apostar
            if not needs:
                return
            while seat not in needs:
                seat = (seat + 1) % n
            to_call = current - bets[seat]
            # quien ya actuó y solo afronta un all-in corto puede pagar o retirarse, no re-subir
            can_raise = not acted[seat] and len(can_act) > 1
            if not can_raise:
                min_raise = max_raise = min(stacks[seat], to_call)
            else:
                # pot-limit: igualar y después subir como mucho el bote resultante
                max_raise = min(stacks[seat], to_call + sum(invested) + to_call) if self.pot_limit else stacks[seat]
                min_raise = min(max_raise, to_call + max(last_raise, self.bb))
            obs = Observation(seat, holes[seat], board, sum(invested), to_call, stacks[seat], positions[seat],
                              [a for s, a in history if s != seat], min_raise, self.bb, street,
                              len(active), [i for i in active if i != seat], max_raise, self.variant)
            action, chips = self._normalize(*agents[seat].act(obs), obs, getattr(agents[seat], "real_fold", False))
            if not can_raise and chips > to_call:
                action, chips = self._normalize(Action.CALL, to_call, obs)
            if action == Action.FOLD:
                folded[seat] = True
            else:
                put(seat, chips)
                bets[seat] += chips
                if bets[seat] > current:
                    raise_size = bets[seat] - current
                    if raise_size >= last_raise:  # subida completa: reabre la acción a todos
                        last_raise = raise_size
                        for i in range(n):
                            if i != seat:
                                acted[i] = False
            acted[seat] = True
            history.append((seat, action.value))
            log.append((seat, street, action, chips, to_call))
            if on_action:
                on_action({"seat": seat, "street": street, "action": action.value, "chips": chips,
                           "to_call": to_call, "pot": sum(invested), "bets": list(bets),
                           "stacks": list(stacks), "folded": list(folded), "board": list(board),
                           "positions": dict(positions)})
            seat = (seat + 1) % n

    @staticmethod
    def _refund_uncalled(bets, stacks, invested):
        """La parte de una apuesta que nadie igualó vuelve a su dueño."""
        top = max(range(len(bets)), key=lambda i: bets[i])
        second = max(b for i, b in enumerate(bets) if i != top)
        excess = bets[top] - second
        if excess > 0:
            bets[top] -= excess
            stacks[top] += excess
            invested[top] -= excess

    @staticmethod
    def _pots(invested, folded):
        """Bote principal y side pots: [(fichas, asientos elegibles)]."""
        levels = sorted({invested[i] for i in range(len(invested)) if not folded[i] and invested[i] > 0})
        pots, prev = [], 0
        for level in levels:
            amount = sum(min(x, level) - min(x, prev) for x in invested)
            eligible = [i for i in range(len(invested)) if not folded[i] and invested[i] >= level]
            if amount:
                pots.append((amount, eligible))
            prev = level
        extra = sum(max(0, x - prev) for x in invested)  # fichas de retirados por encima del último nivel
        if extra and pots:
            pots[-1] = (pots[-1][0] + extra, pots[-1][1])
        return pots

    @staticmethod
    def _normalize(action, amount, obs, real_fold=False):
        """Convierte la intención del agente en una acción legal y las fichas que pone.

        real_fold: el agente es una persona y su "retirarse" es siempre retirarse, también sin apuesta pendiente.
        A los bots, retirarse sin nada que pagar se les convierte en pasar (gratis), como hasta ahora.
        """
        if action == Action.FOLD and real_fold:
            return Action.FOLD, 0
        if action in (Action.FOLD, Action.CHECK):
            return (Action.CHECK, 0) if obs.to_call == 0 else (Action.FOLD, 0)
        if action == Action.CALL:
            return (Action.CALL, min(obs.to_call, obs.stack)) if obs.to_call else (Action.CHECK, 0)
        chips = obs.stack if action == Action.ALL_IN else max(int(amount), obs.min_raise)
        cap = obs.stack if obs.max_raise is None else obs.max_raise
        chips = min(chips, obs.stack, max(cap, min(obs.to_call, obs.stack)))  # pot-limit: el máximo es el bote
        if chips <= obs.to_call:
            if obs.to_call == 0:
                return Action.CHECK, 0
            return (Action.ALL_IN if chips == obs.stack else Action.CALL), chips
        if chips == obs.stack:
            return Action.ALL_IN, chips
        # preflop siempre hay apuesta (la ciega grande): aumentar es RAISE aunque to_call sea 0
        return (Action.RAISE if obs.to_call or obs.street == "preflop" else Action.BET), chips


HeadsUpGame = Game  # compatibilidad con la fase 4


def shuffled_deck(rng):
    deck = list(A.DECK)
    rng.shuffle(deck)
    return deck


def format_history(res, names=None, big_blind=10):
    """Historial legible de una mano."""
    names = names or [f"Asiento {i}" for i in range(len(res.holes))]
    label = lambda s: f"{names[s]} ({res.positions[s]})"
    cards = lambda cs: " ".join(map(A.card_str, cs))
    lines = [f"Reparte {label(res.button)}"]
    for seat, chips in res.blinds:
        lines.append(f"{label(seat)} pone ciega de {chips}")
    for i, h in enumerate(res.holes):
        if h:  # un asiento eliminado no recibe cartas
            lines.append(f"{label(i)}: {cards(h)}")
    street = None
    for seat, st, action, chips, to_call in res.log:
        if st != street:
            street = st
            n_board = dict(STREET_CARDS)[st]
            lines.append(f"--- {st.upper()}" + (f" [{cards(res.board[:n_board])}]" if n_board else ""))
        lines.append(f"  {label(seat)}: {action.name}" + (f" {chips}" if chips else ""))
    if res.showdown:
        lines.append(f"--- SHOWDOWN [{cards(res.board)}]")
    for amount, _eligible, winners in res.pots:
        lines.append(f"Bote de {amount} para " + ", ".join(names[w] for w in winners))
    lines.append("Resultado: " + ", ".join(f"{names[i]} {x:+}" for i, x in enumerate(res.net)))
    return "\n".join(lines)
