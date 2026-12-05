"""Aprendizaje autónomo: simulación, comparación de estrategias, patrones y PROPUESTAS DE MEJORA.

Principios:
- Se mide el EV ajustado por all-in (equity x bote), no si se ganó la mano: el azar no premia malas decisiones.
- Heads-up: cada reparto se juega dos veces cambiando de asiento (duplicate).
- Mesas de 3-9: A y B juegan exactamente las mismas manos (cartas, botón y rivales sincronizados).
- En ambos casos las estrategias comparadas ven los mismos repartos: la diferencia no es suerte.
- La IA solo PROPONE. Ninguna regla del entrenador cambia hasta que él acepta la propuesta.
"""
import argparse
import json
import math
import random
from dataclasses import dataclass
from pathlib import Path

from .agents import (EngineAgent, ProfileBot, QAgent, TabularQ, POSITION_GROUPS, POSTFLOP_BUCKETS,
                     PREFLOP_BUCKETS, Q_ACTIONS)
from .engine import HeadsUpGame, shuffled_deck
from .strategy import KIND_NAMES, Rule, describe_conditions

DEFAULT_OPPONENTS = ("tight", "loose", "aggressive", "passive")
TABLE_OPPONENTS = ("tight", "aggressive", "maniac", "passive", "unpredictable", "bluffer")  # los 6 del simulador
GROUP_POSITIONS = {"early": ["UTG", "UTG+1", "UTG+2", "MP"], "middle": ["LJ", "HJ"], "late": ["CO", "BTN"],
                   "blinds": ["SB", "BB"]}
GROUP_NAMES = {"early": "posición inicial", "middle": "posición media", "late": "posición tardía",
               "blinds": "ciegas"}
STREET_NAMES = ("preflop", "flop", "turn", "river")
GAME = HeadsUpGame()

# ---------------------------------------------------------------- simulación


def play_match(agent, opponent, deals, seed=1, game=GAME, on_hand=None):
    """Juega `deals` repartos duplicados. Devuelve [(neto, ev_neto)] del agente por reparto (2 manos)."""
    results = []
    for i in range(deals):
        deck = shuffled_deck(random.Random(seed * 1_000_003 + i))
        net = ev = 0.0
        for seat in (0, 1):
            if hasattr(opponent, "rng"):
                opponent.rng.seed(seed * 7 + i * 2 + seat)  # el rival juega igual ante A y ante B
            agents = [agent, opponent] if seat == 0 else [opponent, agent]
            res = game.play(agents, deck, button=0, rng=random.Random(i))
            if on_hand:
                on_hand(res, seat)
            agent.end_hand(res, seat)
            opponent.end_hand(res, 1 - seat)
            net += res.net[seat]
            ev += res.ev_net[seat]
        results.append((net, ev))
    return results


def play_table(agent, opponents, hands, seed=1, players=6, game=GAME, on_hand=None):
    """Mesa de `players` jugadores: el agente en el asiento 0 y rivales con los perfiles dados (en ciclo).

    El botón rota y todo depende solo de (seed, mano): dos estrategias juegan exactamente las mismas manos.
    Devuelve [(neto, ev_neto)] del agente por mano.
    """
    if not 3 <= players <= 9:
        raise ValueError("play_table es para mesas de 3 a 9 jugadores")
    rivals = [ProfileBot(opponents[i % len(opponents)], seed=seed + i) for i in range(players - 1)]
    agents = [agent] + rivals
    results = []
    for h in range(hands):
        deck = shuffled_deck(random.Random(seed * 1_000_003 + h))
        for i, bot in enumerate(rivals):
            bot.rng.seed(seed * 7919 + h * 31 + i)  # los rivales juegan igual ante A y ante B
        res = game.play(agents, deck, button=h % players, rng=random.Random(h))
        if on_hand:
            on_hand(res, 0)
        for seat, a in enumerate(agents):
            a.end_hand(res, seat)
        results.append((res.net[0], res.ev_net[0]))
    return results


