"""Motor matemático: evaluador, outs, pot odds, equity Monte Carlo, EV y riesgo."""
import functools
import itertools
import math
import random
import zlib
from collections import Counter, defaultdict

RANKS = "23456789TJQKA"
SUITS = "shdc"
SUIT_SYMBOLS = {"s": "♠", "h": "♥", "d": "♦", "c": "♣"}
DECK = [(r, s) for r in range(2, 15) for s in SUITS]

CATEGORY_NAMES = [
    "carta alta", "pareja", "doble pareja", "trío", "escalera",
    "color", "full house", "póker", "escalera de color",
]


def parse_cards(text):
    """'As Kh' o 'A♠ K♥' o '10s' -> [(14,'s'), (13,'h')]."""
    symbol_to_suit = {v: k for k, v in SUIT_SYMBOLS.items()}
    cards = []
    for token in text.replace(",", " ").split():
        rank_txt, suit = token[:-1].upper(), symbol_to_suit.get(token[-1], token[-1].lower())
        rank_txt = "T" if rank_txt == "10" else rank_txt
        if len(rank_txt) != 1 or rank_txt not in RANKS or suit not in SUITS:
            raise ValueError(f"Carta inválida: {token!r}")
        cards.append((RANKS.index(rank_txt) + 2, suit))
    if len(set(cards)) != len(cards):
        raise ValueError(f"Cartas repetidas en: {text!r}")
    return cards


def card_str(card):
    return RANKS[card[0] - 2] + SUIT_SYMBOLS[card[1]]


STRAIGHT_MASKS = [(high, 0b11111 << (high - 4)) for high in range(14, 4, -1)]


def _straight_high(ranks):
    """Carta más alta de la mejor escalera (0 si no hay). Máscara de bits: es el punto caliente del evaluador."""
    mask = 0
    for r in ranks:
        mask |= 1 << r
    if mask & (1 << 14):
        mask |= 1 << 1  # A también vale 1 (A-2-3-4-5)
    for high, window in STRAIGHT_MASKS:
        if mask & window == window:
            return high
    return 0


def hand_rank(cards):
    """Mejor mano de 5 a 7 cartas como tupla comparable: (categoría, desempates...)."""
    ranks = [r for r, _ in cards]
    by_suit = defaultdict(list)
    for r, s in cards:
        by_suit[s].append(r)
    flush = next((sorted(v, reverse=True) for v in by_suit.values() if len(v) >= 5), None)
    if flush and (sf := _straight_high(flush)):
        return (8, sf)
    groups = sorted(Counter(ranks).items(), key=lambda x: (x[1], x[0]), reverse=True)
    if groups[0][1] == 4:
        return (7, groups[0][0], max((r for r in ranks if r != groups[0][0]), default=0))
    trips = [r for r, c in groups if c == 3]
    pairs = [r for r, c in groups if c == 2]
    if trips and (len(trips) > 1 or pairs):
        return (6, trips[0], max(trips[1:] + pairs))
    if flush:
        return (5, *flush[:5])
    if st := _straight_high(ranks):
        return (4, st)
    if trips:
        return (3, trips[0], *sorted((r for r in ranks if r != trips[0]), reverse=True)[:2])
    if len(pairs) >= 2:
        p1, p2 = pairs[:2]
        return (2, p1, p2, max((r for r in ranks if r not in (p1, p2)), default=0))
    if pairs:
        return (1, pairs[0], *sorted((r for r in ranks if r != pairs[0]), reverse=True)[:3])
    return (0, *sorted(ranks, reverse=True)[:5])


def chen_score(hole):
    """Fórmula de Chen para fuerza preflop (AA=20, 72o=-1)."""
    (r1, s1), (r2, s2) = sorted(hole, reverse=True)
    points = {14: 10, 13: 8, 12: 7, 11: 6}
    score = points.get(r1, r1 / 2)
    if r1 == r2:
        return max(5, score * 2)
    if s1 == s2:
        score += 2
    gap = r1 - r2 - 1
    score -= {0: 0, 1: 1, 2: 2, 3: 4}.get(gap, 5)
    if gap <= 1 and r1 < 12:
        score += 1
    return math.ceil(score)


