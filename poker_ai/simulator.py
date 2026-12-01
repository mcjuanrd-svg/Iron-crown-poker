"""Simulador de mesas de 2 a 9 jugadores: sesiones de miles de manos, estadísticas e historial.

Uso:  python -m poker_ai.simulator --players 6 --hands 2000
"""
import argparse
import json
import random
from collections import defaultdict
from dataclasses import dataclass, field

from . import analysis as A
from .engine import Action, Game, STREET_CARDS, format_history, shuffled_deck

STREET_BOARD = dict(STREET_CARDS)
VOLUNTARY = (Action.CALL, Action.BET, Action.RAISE, Action.ALL_IN)


def is_raise(action, chips, to_call):
    return action in (Action.BET, Action.RAISE, Action.ALL_IN) and chips > to_call


def is_bluff(hole, board):
    """Apuesta sin mano hecha: carta alta postflop o Chen <= 4 preflop (incluye semifaroles)."""
    if not board:
        return A.chen_score(hole) <= 4
    return A.hand_rank(list(hole) + list(board))[0] == 0


def hand_class(hole):
    (r1, s1), (r2, s2) = sorted(hole, reverse=True)
    if r1 == r2:
        return "pareja alta (TT+)" if r1 >= 10 else "pareja baja"
    if r2 >= 10:
        return "figuras (ambas T+)"
    if s1 == s2:
        return "suited conectadas" if r1 - r2 == 1 else "suited"
    return "offsuit"


@dataclass
class PlayerStats:
    hands: int = 0
    wins: int = 0
    chips: float = 0
    ev_chips: float = 0
    vpip: int = 0
    pfr: int = 0
    threebet: int = 0
    threebet_opp: int = 0
    aggressive: int = 0
    bluffs: int = 0
    showdowns: int = 0
    showdowns_won: int = 0
    by_position: dict = field(default_factory=lambda: defaultdict(lambda: [0, 0.0]))
    by_hand: dict = field(default_factory=lambda: defaultdict(lambda: [0, 0.0]))


class StatsBook:
    def __init__(self, big_blind=10):
        self.bb = big_blind
        self.players = defaultdict(PlayerStats)

    def add(self, res, names):
        for seat, name in enumerate(names):
            self._add_seat(self.players[name], res, seat)

    def _add_seat(self, p, res, seat):
        p.hands += 1
        p.chips += res.net[seat]
        p.ev_chips += res.ev_net[seat]
        p.wins += res.net[seat] > 0
        raises = 0
        vpip = pfr = three = opp = False
        for s, street, action, chips, to_call in res.log:
            raising = is_raise(action, chips, to_call)
            if s == seat:
                if street == "preflop":
                    vpip |= action in VOLUNTARY
                    pfr |= raising
                    if raises == 1:  # afronta una subida: oportunidad de 3-bet
                        opp = True
                        three |= raising
                if raising:
                    p.aggressive += 1
                    p.bluffs += is_bluff(res.holes[seat], res.board[:STREET_BOARD[street]])
            if street == "preflop" and raising:
                raises += 1
        p.vpip += vpip
        p.pfr += pfr
        p.threebet += three
        p.threebet_opp += opp
        if res.showdown and not res.folded[seat]:
            p.showdowns += 1
            p.showdowns_won += any(seat in winners for _a, _e, winners in res.pots)
        for bucket, key in ((p.by_position, res.positions[seat]), (p.by_hand, hand_class(res.holes[seat]))):
            bucket[key][0] += 1
            bucket[key][1] += res.net[seat]

    def bb100(self, chips, hands):
        return chips / self.bb / hands * 100 if hands else 0.0

    def summary(self, name):
        p = self.players[name]
        pct = lambda a, b: a / b if b else 0.0
        return {
            "manos": p.hands, "victorias": pct(p.wins, p.hands), "fichas": p.chips,
            "bb100": self.bb100(p.chips, p.hands), "ev_bb100": self.bb100(p.ev_chips, p.hands),
            "vpip": pct(p.vpip, p.hands), "pfr": pct(p.pfr, p.hands),
            "3bet": pct(p.threebet, p.threebet_opp), "faroles": pct(p.bluffs, p.aggressive),
            "showdown_ganados": pct(p.showdowns_won, p.showdowns),
        }

    def table(self):
        head = (f"{'Jugador':<16}{'Manos':>7}{'%Vict':>7}{'Fichas':>9}{'BB/100':>8}{'EV BB/100':>10}"
                f"{'VPIP':>6}{'PFR':>6}{'3-bet':>6}{'Farol':>6}")
        rows = [head, "-" * len(head)]
        for name in self.players:
            s = self.summary(name)
            rows.append(f"{name:<16}{s['manos']:>7}{s['victorias']:>7.0%}{s['fichas']:>+9.0f}{s['bb100']:>+8.1f}"
                        f"{s['ev_bb100']:>+10.1f}{s['vpip']:>6.0%}{s['pfr']:>6.0%}{s['3bet']:>6.0%}{s['faroles']:>6.0%}")
        return "\n".join(rows)

    def breakdown(self, name):
        p = self.players[name]
        out = []
        for title, bucket in (("Rendimiento por posición", p.by_position), ("Rendimiento por tipo de mano", p.by_hand)):
            out.append(f"{title} ({name}):")
            for key, (hands, chips) in sorted(bucket.items(), key=lambda kv: -self.bb100(kv[1][1], kv[1][0])):
                out.append(f"  {key:<22}{hands:>6} manos {self.bb100(chips, hands):>+9.1f} BB/100")
        return "\n".join(out)