def _play(agent, who, deals, seed, players, on_hand=None):
    """Resultados por unidad y manos por unidad: reparto duplicado (2 manos) o mano de mesa (1)."""
    if players == 2:
        return play_match(agent, ProfileBot(who), deals, seed, on_hand=on_hand), 2
    return play_table(agent, who, deals, seed, players, on_hand=on_hand), 1


@dataclass
class Stats:
    hands: int
    bb100: float        # resultado real
    ev_bb100: float     # resultado ajustado por equity: mide la calidad de las decisiones
    ci95: float         # +- sobre ev_bb100


def _mean_ci(values):
    n = len(values)
    mean = sum(values) / n
    var = sum((v - mean) ** 2 for v in values) / (n - 1) if n > 1 else 0.0
    return mean, 1.96 * math.sqrt(var / n)


def to_bb100(per_unit, hands_per_unit=2, bb=GAME.bb):
    return per_unit / hands_per_unit / bb * 100


def summarize(results, hands_per_unit=2):
    net, _ = _mean_ci([r[0] for r in results])
    ev, ci = _mean_ci([r[1] for r in results])
    k = hands_per_unit
    return Stats(k * len(results), to_bb100(net, k), to_bb100(ev, k), to_bb100(ci, k))


def evaluate(agent, opponents=None, deals=200, seed=1, conn=None, book=None, label=None, players=2):
    """Rendimiento a largo plazo. Heads-up: contra cada perfil por separado. Mesa: todos los perfiles juntos.

    Si hay book, suma los resultados a cada regla que intervino.
    """
    def record(res, seat):
        if book and getattr(agent, "rules_used", None):
            book.record_result(agent.rules_used, round(res.ev_net[seat]))

    if players == 2:
        groups = [(p, p) for p in (opponents or DEFAULT_OPPONENTS)]
    else:
        groups = [(f"mesa de {players}", list(opponents or TABLE_OPPONENTS))]
    out = {}
    for key, who in groups:
        out[key] = summarize(*_play(agent, who, deals, seed, players, on_hand=record))
        if conn:
            s = out[key]
            rivals = who if isinstance(who, str) else ", ".join(who[i % len(who)] for i in range(players - 1))
            conn.execute("INSERT INTO simulations (label, opponent, hands, bb100, ev_bb100, ci95)"
                         " VALUES (?, ?, ?, ?, ?, ?)",
                         (label or getattr(agent, "name", "agente"), rivals, s.hands, s.bb100, s.ev_bb100, s.ci95))
    if conn:
        conn.commit()
    return out


@dataclass
class Comparison:
    hands: int
    a_bb100: float
    b_bb100: float
    diff_bb100: float       # B - A
    ci_low: float
    ci_high: float
    confidence: float       # P(B mejor que A)


def compare(agent_a, agent_b, opponents=None, deals=150, seed=1, players=2):
    """Comparación pareada A vs B sobre los mismos repartos y rivales.

    players=2: `deals` repartos duplicados contra cada perfil. players>2: `deals` manos en una mesa con todos.
    """
    groups = (opponents or DEFAULT_OPPONENTS) if players == 2 else [list(opponents or TABLE_OPPONENTS)]
    a_all, b_all, k = [], [], 2
    for who in groups:
        res_a, k = _play(agent_a, who, deals, seed, players)
        res_b, _ = _play(agent_b, who, deals, seed, players)
        a_all += [r[1] for r in res_a]
        b_all += [r[1] for r in res_b]
    diff, ci = _mean_ci([b - a for a, b in zip(a_all, b_all)])
    se = ci / 1.96
    confidence = 0.5 if se == 0 else 0.5 * (1 + math.erf(diff / se / math.sqrt(2)))
    return Comparison(2 * k * len(a_all), to_bb100(sum(a_all) / len(a_all), k),
                      to_bb100(sum(b_all) / len(b_all), k), to_bb100(diff, k), to_bb100(diff - ci, k),
                      to_bb100(diff + ci, k), confidence)


# ---------------------------------------------------------------- aprendizaje por refuerzo


