"""Pruebas de rendimiento. Uso: python -m tests.perf"""
import os
import random
import tempfile
import time

from poker_ai import analysis as A
from poker_ai import learning as L
from poker_ai.agents import EngineAgent, ProfileBot, QAgent
from poker_ai.decision import Situation, decide
from poker_ai.simulator import run_session
from poker_ai.web.server import App


def timed(label, fn, unit="", count=None):
    t = time.perf_counter()
    fn()
    dt = time.perf_counter() - t
    rate = f"  ({count / dt:,.0f} {unit}/s)" if count else ""
    print(f"{label:<58}{dt * 1000:>9.0f} ms{rate}")
    return dt


def main():
    rng = random.Random(1)
    hands7 = [rng.sample(A.DECK, 7) for _ in range(50_000)]
    timed("Evaluar 50.000 manos de 7 cartas", lambda: [A.hand_rank(h) for h in hands7], "manos", 50_000)
    hole = A.parse_cards("As Ks")
    timed("Equity Monte Carlo, 3.000 iteraciones, 1 rival", lambda: A.equity(hole, [], 1, 3000, rng=rng), "it", 3000)
    timed("Equity Monte Carlo, 3.000 iteraciones, 8 rivales", lambda: A.equity(hole, [], 8, 3000, rng=rng), "it", 3000)
    sit = Situation(hole=hole, pot=150, to_call=50, stack=1000, position="CO", players=3, history=["raise"])
    timed("Decisión completa del Cerebro (3.000 it., 2 equities)", lambda: decide(sit, 3000, rng))
    sit9 = Situation(hole=hole, pot=150, to_call=50, stack=1000, position="UTG", players=9)
    timed("Decisión completa del Cerebro, mesa de 9", lambda: decide(sit9, 3000, rng))

    hu = lambda: L.play_match(EngineAgent(iterations=100), ProfileBot("loose"), 250)
    timed("Simulación heads-up motor vs bot, 500 manos", hu, "manos", 500)
    six = lambda: run_session([EngineAgent(iterations=100, adapt=True)] + [ProfileBot(p, i) for i, p in enumerate(
        ["conservador", "agresivo", "muy agresivo", "pasivo", "farolero"])], list("abcdef"), hands=500, seed=1)
    timed("Simulación mesa de 6 (IA + 5 bots), 500 manos", six, "manos", 500)
    bots = lambda: run_session([ProfileBot(p, i) for i, p in enumerate(
        ["conservador", "agresivo", "muy agresivo", "pasivo", "farolero", "impredecible"])], list("abcdef"), hands=3000)
    timed("Simulación 6 bots, 3.000 manos", bots, "manos", 3000)
    timed("Entrenamiento Q-learning con self-play, 10.000 manos", lambda: L.train(QAgent(), hands=10_000), "manos", 10_000)

    app = App(os.path.join(tempfile.mkdtemp(), "perf.db"))
    timed("API: simular 2.000 manos y guardarlas con historial",
          lambda: (app.simulate({}, {"players": 6, "hands": 2000, "iterations": 60}), app.jobs.wait(600)), "manos", 2000)
    for name, call in (("overview", lambda: app.overview({}, {})), ("stats", lambda: app.stats({}, {})),
                       ("memory (500 manos)", lambda: app.memory({"limit": ["500"]}, {})),
                       ("analyze (3.000 it.)", lambda: app.analyze({}, {"hole": "As Ks", "pot": 150, "to_call": 50,
                                                                         "stack": 1000, "players": 3}))):
        timed(f"API: {name} con 2.000 manos en la base", call)


if __name__ == "__main__":
    main()
