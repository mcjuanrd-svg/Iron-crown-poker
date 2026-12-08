# POKER AI TRAINER: Arquitectura

IA para Texas Hold'em No-Limit que aprende estrategias de su entrenador.
Solo funciona en simuladores locales: no tiene integración con plataformas reales.

## Stack

| Pieza | Elección | Por qué |
|---|---|---|
| Lenguaje | Python 3.12+ | Ecosistema de ML (numpy, scikit-learn, PyTorch) listo para fases futuras |
| Base de datos | SQLite (`sqlite3` de la stdlib) | Persistente, un solo archivo, sin servidor; migrable a PostgreSQL si hace falta |
| Evaluador de manos | Propio (stdlib) | Sin dependencias; suficiente para Monte Carlo de miles de manos |
| API + panel | `http.server` de la stdlib + HTML/JS/SVG sin framework | Cero dependencias, funciona sin internet; el panel no necesita build. Arranque: `python -m poker_ai.web` → http://127.0.0.1:8000 |
| Tests | `unittest` (stdlib) | Sin dependencias extra |
| ML (fase posterior) | scikit-learn / PyTorch | Se añade solo cuando exista historial de manos para entrenar |

## Módulos

Dependencias (de base a interfaz): analysis → engine → strategy → decision → agents → simulator / learning → web.
memory es independiente y la usan strategy, simulator, learning y web.

```
poker_ai/
  analysis.py   Motor matemático: evaluador de manos (verificado con las 2.598.960 manos de 5 cartas), Chen,
                outs, probabilidad de proyectos, pot odds, equity Monte Carlo por rangos, EV y riesgo.
  engine.py     Reglas para 2-9 jugadores: Hold'em No-Limit y Omaha Pot-Limit de 4 cartas (evaluador 2+3),
                ciegas, mínimos y máximos de subida, all-in corto, side pots, devolución de apuestas no igualadas,
                fichas impares, asientos eliminados fuera de la mano, EV ajustado por all-in, historial legible.
  memory.py     Persistencia SQLite (WAL) con puesta al día de bases antiguas.
  strategy.py   Instrucciones en español -> reglas (condiciones, acción, tipo, prioridad); conflictos y política.
  decision.py   Cerebro: equity, pot odds, EV por acción, reglas del entrenador y explicación.
  agents.py     Jugadores: motor+reglas (con modelo de rivales adaptativo), 6 perfiles de rival, agente Q-learning.
  simulator.py  Sesiones de miles de manos y estadísticas. CLI: python -m poker_ai.simulator --players 6 --hands 2000
  learning.py   Q-learning/Monte Carlo, comparación duplicate con IC 95% y PROPUESTAS DE MEJORA.
                CLI: python -m poker_ai.learning
  tournament.py Sit & Go "Justa Real": Hold'em, 3 jugadores, ciegas dobles cada 2 manos, eliminaciones y puestos.
  interactive.py Mesa jugable (1 persona + bots), Hold'em/Omaha, cash o Sit & Go, barajado con secrets.SystemRandom.
  lobby.py      Catálogo de Iron Crown Poker: Cash, Omaha y Sit & Go, niveles de bots (Escudero, Paladín, Campeón), ocupación real.
  bots.py       Catálogo único de bots (perfil, Cerebro con reglas aprobadas, Q-learning aprobado) y
                comprobación de variante. Configurable con data/bots.json.
  online/       Sala de jugadores (FastAPI + WebSockets, ver ONLINE.md): accounts.py, ledger.py (cartera),
                tables.py (mesas autoritativas y Sit & Go), app.py (API). python -m poker_ai.online
  web/          server.py: panel interno del entrenador, API JSON solo para localhost.
                static/: panel interno (backoffice) en /  ·  static/sala/: sala Iron Crown Poker en /sala/
                python -m poker_ai.web
  interactive.py: partida local por turnos, con un asiento humano y rivales simulados.
tests/          Unitarias, integración (servidor real) y auditoría.
data/           poker.db y q_table.json (se crean solos)
```

### Modos de funcionamiento

| Modo | Dónde |
|---|---|
| Entrenador | Panel → Entrenador (o `RuleBook.teach` desde Python) |
| Simulación | Panel → Simulador, o `python -m poker_ai.simulator` |
| Mesa activa | Panel → Mesa activa: juega una mano por turnos contra rivales simulados. |
| Análisis de manos | Panel → Cerebro (o `decision.decide`) |
| Evaluación de estrategias | Panel → Simulador → Entrenamiento autónomo, o `python -m poker_ai.learning` |

### Flujo de una decisión

```
engine (estado de la mesa) -> decision (analysis + reglas de strategy) -> acción + explicación
   -> memory (manos, decisiones, resultados por regla)
   -> learning (simula alternativas) -> proposals -> el entrenador acepta o rechaza
```

## Base de datos

| Tabla | Contenido |
|---|---|
| `instructions` | Todo lo que escribió el entrenador (nunca se borra) |
| `strategies` | Reglas: condiciones, acción, tipo, prioridad, peso, activa, veces aplicada, resultado |
| `hands` | Manos analizadas y simuladas: cartas, board, posición, resultado, EV, historial, reproducción |
| `decisions` | Decisiones del Cerebro con equity, pot odds, EV, reglas aplicadas y explicación |
| `errors` | Decisiones marcadas como error (entrenador o análisis de EV) |
| `simulations` | Evaluaciones de estrategias (BB/100, EV, IC 95%) |
| `proposals` | Propuestas de mejora y su estado (pendiente, aceptada, rechazada) |
| `settings` | Política de conflictos y progreso del entrenamiento |

## Fases realizadas

1. Arquitectura · 2. Cerebro y motor matemático · 3. Enseñanza por instrucciones · 4. Aprendizaje autónomo ·
5. Simulador 2-9 jugadores · 6. Panel · 7. Auditoría (ver AUDITORIA.md)