def train(agent, opponents=None, hands=20000, seed=0, self_play=True, players=2):
    """Entrena un QAgent. Con self_play, una de cada dos manos juega contra sí mismo.

    opponents: nombres de perfil o agentes ya creados.
    players>2: mesas de N jugadores; en self-play ocupa todos los asientos, si no, uno al azar entre bots.
    """
    rng = random.Random(seed)
    opponents = opponents or (DEFAULT_OPPONENTS if players == 2 else TABLE_OPPONENTS)
    bots = [ProfileBot(p, seed + i) if isinstance(p, str) else p for i, p in enumerate(opponents)]
    agent.learning = True
    for i in range(hands):
        deck = shuffled_deck(rng)
        if players > 2:
            if self_play and i % 2:
                agents, seats = [agent] * players, range(players)
            else:
                seat = rng.randrange(players)
                agents = [bots[(i + k) % len(bots)] for k in range(players - 1)]
                agents.insert(seat, agent)
                seats = [seat]
            res = GAME.play(agents, deck, button=i % players, rng=rng)
            for s in seats:
                agent.end_hand(res, s)
        elif self_play and i % 2:
            res = GAME.play([agent, agent], deck, button=i % 2, rng=rng)
            agent.end_hand(res, 0)
            agent.end_hand(res, 1)
        else:
            bot, seat = bots[i % len(bots)], rng.randrange(2)
            agents = [agent, bot] if seat == 0 else [bot, agent]
            res = GAME.play(agents, deck, button=i % 2, rng=rng)
            agent.end_hand(res, seat)
    agent.learning = False
    return agent


GROUPS = {"fold": [0], "passive": [1], "aggressive": [2, 3, 4]}


def patterns(agent, min_visits=150):
    """Agrupa la tabla Q por (calle, fuerza, posición) y halla qué tipo de acción rinde más."""
    agg = {}
    for state, counts in agent.table.n.items():
        street, strength, _cost, pos, _aggr, _crowd = state
        key = (street, strength, pos)
        entry = agg.setdefault(key, {"n": [0] * len(Q_ACTIONS), "sum": [0.0] * len(Q_ACTIONS)})
        for a, n in enumerate(counts):
            entry["n"][a] += n
            entry["sum"][a] += n * agent.table.q[state][a]
    found = []
    for (street, strength, pos), e in agg.items():
        visits = sum(e["n"])
        if visits < min_visits:
            continue
        group_value = {}
        for g, acts in GROUPS.items():
            vals = [e["sum"][a] / e["n"][a] for a in acts if e["n"][a] >= 20]
            if vals:
                group_value[g] = max(vals)
        if len(group_value) < 2:
            continue
        ranked = sorted(group_value.items(), key=lambda kv: -kv[1])
        found.append({"street": STREET_NAMES[street], "strength": strength, "position": POSITION_GROUPS[pos],
                      "visits": visits, "best": ranked[0][0], "values": group_value,
                      "margin": ranked[0][1] - ranked[1][1]})
    return sorted(found, key=lambda p: -p["margin"] * math.sqrt(p["visits"]))


def pattern_text(p):
    if p["street"] == "preflop":
        lo, hi = PREFLOP_BUCKETS[p["strength"]]
        hand = f"Chen {max(lo, -1)}..{min(hi, 20)}"
    else:
        hand = POSTFLOP_BUCKETS[p["strength"]]
    values = ", ".join(f"{g} {v:+.2f}" for g, v in p["values"].items())
    return (f"{p['street']} / {GROUP_NAMES[p['position']]} / {hand}: mejor '{p['best']}' por {p['margin']:.2f} bb "
            f"({p['visits']} visitas; {values})")


def candidate_rules(found, top=3):
    """Convierte los patrones más claros en reglas experimentales candidatas."""
    rules = []
    for p in found:
        if p["best"] == "passive":
            continue  # 'pagar' no tiene estilo propio: no hay regla clara que proponer
        c = {"streets": [p["street"]], "positions": GROUP_POSITIONS[p["position"]]}
        if p["street"] == "preflop":
            lo, hi = PREFLOP_BUCKETS[p["strength"]]
            if lo > -99:
                c["chen_min"] = lo
            if hi < 99:
                c["chen_max"] = hi
        else:
            c["category_min"] = p["strength"]
            c["category_max"] = p["strength"] if p["strength"] < 4 else 8
        style = "aggressive" if p["best"] == "aggressive" else "conservative"
        rule = Rule(name="", description=f"Descubierta por Q-learning: {pattern_text(p)}",
                    conditions=c, action={"style": style}, kind="experimental", priority=3)
        rule.name = f"{describe_conditions(c)} → {'jugar agresivo' if style == 'aggressive' else 'jugar conservador'}"
        rules.append(rule)
        if len(rules) == top:
            break
    return rules


