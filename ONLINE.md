# Sala online Iron Crown Poker: servicios y desarrollo local

## Qué hay

| Proceso | Para qué | Puerto | Base de datos |
|---|---|---|---|
| `python -m poker_ai.online` | **Sala de jugadores**: cuentas, cartera, lobby, mesas en tiempo real | 8080 | `data/online.db` |
| `python -m poker_ai.web` | **Panel interno** del entrenador (reglas, simulador, aprendizaje). Solo localhost | 8000 | `data/poker.db` |

Las dos bases están **separadas**: las cuentas y las fichas de los jugadores no comparten base con las reglas
y los datos de aprendizaje del entrenador, y la sala no expone ninguna ruta del entrenador.

## Servicios necesarios

- **Python 3.12+** (probado con 3.14) y las dependencias de `requirements.txt`: FastAPI, Uvicorn y websockets.
- **Nada más** para un servidor único: SQLite viene con Python y funciona en modo WAL.
- **En producción**, además:
  - un proxy HTTPS delante (Caddy o Nginx) que reenvíe también los WebSockets (`/ws`);
  - copias de seguridad de `data/online.db`.
- **Cuándo pasar a PostgreSQL y Redis**: cuando haga falta **más de un proceso de servidor**. Hoy las mesas
  viven en la memoria de un proceso: con varios procesos, cada mesa tiene que estar en uno solo (enrutado por
  mesa) y el libro contable necesita una base con escritores concurrentes.

## Desarrollo local (Windows, PowerShell)

```powershell
cd poker_ai_trainer
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m poker_ai.online
```

Entra en http://127.0.0.1:8080/sala/.

Pruebas:

```powershell
.venv\Scripts\python -m unittest discover -s tests -t .
```

Con el Python normal (sin `.venv`) las pruebas de la sala online se omiten y el resto se ejecuta igual.

### Configuración (variables de entorno)

| Variable | Por defecto | Uso |
|---|---|---|
| `POKER_ONLINE_DB` | `data/online.db` | Ruta de la base de la sala |
| `POKER_ALLOWED_HOSTS` | `127.0.0.1,localhost` | Hosts aceptados (protección contra DNS rebinding). En producción, tu dominio |
| `POKER_SECURE_COOKIES` | (vacío) | `1` detrás de HTTPS: la cookie de sesión solo viaja cifrada |
| `POKER_TURN_SECONDS` | `14` | Tiempo para actuar (máximo 14 s) |
| `POKER_SITGO_FILL_SECONDS` | `20` | Espera de otros jugadores antes de completar un Sit & Go con bots |
| `POKER_TRUSTED_PROXY` | (vacío) | IP del proxy inverso (p. ej. `127.0.0.1`). Solo así se lee la IP real de `X-Forwarded-For` |
| `POKER_PAYMENTS_ENABLED` | (vacío) | Pagos de paquetes de fichas. **Debe seguir apagado** hasta la revisión de `LAUNCH.md` §8 |

Seguridad, moderación, copias y decisiones pendientes para el lanzamiento: ver **[LAUNCH.md](LAUNCH.md)**.

## Cómo funciona

- **El servidor manda**: tiene la baraja (barajada con `secrets.SystemRandom`), las cartas, los stacks, el bote,
  el turno, las acciones legales y el resultado. El navegador solo pide acciones.
- **Turnos**:
  - cada turno tiene un `action_id`; se rechazan las acciones fuera de turno, duplicadas o caducadas;
  - si se acaba el tiempo, el servidor actúa por ti: pasa si es gratis y, si hay apuesta, te retiras de la mano
    (sigues sentado y juegas la siguiente); en Cash, cinco manos seguidas sin responder te levantan al acabar la mano (fold, check o cualquier respuesta tuya pone la cuenta a cero).
- **Privacidad**: cada persona recibe solo sus cartas; las de los demás, solo en el showdown.
- **Reconexión**: el asiento se conserva; al reconectar, el WebSocket envía el estado completo.
- **Cartera (libro contable)**:
  - el saldo es la suma de movimientos inmutables (bienvenida, bono diario, buy-in, devolución al levantarse,
    inscripción, reembolso, premio de Sit & Go);
  - no hay retiros, canje ni transferencias entre usuarios.
- **Si el servidor se cae**:
  - el stack de cada persona se guarda tras cada mano;
  - al arrancar, las fichas de las mesas abiertas vuelven a la cartera y las inscripciones de torneos sin
    terminar se reembolsan.
- **Cuentas**:
  - invitado (con confirmación de 18+) o cuenta con usuario y contraseña (scrypt);
  - sesión en cookie `HttpOnly` + `SameSite=Lax`; en la base solo se guarda el hash del token.
- **Protecciones**:
  - CSRF: JSON obligatorio y `Origin` propio;
  - DNS rebinding: hosts permitidos;
  - límites de frecuencia: login y registro, entrar en mesas y mensajes del WebSocket.
- **Pagos**: no hay; no se guardan datos de tarjetas.

## Economía y tienda

- **Fichas virtuales sin valor de canje**: no se retiran, no se canjean por dinero ni se transfieren entre
  usuarios; el libro contable rechaza cualquier tipo de movimiento que no esté en su lista.
- **Fichas gratis**: 10.000 al empezar, un bono diario de 1.000 y un rescate de 2.000 una vez al día si tienes
  menos de 200 (y no estás sentado en una mesa). Las reglas se muestran en la tienda.
