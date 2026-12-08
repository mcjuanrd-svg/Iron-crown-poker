"""Sit & Go "Justa Real": Texas Hold'em, 3 jugadores, ciegas dobles cada 2 manos, gana quien se queda con todo.

Solo reglas de torneo: ciegas, eliminaciones, posiciones finales y botón. Todas las fichas son virtuales.
Premio: un solo ganador; el múltiplo de la inscripción se sortea una vez al crear el torneo (draw_prize_multiplier)
y lo paga la cartera (online/tables.py, Registry._sitgo_finished).
"""
from .engine import Game, shuffled_deck

RULES = {"variant": "holdem", "players": 3, "starting_stack": 500, "small_blind": 10, "big_blind": 20,
         "double_every": 2}


# 75 %: 2× la inscripción; el 25 % restante, 3×, 4× o 5× a partes iguales. 5× es el máximo (sin sumar otra inscripción).
PRIZE_MULTIPLIERS = (2, 3, 4, 5)


def draw_prize_multiplier(rng):
    """Múltiplo de la inscripción que se lleva el campeón, sorteado con `rng` (random.Random o SystemRandom)."""
    return 2 if rng.random() < 0.75 else rng.choice((3, 4, 5))


def blinds_for_hand(hand_index, small_blind=10, big_blind=20, double_every=2):
    """Ciegas de la mano número hand_index (desde 0): se duplican cada `double_every` manos."""
    factor = 2 ** (hand_index // double_every)
    return small_blind * factor, big_blind * factor


def next_button(stacks, button):
    """Siguiente asiento con fichas a la izquierda del botón actual."""
    n = len(stacks)
    for step in range(1, n + 1):
        seat = (button + step) % n
        if stacks[seat] > 0:
            return seat
    raise ValueError("No queda nadie con fichas")


def record_eliminations(places, start_stacks, end_stacks):
    """Añade a `places` los eliminados en esta mano: {asiento: puesto}.

    Si varios caen en la misma mano, queda por delante quien empezó la mano con más fichas;
    con el mismo stack inicial comparten puesto.
    """
    busted = [i for i in range(len(start_stacks)) if start_stacks[i] > 0 and end_stacks[i] == 0]
    alive = sum(1 for s in end_stacks if s > 0)
    for seat in busted:
        ahead = sum(1 for j in busted if start_stacks[j] > start_stacks[seat])
        places[seat] = alive + 1 + ahead
    if alive == 1:
        places[next(i for i, s in enumerate(end_stacks) if s > 0)] = 1
    return places


class SitAndGo:
    """Torneo completo con agentes (para simular y probar). La mesa interactiva usa las mismas funciones."""

    def __init__(self, agents, rng, rules=None):
        self.rules = {**RULES, **(rules or {})}
        if len(agents) != self.rules["players"]:
            raise ValueError(f"El Sit & Go es de {self.rules['players']} jugadores")
        self.agents, self.rng = agents, rng
        self.stacks = [self.rules["starting_stack"]] * len(agents)
        self.hand_index, self.button, self.places, self.results = 0, 0, {}, []

    @property
    def finished(self):
        return sum(1 for s in self.stacks if s > 0) <= 1

    @property
    def blinds(self):
        r = self.rules
        return blinds_for_hand(self.hand_index, r["small_blind"], r["big_blind"], r["double_every"])

    def play_hand(self):
        if self.finished:
            raise ValueError("El torneo ya terminó")
        sb, bb = self.blinds
        game = Game(small_blind=sb, big_blind=bb, variant=self.rules["variant"])
        start = list(self.stacks)
        res = game.play(self.agents, shuffled_deck(self.rng), button=self.button, rng=self.rng, stacks=start)
        for seat, agent in enumerate(self.agents):
            agent.end_hand(res, seat)
        self.stacks = [s + d for s, d in zip(start, res.net)]
        record_eliminations(self.places, start, self.stacks)
        self.results.append(res)
        self.hand_index += 1
        if not self.finished:
            self.button = next_button(self.stacks, res.button)
        return res

    def run(self, max_hands=500):
        while not self.finished and self.hand_index < max_hands:
            self.play_hand()
        return self.places