# Puntuación Chen mínima con la que un rival de ese perfil entra al bote.
# "strong" es el rango con el que se paga una apuesta grande (TT+, AQs+, AK).
def omaha_rank(hole, board):
    """Mejor mano de Omaha (PLO4 o PLO5): exactamente 2 de las 4 o 5 cartas propias y exactamente 3 del board
    (60 combinaciones con 4 cartas, 100 con 5).

    No usa la mejor mano de 7+ cartas de Hold'em: en Omaha un color o una escalera del board no cuentan
    si no se completan con dos cartas propias.
    """
    if len(hole) not in (4, 5) or not 3 <= len(board) <= 5:
        raise ValueError("Omaha necesita 4 o 5 cartas propias y de 3 a 5 comunitarias")
    return max(hand_rank([*h, *b]) for h in itertools.combinations(hole, 2)
               for b in itertools.combinations(board, 3))


def omaha_preflop_strength(hole):
    """Fuerza preflop aproximada de 4 o 5 cartas, 0..1: mejor pareja de Chen + doble palo - tríos (manos muertas).

    shortcut: heurística sencilla para los bots por perfil; un modelo de equity de Omaha la afinaría.
    """
    best = max(chen_score(list(p)) for p in itertools.combinations(hole, 2))
    suits = Counter(s for _, s in hole)
    ranks = Counter(r for r, _ in hole)
    pairs = sum(1 for v in suits.values() if v == 2)  # palos con 2 cartas: colores con dos propias (PLO4 igual que antes)
    bonus = 2 if pairs >= 2 else 1 if pairs else 0
    penalty = 3 if max(ranks.values()) >= 3 else 0
    return max(0.0, min(1.0, (best + bonus - penalty + 1) / 21))


PROFILE_MIN_CHEN = {"tight": 7, "passive": 4, "strong": 10}


@functools.lru_cache(maxsize=None)
def _range_combos(min_chen):
    """Todas las manos de 2 cartas con Chen >= min_chen."""
    return [h for h in itertools.combinations(DECK, 2) if chen_score(h) >= min_chen]


@functools.lru_cache(maxsize=200_000)
def cached_equity(hole, board, opponents, iterations, profiles):
    """Equity determinista por situación (semilla fija): rápida y sin ruido entre estrategias comparadas."""
    seed = zlib.crc32(repr((hole, board, opponents, profiles)).encode())
    return equity(list(hole), list(board), opponents, iterations, list(profiles), random.Random(seed))


def equity(hole, board=(), opponents=1, iterations=3000, profiles=None, rng=None):
    """Equity de hole contra `opponents` rivales por Monte Carlo (empates se reparten).

    profiles: lista de perfiles por rival; 'tight'/'passive' restringen su rango de manos.
    """
    rng = rng or random.Random()
    board = list(board)
    profiles = list(profiles or [])[:opponents] + ["normal"] * (opponents - len(profiles or []))
    known = set(hole) | set(board)
    deck = [c for c in DECK if c not in known]
    to_come = 5 - len(board)
    pools = [[h for h in _range_combos(PROFILE_MIN_CHEN.get(p, -99)) if not known & set(h)]
             for p in profiles]
    total = 0.0
    for _ in range(iterations):
        used = set()
        opp_hands = []
        for pool in pools:
            for _try in range(100):  # se descartan solo las manos que chocan con otro rival
                hand = rng.choice(pool)
                if hand[0] not in used and hand[1] not in used:
                    break
            used.update(hand)
            opp_hands.append(hand)
        full_board = board + rng.sample([c for c in deck if c not in used], to_come)
        mine = hand_rank(list(hole) + full_board)
        best_opp = max(hand_rank(list(h) + full_board) for h in opp_hands)
        if mine > best_opp:
            total += 1
        elif mine == best_opp:
            ties = sum(hand_rank(list(h) + full_board) == mine for h in opp_hands)
            total += 1 / (ties + 1)
    return total / iterations


def outs(hole, board):
    """Cartas que mejoran la mano en el flop/turn: {'improve', 'flush', 'straight'}.

    Solo cuenta mejoras que usan las cartas propias (no las que mejoran solo el board).
    """
    if not 3 <= len(board) <= 4:
        raise ValueError("Las outs solo se calculan en flop o turn")
    known = list(hole) + list(board)
    current = hand_rank(known)[0]
    result = {"improve": 0, "flush": 0, "straight": 0}
    for card in DECK:
        if card in known:
            continue
        new = hand_rank(known + [card])[0]
        if new > current and new > hand_rank(list(board) + [card])[0]:
            result["improve"] += 1
            if new in (5, 8) and current < 5:
                result["flush"] += 1
            elif new == 4 and current < 4:
                result["straight"] += 1
    return result