def replay_json(res, names):
    """Mano en JSON para reproducirla paso a paso en el panel."""
    cards = lambda cs: [A.card_str(c) for c in cs]
    return json.dumps({
        "names": names, "holes": [cards(h) for h in res.holes], "board": cards(res.board),
        "positions": [res.positions[i] for i in range(len(names))], "button": res.button,
        "blinds": res.blinds, "log": [[s, st, a.value, c] for s, st, a, c, _tc in res.log],
        "pots": [[amount, winners] for amount, _e, winners in res.pots], "net": res.net,
        "ev_net": res.ev_net, "showdown": res.showdown, "folded": res.folded,
    }, ensure_ascii=False)


def run_session(agents, names, hands=1000, seed=0, game=None, persistent=False, conn=None, hero=None,
                keep_history=True, progress=None):
    """Juega `hands` manos rotando el botón. Devuelve (StatsBook, historial de HandResult).

    persistent=True: los stacks se mantienen entre manos y quien queda sin fichas recompra.
    conn + hero: guarda en la base de datos las manos del asiento `hero` con su historial.
    progress(n, res): se llama tras cada mano, antes de que los agentes la cierren.
    """
    if len(agents) != len(names) or len(set(names)) != len(names):
        raise ValueError("Cada agente necesita un nombre único")
    game = game or Game()
    rng = random.Random(seed)
    stacks = [game.stack] * len(agents)
    stats, history = StatsBook(game.bb), []
    for h in range(hands):
        res = game.play(agents, shuffled_deck(rng), button=h % len(agents), rng=rng,
                        stacks=stacks if persistent else None)
        if progress:
            progress(h + 1, res)
        for seat, agent in enumerate(agents):
            agent.end_hand(res, seat)
        stats.add(res, names)
        if persistent:
            stacks = [s + x if s + x >= game.bb else game.stack for s, x in zip(stacks, res.net)]
        if keep_history:
            history.append(res)
        if conn is not None and hero is not None:
            conn.execute("INSERT INTO hands (mode, hole_cards, board, position, result_chips, ev_chips, history,"
                         " replay) VALUES ('simulation', ?, ?, ?, ?, ?, ?, ?)",
                         (" ".join(map(A.card_str, res.holes[hero])), " ".join(map(A.card_str, res.board)),
                          res.positions[hero], res.net[hero], res.ev_net[hero], format_history(res, names),
                          replay_json(res, names)))
            conn.commit()  # una transacción por mano: el panel puede seguir escribiendo durante la simulación
    if conn is not None:
        conn.commit()
    return stats, history


def main(argv=None):
    from .agents import EngineAgent, PROFILES_ES, ProfileBot
    from .memory import DEFAULT_DB, connect
    from .strategy import RuleBook

    ap = argparse.ArgumentParser(description="Simulador de Texas Hold'em No-Limit")
    ap.add_argument("--players", type=int, default=6, help="jugadores en la mesa (2-9)")
    ap.add_argument("--hands", type=int, default=1000)
    ap.add_argument("--opponents", default=",".join(PROFILES_ES),
                    help="perfiles separados por coma: " + ", ".join(PROFILES_ES))
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--db", default=str(DEFAULT_DB))
    args = ap.parse_args(argv)
    if not 2 <= args.players <= 9:
        ap.error("--players debe estar entre 2 y 9")

    conn = connect(args.db)
    profiles = [p.strip() for p in args.opponents.split(",") if p.strip()]
    rivals = [profiles[i % len(profiles)] for i in range(args.players - 1)]
    agents = [EngineAgent(RuleBook(conn).rules(), iterations=100, adapt=True)]
    names = ["POKER AI"]
    for i, prof in enumerate(rivals):
        agents.append(ProfileBot(prof, seed=args.seed + i))
        names.append(f"{prof} {i + 1}")
    print(f"Mesa de {args.players} jugadores, {args.hands} manos...")
    stats, history = run_session(agents, names, args.hands, args.seed, conn=conn, hero=0)
    print("\n" + stats.table() + "\n")
    print(stats.breakdown("POKER AI"))
    print("\nPerfiles que la IA ha deducido de cada rival:")
    for seat in range(1, args.players):
        print(f"  {names[seat]:<16} -> {agents[0].model.profile(seat)}")
    print("\nÚltima mano:\n" + format_history(history[-1], names))


if __name__ == "__main__":
    main()