- **Cosméticos**: avatares, atuendos, fieltros y dorsos de la Colección Nocturna y los Sellos premium. Se
  compran con fichas y no dan ventaja. El avatar y el atuendo los ven los demás; el fieltro y el dorso, solo tú.
  Los bots nunca llevan cosméticos de persona.
- **Idempotencia**: cada movimiento tiene su clave. Repetir una compra (doble clic, reintento) no cobra dos
  veces; cada aviso de pago se procesa una sola vez.
- **Transparencia**: el historial de la cartera muestra cada movimiento con su motivo. Auditoría del libro:
  `ledger.audit()` (saldos negativos solo explicados por reembolsos).
- **Pagos con dinero: DESACTIVADOS**. Los paquetes se muestran, pero no se pueden comprar hasta que el dueño del
  producto revise los requisitos de cada mercado y tienda. Para activarlos (antes, probarlo en modo test):

  | Variable | Uso |
  |---|---|
  | `POKER_PAYMENTS_ENABLED=1` | Activa la compra de paquetes |
  | `STRIPE_SECRET_KEY` | Clave secreta de Stripe (empieza por `sk_test_` en pruebas) |
  | `STRIPE_WEBHOOK_SECRET` | Secreto del webhook `POST /api/payments/webhook` (eventos `checkout.session.completed` y `charge.refunded`) |

  Con los pagos activados:
  - **Pago alojado**: Stripe Checkout; aquí nunca hay datos de tarjeta.
  - **Acreditación**: las fichas solo se acreditan con el webhook firmado, y si el importe y la moneda coinciden.
  - **Reembolsos**: un reembolso retira las fichas, aunque el saldo quede negativo.
  - **Límite de gasto**: 100 € al mes por cuenta.
  - **Apps nativas**: App Store y Google Play exigen su propio sistema de compras dentro de la app.
  - **Sin probar contra Stripe real**: la integración está probada con eventos firmados localmente.

## Bots

- **Un solo catálogo** (`poker_ai/bots.py`). Cada bot es un agente del simulador; no hay un motor de estrategia aparte:

  | Tipo | Agente | Variantes |
  |---|---|---|
  | `profile` | ProfileBot (conservador, suelto, agresivo, muy agresivo, pasivo, farolero, impredecible), con `params` ajustables | Hold'em y Omaha |
  | `engine` | El Cerebro (equity, pot odds, EV) con un **conjunto de reglas aprobado** opcional | Hold'em |
  | `qlearning` | Agente Q con una **tabla aprobada**; en partidas reales no explora ni aprende | Hold'em |

- **Siempre identificados como IA**: insignia "BOT" en la mesa y la lista de bots de IA de cada mesa en el lobby.
  Nunca usan nombres ni avatares de persona.
- **Dificultad fija por mesa**: los bots de la sala no se adaptan a cada jugador.
- **Estrategias aprobadas**:
  - el operador copia a la base online una instantánea congelada de reglas del entrenador o de una tabla Q;
  - la sala nunca lee la base del entrenador ni datos de usuarios, así que ninguna instrucción privada llega a
    la partida de otra persona;
  - editar las reglas en el entrenador no cambia una copia ya aprobada.

  ```powershell
  .venv\Scripts\python -m poker_ai.online.botadmin approve-rules --id agresivo-v1 --name "Agresivo v1" --rules 1,4
  ```
  ```powershell
  .venv\Scripts\python -m poker_ai.online.botadmin approve-qtable --id aprendiz-v1 --name "Aprendiz v1"
  ```

- **Asignación por mesa** en `data/bots.json` (opcional; sin él se usan los niveles Escudero, Paladín y Campeón):

  ```json
  {"roster": {"cerebro_agresivo": {"label": "Cerebro agresivo", "kind": "engine", "ruleset": "agresivo-v1"},
              "tiburon": {"label": "Tiburón", "kind": "profile", "profile": "aggressive", "params": [0.35, 0.5, 0.2, 0.1]}},
   "tables": {"cash-4": ["cerebro_agresivo", "tiburon"]}}
  ```

  Al arrancar, la sala comprueba que cada bot sabe jugar la variante de su mesa y que su estrategia aprobada
  existe; si no, no arranca, para que el error no aparezca a mitad de una mano.
- **Registro**:
  - cada decisión de bot se guarda con su explicación (la del Cerebro, la del perfil o los valores Q) y la
    acción final que aplicó el motor;
  - el resultado de cada mano por bot va a `bot_results`;
  - ninguna ruta de jugador lo expone. Informe:

  ```powershell
  .venv\Scripts\python -m poker_ai.online.botadmin report
  ```

- **Antes de aprobar una tabla Q**, compárala con `python -m poker_ai.learning`: una tabla poco entrenada juega mal.

## Límites actuales

- **Una mesa por persona a la vez**.
- **Un solo proceso**: las mesas viven en memoria (ver "Cuándo pasar a PostgreSQL y Redis").
- **El motor sigue siendo un bucle por mano en un hilo por mesa**. Funciona con relojes de turno y
  reconexiones, pero si el servidor se reinicia, una mano a medias no se recupera: se devuelve el stack del
  final de la mano anterior. El motor por pasos (fase 1 del plan) permitiría guardar la mano en curso.
- **Recuperación de contraseña**: no existe (no hay email todavía).