MADE_KEYS = ["high_card", "pair", "two_pair", "trips", "straight", "flush", "full_house", "quads", "straight_flush"]
MADE_LEDS = [None, None, 7, 8, 8, 8, 9, 9, 9]  # carta alta y pareja dependen de la mano (abajo)


@functools.lru_cache(maxsize=4096)
def hand_meter(hole, board, omaha=False):
    """Medidor de la mano actual (no es probabilidad de ganar): {"made", "draw", "leds" 1-9}.

    made: mejor mano hecha con hand_rank / omaha_rank (las mismas reglas que reparten el bote).
    draw: proyecto de color o escalera en flop/turn que use las cartas propias ("flush", "straight",
    "gutshot", "flush_straight"), o None. hole y board: tuplas de cartas (rank, palo).
    """
    def rank(b):
        if omaha and not b and len(hole) == 5:  # PLO5 preflop: 5 cartas propias no forman color ni escalera
            return max(hand_rank(list(c)) for c in itertools.combinations(hole, 4))
        return omaha_rank(hole, b) if omaha and b else hand_rank([*hole, *b])

    made = rank(board)
    cat = made[0]
    key = "royal_flush" if made[:2] == (8, 14) else MADE_KEYS[cat]
    flush = straight = 0
    if 3 <= len(board) <= 4 and cat < 4:
        known = set(hole) | set(board)
        for card in DECK:
            if card in known:
                continue
            new = rank((*board, card))[0]
            if new <= cat or new <= hand_rank([*board, card])[0]:
                continue  # solo cuentan las mejoras que usan tus cartas
            flush += new in (5, 8)
            straight += new == 4
    draw = ("flush_straight" if flush and straight >= 4 else "flush" if flush
            else "straight" if straight >= 8 else "gutshot" if straight else None)
    on_board = len(board) >= 3 and cat == hand_rank(list(board))[0]  # la mano es la del board: la comparten todos
    if MADE_LEDS[cat]:
        leds = 7 if on_board else MADE_LEDS[cat]
    elif cat == 1:
        pair = made[1]
        top = max((r for r, _ in board), default=0)
        if not board:  # pareja servida: 22-66, 77-TT, JJ+
            leds = 4 if pair < 7 else 5 if pair < 11 else 6
        else:  # sobrepareja, pareja máxima o pareja floja
            leds = 3 if on_board else 6 if pair > top else 5 if pair == top else 4
        leds = min(6, leds + bool(draw))
    else:  # carta alta: lo que cuenta es el proyecto, o lo alta que sea
        high = max(r for r, _ in hole)
        leds = {"flush_straight": 6, "flush": 5, "straight": 5, "gutshot": 4}.get(draw) or (3 if high == 14 else 2 if high >= 11 else 1)
    return {"made": key, "draw": draw, "leds": leds}


def draw_probability(n_outs, unseen, cards_to_come):
    """Probabilidad exacta de ligar al menos una out en las próximas cartas."""
    if cards_to_come <= 0 or n_outs <= 0:
        return 0.0
    return 1 - math.comb(unseen - n_outs, cards_to_come) / math.comb(unseen, cards_to_come)


def pot_odds(to_call, pot):
    """Equity mínima para que pagar sea rentable. pot incluye todas las apuestas actuales."""
    return to_call / (pot + to_call) if to_call > 0 else 0.0


def ev_call(eq, pot, to_call):
    return eq * (pot + to_call) - to_call


def ev_check(eq, pot):
    # shortcut: asume showdown sin más apuestas; mejorar con árbol de juego en fases futuras
    return eq * pot


def ev_bet(eq, pot, to_call, invest, fold_eq):
    """EV de apostar/subir poniendo `invest` fichas (incluye el to_call).

    Si el rival paga, iguala la subida: el bote final es pot + invest + (invest - to_call).
    shortcut: modela un solo rival que paga; en botes multijugador infravalora el bote final.
    Mejorar con un modelo de cuántos rivales pagan cuando se use mucho en mesas grandes.
    """
    final_pot = pot + invest + (invest - to_call)
    return fold_eq * pot + (1 - fold_eq) * (eq * final_pot - invest)


def risk(invest, stack, eq):
    """Fracción del stack expuesta ponderada por la probabilidad de perder (0..1)."""
    return 0.0 if stack <= 0 else min(1.0, invest / stack) * (1 - eq)