# ---------------------------------------------------------------- PROPUESTAS DE MEJORA


def _recommendation(cmp, rule=None):
    if cmp.ci_low > 0:  # todo el IC 95% por encima de cero (confianza unilateral >= 97,5%)
        text = "Aceptar: la alternativa rinde más con alta confianza."
    else:
        text = "Prometedora: el intervalo de confianza aún incluye el cero; conviene simular más manos antes de aceptar."
    if rule is not None and rule.kind == "mandatory":
        text += " Es una instrucción obligatoria del entrenador: solo tú decides."
    return text


def _save_proposal(conn, kind, current, alternative, cmp, rule_id=None, payload=None, rule=None):
    pid = conn.execute(
        "INSERT INTO proposals (kind, rule_id, current, alternative, payload, hands, current_bb100,"
        " alternative_bb100, diff_bb100, ci_low, ci_high, confidence, recommendation)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (kind, rule_id, current, alternative, payload, cmp.hands, cmp.a_bb100, cmp.b_bb100,
         cmp.diff_bb100, cmp.ci_low, cmp.ci_high, cmp.confidence, _recommendation(cmp, rule))).lastrowid
    conn.commit()
    return pid


def propose_improvements(book, qagent=None, opponents=None, deals=150, seed=1,
                         min_confidence=0.8, iterations=100, log=print, players=2):
    """Prueba alternativas a la estrategia actual y guarda como propuesta las que rinden más.

    players: 2 = heads-up duplicate; 3-9 = mesa con esos jugadores. No modifica ninguna regla:
    solo escribe en la tabla proposals.
    """
    rules = book.rules()
    current = EngineAgent(rules, iterations=iterations)
    where = "heads-up" if players == 2 else f"mesa de {players}"
    saved = []
    for rule in rules:  # ¿alguna regla del entrenador resta EV?
        log(f"Evaluando la regla #{rule.id} ({where}): {rule.name}")
        cmp = compare(current, EngineAgent([r for r in rules if r.id != rule.id], iterations=iterations),
                      opponents, deals, seed, players)
        if cmp.diff_bb100 > 0 and cmp.confidence >= min_confidence:
            saved.append(_save_proposal(
                book.db, "deactivate", f"Regla #{rule.id} ({KIND_NAMES[rule.kind]}) activa: {rule.name}",
                f"Desactivar la regla #{rule.id} (validado en {where})", cmp, rule_id=rule.id, rule=rule))
    if qagent is not None:  # ¿lo que descubrió el aprendizaje por refuerzo mejora la estrategia?
        for cand in candidate_rules(patterns(qagent)):
            log(f"Probando la regla candidata ({where}): {cand.name}")
            cmp = compare(current, EngineAgent(rules + [cand], iterations=iterations), opponents, deals, seed,
                          players)
            if cmp.diff_bb100 > 0 and cmp.confidence >= min_confidence:
                payload = json.dumps({"name": cand.name, "description": cand.description,
                                      "conditions": cand.conditions, "action": cand.action,
                                      "kind": cand.kind, "priority": cand.priority})
                saved.append(_save_proposal(book.db, "add", "Estrategia actual sin esta regla",
                                            f"Añadir regla experimental: {cand.name} (validado en {where})",
                                            cmp, payload=payload))
    return saved


def proposals(conn, status="pending"):
    return conn.execute("SELECT * FROM proposals WHERE status = ? ORDER BY confidence DESC", (status,)).fetchall()


