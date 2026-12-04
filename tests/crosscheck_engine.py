"""Comprobación cruzada (no la ejecuta unittest). Uso: python -m tests.crosscheck_engine

Auditoría independiente: evaluador ingenuo de 5 cartas contra hand_rank/omaha_rank y fuzzing de apuestas."""
import itertools, random, sys
from collections import Counter
sys.path.insert(0, ".")
from poker_ai import analysis as A
from poker_ai.engine import Game, Action, shuffled_deck

def naive5(cards):
    ranks = sorted((r for r, _ in cards), reverse=True)
    flush = len({s for _, s in cards}) == 1
    uniq = sorted(set(ranks), reverse=True)
    straight = None
    if len(uniq) == 5 and uniq[0] - uniq[4] == 4: straight = uniq[0]
    if uniq == [14, 5, 4, 3, 2]: straight = 5
    cnt = Counter(ranks)
    order = sorted(cnt, key=lambda r: (cnt[r], r), reverse=True)
    shape = sorted(cnt.values(), reverse=True)
    if straight and flush: return (8, straight)
    if shape[0] == 4: return (7, *order)
    if shape == [3, 2]: return (6, *order)
    if flush: return (5, *ranks)
    if straight: return (4, straight)
    if shape[0] == 3: return (3, *order)
    if shape == [2, 2, 1]: return (2, *order)
    if shape[0] == 2: return (1, *order)
    return (0, *ranks)

def best_naive(cards): return max(naive5(c) for c in itertools.combinations(cards, 5))
def omaha_naive(hole, board):
    return max(naive5([*h, *b]) for h in itertools.combinations(hole, 2) for b in itertools.combinations(board, 3))
sign = lambda x, y: (x > y) - (x < y)

rng = random.Random(7)
bad = 0
for _ in range(20000):
    d = rng.sample(A.DECK, 14)
    a, b = d[:7], d[7:]
    if sign(A.hand_rank(a), A.hand_rank(b)) != sign(best_naive(a), best_naive(b)): bad += 1
    if A.hand_rank(a)[0] != best_naive(a)[0]: bad += 1
print("Hold'em 7 cartas: 20.000 pares, discrepancias:", bad)

bad = 0
for _ in range(4000):
    d = rng.sample(A.DECK, 13)
    board, h1, h2 = d[:5], d[5:9], d[9:13]
    n = rng.choice([3, 4, 5]); bd = board[:n]
    if sign(A.omaha_rank(h1, bd), A.omaha_rank(h2, bd)) != sign(omaha_naive(h1, bd), omaha_naive(h2, bd)): bad += 1
    if A.omaha_rank(h1, bd)[0] != omaha_naive(h1, bd)[0]: bad += 1
print("Omaha: 4.000 pares (flop/turn/river), discrepancias:", bad)

P = A.parse_cards
traps = [  # (hole, board, categoría esperada)
    ("Ah 2c 3d 4s", "Kh Qh Jh Th 9h", 4),   # 5 corazones en la mesa + 1 propio: no hay color, sí escalera?
    ("Ah Kh 2c 3d", "Qh Jh Th 5s 6d", 8),   # escalera real con 2 propias
    ("As Ad Ah 2c", "Kd Kc 7s 8h 9d", 6),   # trío propio no cuenta entero: AA + KK? -> full con AA+K? no: 2 propias+3 board
    ("Qs Js 2d 3c", "As Ks Ts 4h 5h", 8),   # escalera de color con 2 propias
    ("8c 8d 2h 3s", "8h 8s Kc Qd Jh", 6),   # cuatro ochos imposibles (solo 2 del board) -> full?
]
for hole, board, _ in traps:
    h, b = P(hole), P(board)
    print(f"  {hole} | {board}: omaha={A.omaha_rank(h, b)} naive={omaha_naive(h, b)}")

# ---------------------------------------------------------------- fuzzing de apuestas
class RandomAgent:
    def __init__(self, rng): self.rng = rng
    def act(self, obs):
        self.obs = obs
        a = self.rng.choice(list(Action))
        return a, self.rng.choice([0, 1, obs.min_raise, obs.to_call, obs.stack, 10**6, -50, obs.pot * 3])

issues = Counter()
for variant in ("holdem", "omaha"):
    for g in range(3000):
        n = rng.randint(2, 6)
        stacks = [rng.choice([0, 1, 7, 50, 300, 1000, 5000]) if g % 3 else 500 for _ in range(n)]
        if sum(1 for s in stacks if s > 0) < 2: stacks[0] = stacks[1] = 400
        game = Game(500, 10, 20, variant)
        agents = [RandomAgent(rng) for _ in range(n)]
        events = []
        def on(ev):
            if ev["action"] in ("small_blind", "big_blind"): return
            events.append(ev)
        # interceptar observaciones para validar cada acción
        orig = Game._normalize
        def check(action, amount, obs, real_fold=False, _orig=orig):
            act, chips = _orig(action, amount, obs, real_fold)
            if chips < 0 or chips > obs.stack: issues["chips fuera del stack"] += 1
            if act in (Action.RAISE, Action.BET) and obs.max_raise is not None and chips > obs.max_raise: issues["supera pot-limit"] += 1
            if act in (Action.RAISE, Action.BET) and chips < obs.min_raise: issues["subida menor que la mínima"] += 1
            if act == Action.CHECK and obs.to_call: issues["check con apuesta pendiente"] += 1
            if variant == "omaha" and obs.max_raise is not None and obs.max_raise > obs.to_call + obs.pot + obs.to_call: issues["max_raise mal calculado"] += 1
            return act, chips
        Game._normalize = staticmethod(check)
        try:
            res = game.play(agents, shuffled_deck(rng), button=rng.randrange(n), rng=rng, stacks=list(stacks), on_action=on)
        except Exception as exc:
            issues[f"excepción {type(exc).__name__}: {exc}"] += 1
            continue
        finally:
            Game._normalize = staticmethod(orig)
        final = [stacks[i] + res.net[i] for i in range(n)]
        if sum(res.net) != 0: issues["suma de net != 0"] += 1
        if abs(sum(res.ev_net)) > 1e-6: issues["ev_net no suma ~0"] += 1
        if sum(final) != sum(stacks): issues["fichas no se conservan"] += 1
        if any(f < 0 for f in final): issues["stack negativo"] += 1
        if any(stacks[i] == 0 and final[i] != 0 for i in range(n)): issues["eliminado recibe fichas"] += 1
print("Fuzzing 6.000 manos (Hold'em y Omaha, 2-6 jugadores, stacks raros, acciones aleatorias):", dict(issues) or "sin problemas")