def accept(book, proposal_id):
    """Solo el entrenador llama a esto: aplica la propuesta."""
    p = book.db.execute("SELECT * FROM proposals WHERE id = ?", (proposal_id,)).fetchone()
    if p is None or p["status"] != "pending":
        raise ValueError(f"La propuesta #{proposal_id} no existe o ya fue resuelta")
    if p["kind"] == "deactivate":
        book.update(p["rule_id"], active=False)
    else:
        data = json.loads(p["payload"])
        instruction_id = book.db.execute("INSERT INTO instructions (text) VALUES (?)",
                                         (f"Propuesta #{proposal_id} aceptada: {data['name']}",)).lastrowid
        book.add(Rule(**data), instruction_id)
    book.db.execute("UPDATE proposals SET status = 'accepted' WHERE id = ?", (proposal_id,))
    book.db.commit()


def reject(conn, proposal_id):
    if conn.execute("UPDATE proposals SET status = 'rejected' WHERE id = ? AND status = 'pending'",
                    (proposal_id,)).rowcount == 0:
        raise ValueError(f"La propuesta #{proposal_id} no existe o ya fue resuelta")
    conn.commit()


def format_proposals(rows):
    if not rows:
        return "PROPUESTAS DE MEJORA\n(no hay propuestas pendientes)"
    out = ["PROPUESTAS DE MEJORA"]
    for p in rows:
        out += [
            "",
            f"#{p['id']}",
            f"  Estrategia actual:       {p['current']}",
            f"  Estrategia alternativa:  {p['alternative']}",
            f"  Resultados:              {p['hands']} manos simuladas; actual {p['current_bb100']:+.1f} bb/100,"
            f" alternativa {p['alternative_bb100']:+.1f} bb/100 (EV ajustado)",
            f"  Diferencia:              {p['diff_bb100']:+.1f} bb/100"
            f" (IC 95%: {p['ci_low']:+.1f} a {p['ci_high']:+.1f})",
            f"  Nivel de confianza:      {p['confidence']:.0%}",
            f"  Recomendación:           {p['recommendation']}",
        ]
    return "\n".join(out)


# ---------------------------------------------------------------- uso desde la terminal


def main(argv=None):
    from .memory import DEFAULT_DB, connect
    from .strategy import RuleBook

    ap = argparse.ArgumentParser(description="Aprendizaje autónomo de POKER AI TRAINER")
    ap.add_argument("--train", type=int, default=20000, help="manos de entrenamiento Q-learning")
    ap.add_argument("--method", choices=("mc", "q"), default="mc")
    ap.add_argument("--deals", type=int, default=100,
                    help="heads-up: repartos duplicados por rival; mesa: manos por comparación")
    ap.add_argument("--players", type=int, default=2, help="jugadores por mesa (2-9)")
    ap.add_argument("--db", default=str(DEFAULT_DB))
    args = ap.parse_args(argv)
    if not 2 <= args.players <= 9:
        ap.error("--players debe estar entre 2 y 9")

    conn = connect(args.db)
    book = RuleBook(conn)
    q_path = Path(args.db).parent / "q_table.json"
    agent = QAgent(TabularQ.load(q_path) if q_path.exists() else None, method=args.method)
    where = "heads-up" if args.players == 2 else f"mesas de {args.players}"
    print(f"Entrenando Q-learning ({args.method}) {args.train} manos en {where} con self-play...")
    train(agent, hands=args.train, players=args.players)
    agent.table.save(q_path)

    print("\nPATRONES DESCUBIERTOS")
    for p in patterns(agent)[:8]:
        print(" -", pattern_text(p))

    print("\nRENDIMIENTO (EV ajustado, bb/100 ± IC 95%)")
    for label, a in (("q-learning", agent), ("motor + reglas", EngineAgent(book.rules(), iterations=100))):
        for prof, s in evaluate(a, deals=args.deals, conn=conn, label=label, players=args.players,
                                book=book if label != "q-learning" else None).items():
            print(f"  {label:<15} vs {prof:<10} {s.ev_bb100:+7.1f} ± {s.ci95:.1f}   (real {s.bb100:+.1f}, {s.hands} manos)")

    print()
    propose_improvements(book, agent, deals=args.deals, players=args.players)
    print("\n" + format_proposals(proposals(conn)))


if __name__ == "__main__":
    main()
