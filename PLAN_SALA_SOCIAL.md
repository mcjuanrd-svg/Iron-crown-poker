# Plan: de POKER AI TRAINER a sala de póker social

Fecha: 01/12/2026 · Estado: **propuesta, sin código cambiado**

## 0. Reglas del producto (no negociables)

- **Sin dinero real en juego**: no hay apuestas con dinero, retiros, canje ni premios con valor fuera de la plataforma.
- **Las fichas virtuales se compran, pero nunca vuelven a ser dinero**, y **no se pueden transferir entre usuarios**.
- **Los bots siempre aparecen identificados como bots**: insignia visible, nombre que lo indica y nunca una identidad falsa de persona. Juegan sin ver cartas ocultas.
- **Solo mayores de edad**, con límites de gasto y un historial de compras visible para cada usuario.
- **Los objetos cosméticos no dan ventaja en el juego.**
- **El servidor manda**: el estado de cada mesa vive en el servidor y el navegador solo muestra lo que le corresponde a cada jugador.

---

## 1. Lo que hay hoy (inspeccionado el 01/12/2026)

98 pruebas pasan sobre el código actual. Datos del usuario en `data/poker.db`: 1500 manos simuladas, 1 regla,
1 instrucción y 3 evaluaciones. **Hay que conservarlos.**

| Componente | Qué hace | Estado |
|---|---|---|
| `analysis.py` | Evaluador de manos (verificado con las 2.598.960 manos de 5 cartas), equity, outs, EV | Sólido. **Solo Hold'em**: la equity, Chen y las outs suponen 2 cartas propias. |
| `engine.py` | Reglas de No-Limit para 2-9 jugadores: side pots, all-in corto, EV ajustado, callback `on_action` | Sólido, pero **es un bucle que bloquea** hasta terminar la mano y **solo sabe repartir 2 cartas**. |
| `interactive.py` | **Nuevo**: mesa local con 1 persona y bots, con un hilo por mano que espera la acción humana | Funciona para un solo jugador local. **Sin pruebas.** Reparte con `random.Random()`, que no sirve para un producto. |
| `decision.py` | Cerebro: EV por acción y reglas del entrenador. **Cambiado hoy**: EV de subidas preflop con 0, 1 o varios rivales que pagan | La mejora del juego cerrado preflop está **empezada y sin pruebas propias**. |
| `strategy.py` | Reglas escritas en español → reglas estructuradas | Condiciones basadas en Chen: **solo Hold'em**. |
| `agents.py` | EngineAgent (Cerebro + reglas + modelo de rivales), 6 perfiles, agente Q-learning | Reutilizable para los bots. |
| `learning.py`, `simulator.py` | Entrenamiento, comparación duplicate, propuestas, estadísticas | Herramientas internas para ajustar bots. |
| `memory.py` | SQLite (WAL) con migración automática de columnas | Sirve para desarrollo, no para muchos usuarios escribiendo a la vez. |
| `web/` | Panel del entrenador (8 secciones + mesa jugable), HTTP de la stdlib, solo localhost, **sin cuentas** | Pasa a ser el **backoffice interno**, no la web del jugador. |

---

## 2. Arquitectura recomendada

```
Navegador (jugador)  ──HTTPS──▶  API REST  (cuentas, lobby, tienda, historial)
        │                          │
        └──WebSocket──────────▶  Servidor de mesas (estado autoritativo, un actor por mesa)
                                   │
                    ┌──────────────┼──────────────────┐
                    ▼              ▼                  ▼
            Motor por pasos   Bots (pool de       Base de datos
            (Hold'em / PLO)   procesos: Cerebro,  (cuentas, cartera con
                              perfiles, reglas)   libro contable, manos)
                                                  │
Backoffice (panel actual, solo admin) ────────────┘   Pagos: Stripe Checkout + webhooks
```

### Backend: Python con FastAPI + Uvicorn (asyncio) + WebSockets

| Opción | Por qué sí / por qué no |
|---|---|
| **FastAPI + WebSockets (recomendada)** | asyncio maneja miles de conexiones abiertas en un proceso; WebSockets nativos; validación de datos de entrada con Pydantic; es el estándar actual. |
| Servidor HTTP actual (stdlib) | Un hilo por conexión, sin WebSockets, y lo resolvimos a mano para Windows. Vale para el backoffice local, no para tiempo real. |
| Django + Channels | Más pesado; su ORM y su panel de administración no compensan aquí. |

- **Estado autoritativo**: cada mesa es un actor (una tarea asyncio) que recibe acciones, las valida con el motor y envía a cada jugador **solo su vista**: sus cartas, nunca las de otros, salvo en el showdown.
- **Motor por pasos**: `estado = aplicar(estado, acción)` y `siguiente_turno(estado)`. Permite relojes de turno, desconexiones, reconexión, guardar mesas y varias personas por mesa. `Game.play` se mantiene como envoltorio, para que el simulador, el aprendizaje y las pruebas sigan igual.
- **Bots en un pool de procesos**: el Cerebro tarda de 0,2 a 0,5 s con 3000 iteraciones, y el GIL bloquearía las demás mesas. Con 150-300 iteraciones y caché baja a decenas de ms.
- **Base de datos**: PostgreSQL en producción (muchos usuarios escribiendo a la vez) y SQLite en desarrollo, con **SQLAlchemy 2 + Alembic** para las migraciones. La base actual se migra conservando sus datos.
- **Cartera como libro contable**: el saldo es la suma de movimientos inmutables (compra, bono diario, buy-in, cash-out de la mesa a la cartera, premio de Sit & Go, compra cosmética), nunca un número que se edita. Así no se pierden ni se inventan fichas, y todo se puede auditar.
- **Barajado con `secrets.SystemRandom`** en las mesas reales. `random.Random` es predecible a partir de sus salidas. Las semillas fijas quedan solo para simular y probar.
- **Cuentas**: contraseñas con Argon2, sesión en cookie `HttpOnly` + `Secure` + `SameSite`, verificación de email, edad declarada en el registro y aceptación de términos. Se puede añadir login con Google o Apple más adelante.
- **Pagos**: Stripe Checkout en modo de prueba, webhooks firmados e idempotentes que acreditan las fichas en el libro contable. Las claves y la activación de cobros reales las gestiona el dueño del negocio.
- **Frontend del jugador**: Vite + TypeScript, con la mesa en SVG/CSS y animaciones CSS, sin framework pesado al principio. Pendiente de decisión (§6).

---

## Estado (01/12/2026)

| Hecho | Pendiente |
|---|---|
| Lobby y mesa de Iron Crown Poker (prompt 2) | Activar pagos: revisión de mercados/tiendas y prueba con Stripe en modo test |
| Reglas de Hold'em NL, Omaha PLO-4 y Sit & Go (prompt 3) | Cerebro (nivel III) para Omaha: hoy Omaha usa solo bots por perfil |
| Backend online: cuentas, cartera, mesas multijugador por WebSocket, Sit & Go con premio (prompt 4, ver ONLINE.md) | Motor por pasos (fase 1), git (fase 0), PostgreSQL para varios procesos |
| Bots por perfil que entienden Omaha | Recuperación de contraseña (requiere email) |
| Bots integrados con el entrenador (prompt 5) y tienda con cosméticos y pagos desactivados (prompt 6) | Revisión legal y de plataformas: lista en LAUNCH.md §8 |
| Preparación de lanzamiento (prompt 7): chat con bloquear/denunciar, moderación, auditoría, límites anti-abuso, migraciones, copias, /healthz, avisos de bots y fichas (ver LAUNCH.md) | Borrar cuenta y exportar datos (RGPD), copia fuera del servidor programada |
| Auditoría completa y informe de lanzamiento (prompt 8, ver LAUNCH_REPORT.md): bloqueo mutuo del servidor corregido | Git, email/recuperación, RGPD, revisión legal (LAUNCH_REPORT.md §2, §5, §6) |

## 3. Fases

Cada fase termina con pruebas en verde y una demo verificable. Nada se marca como terminado sin probarlo.

| Fase | Contenido | Hecho cuando… |
|---|---|---|
| **0. Base** | Inicializar git. Separar paquetes: `core` (motor, evaluador), `bots` (Cerebro, reglas, agentes, aprendizaje), `backoffice` (panel actual), `app` (servidor nuevo). Pruebas para `interactive.py` y el cambio preflop de `decision.py`. Barajado seguro. | 98+ pruebas en verde y la base actual intacta. |
| **1. Motor por pasos** | Máquina de estados de Hold'em NL con reloj de turno, abandono por desconexión y serialización. `Game.play` como envoltorio. | Mano a mano idéntico al motor actual con las mismas semillas, y todas las pruebas de reglas de la auditoría pasando. |
| **2. Omaha PLO-4** | 4 cartas por jugador, evaluador de **exactamente 2 propias + 3 comunitarias** (las 60 combinaciones), apuestas **pot-limit** (subida máxima = bote tras igualar), equity Monte Carlo para Omaha, bots de Omaha. | Pruebas: manos donde el "mejor Hold'em" no es válido en Omaha (4 cartas de color en el board, color con una sola carta propia), cálculo del límite de bote y legalidad por fuzzing. |
| **3. Cuentas y cartera** | Registro y login, edad, sesiones, libro contable, bono diario de fichas gratis, sin transferencias ni retiros. | Pruebas de seguridad (contraseñas, sesiones, CSRF) y del libro contable (el saldo siempre cuadra). |
| **4. Servidor de mesas + lobby** | FastAPI + WebSockets, actor por mesa, lobby con **Cash**, **Omaha** y **Sit & Go**, entrar y salir con buy-in desde la cartera, bots que rellenan asientos (identificados), reconexión, vistas privadas. | Pruebas de integración con varios clientes WebSocket; ningún cliente recibe cartas ajenas; prueba de carga con N mesas. |
| **5. Web del jugador** | Inicio de sesión, lobby y mesa pulida según las referencias visuales, con marca original. | Revisión en navegador, móvil y escritorio, y accesibilidad básica. |
| **6. Sit & Go** | Inscripción con fichas virtuales, niveles de ciegas, eliminación, posiciones finales, premio en fichas virtuales no canjeables; los bots completan la mesa. | Pruebas de estructura de ciegas, empates en la eliminación y reparto del premio. |
| **7. Tienda** | Catálogo de cosméticos e inventario, paquetes de fichas con Stripe (prueba), límites de gasto, historial de compras, reembolsos. | Pruebas de webhooks: duplicados, firma inválida, reembolso. |
| **8. Endurecimiento** | Revisión de seguridad, pruebas de carga, monitorización, copias de seguridad, **revisión legal**, despliegue. | Informe de auditoría como el de la fase 7 anterior. |

El backoffice (el panel actual: entrenador, Cerebro, simulador, propuestas) se mantiene durante todas las fases y pasa a exigir login de administrador en la fase 3.

---

## 4. Qué se reutiliza y qué cambia

### Se reutiliza tal cual
- **Evaluador de manos** de 5-7 cartas: es la base del de Omaha (que prueba las 60 combinaciones 2+3).
- **Reglas de apuestas, side pots, all-in corto y fichas impares**: pasan al motor por pasos.
- **Cerebro, reglas del entrenador, perfiles y modelo de rivales**: son el comportamiento de los bots.
- **Aprendizaje, simulador y propuestas**: herramientas internas para ajustar y validar bots antes de publicarlos.
- **Pruebas de auditoría** (legalidad, conservación de fichas, reproducibilidad): sirven para validar el motor nuevo.

### Cambia

| Componente | Cambio | Por qué |
|---|---|---|
| `engine.py` | De bucle bloqueante a máquina de estados; número de cartas, evaluador y límite de apuesta según la variante | Necesario para tiempo real, varias personas y Omaha. |
| `analysis.py` | Equity de Omaha y fuerza preflop de Omaha | Chen y la equity actual solo sirven para Hold'em. |
| `decision.py`, `strategy.py` | Las reglas con condiciones Hold'em no se aplican en Omaha; heurísticas de Omaha | Evitar aplicar a Omaha decisiones calculadas para Hold'em. |
| `interactive.py` | Lo sustituye el actor de mesa; se conserva su validación de acciones | Hilo y estado en memoria para una sola persona. |
| `memory.py` | Pasa a SQLAlchemy + Alembic, PostgreSQL en producción | Concurrencia, cuentas y libro contable. |
| `web/` | Pasa a ser el backoffice con login de administrador | No es la web del jugador. |

---

## 5. Riesgos

| Riesgo | Gravedad | Mitigación |
|---|---|---|
| **Legal**: en algunos lugares, fichas compradas usadas en juegos de casino se han considerado "cosa de valor" (por ejemplo, el caso Kater contra Churchill Downs en Washington, EE. UU.) | **Alta** | Revisión de un abogado por país antes de abrir; sin canje ni transferencias; restricción geográfica si hace falta; seguir las normas de App Store y Google Play para casinos sociales. |
| **Ética de los bots**: el usuario compra fichas y las pierde contra bots de la casa | **Alta** | Bots identificados; niveles de dificultad publicados; **sin bots que exploten a un jugador concreto** (desactivar el modelo de rivales individual en mesas con personas, decisión §6); fichas gratis diarias; límites de gasto. |
| **Bots que filtren información**: si un bot viera cartas ocultas, la mesa estaría amañada | **Alta** | El Cerebro solo recibe la observación de su asiento (ya es así); prueba automática que lo verifica. |
| **Barajado predecible** (`random.Random`) | **Alta** | `secrets.SystemRandom` en las mesas reales (fase 0). |
| **Integridad de la cartera**: fichas duplicadas o perdidas por condiciones de carrera | **Alta** | Libro contable inmutable, transacciones de base de datos y operaciones idempotentes. |
| **Rendimiento de los bots**: el Cerebro consume CPU y el GIL de Python | Media | Pool de procesos, menos iteraciones con caché y prueba de carga en la fase 4. |
| **Omaha mal evaluado**: el error clásico es usar el mejor Hold'em | Media | Evaluador separado y pruebas dedicadas (fase 2). |
| **El refactor del motor rompe el simulador o el aprendizaje** | Media | Envoltorio `Game.play` y pruebas de equivalencia con semillas. |
| **Cambios recientes sin pruebas** (`interactive.py`, preflop de `decision.py`) | Media | Pruebas en la fase 0, antes de construir encima. |
| **Colusión entre personas** cuando haya varias por mesa | Baja al inicio | Detección en la fase 8; sin transferencias no hay pase directo de fichas. |

---

## 6. Decisiones

### Tomadas (01/12/2026)
- **Sit & Go: solo Texas Hold'em.**
- **Bots con dificultad fija y publicada por mesa**: no se adaptan a cada jugador humano. El modelo de rivales
  adaptativo (`OpponentModel`) queda **desactivado en mesas con personas** y solo se usa en simulaciones internas.
  Cada mesa del lobby muestra su nivel (por ejemplo Principiante / Intermedio / Experto).
- **Referencias visuales recibidas**: ver §8.

- **Marca: Iron Crown Poker.** Logo del usuario: corona dorada sobre un emblema azul marino con borde dorado y las letras IRON CROWN POKER
  en oro. Pendiente: verificar que la marca está libre en los países de lanzamiento.
- **Sit & Go**: Hold'em, **las ciegas se duplican cada 2 manos**, **el ganador se lleva todo el premio**.
  **3 jugadores** (confirmado por el usuario); los bots completan los asientos libres.
- **Edad: 18 años o más** (confirmado por el usuario), con confirmación en el registro. Es lo que exigen
  App Store y Google Play para apuestas simuladas y lo que pide la protección de menores en las compras.
- **Economía de fichas: moderada** (§9), propuesta por el equipo técnico a petición del usuario.

- **Omaha**: sección propia en el lobby, con mesas cash PLO-4 (confirmado).
- **Lanzamiento: primero Europa**, solo en los países que permitan los casinos sociales con compras. La lista
  concreta sale de la revisión legal de la fase 8: las normas cambian por país (por ejemplo, Bélgica y Países
  Bajos son estrictos con las mecánicas de azar de pago). Hasta entonces se prepara el bloqueo por país, desactivado.
- **Conceptos de marca**: 16 conceptos en 4 grupos, cada grupo con un papel (§8).

### Abiertas
Ninguna bloquea el desarrollo. Pendiente para la fase 8: lista final de países tras la revisión legal y
comprobación de que "Iron Crown Poker" y los nombres de las colecciones están libres como marca.
7. **Frontend**: TypeScript sin framework (recomendado) o React.
8. **Hosting**: dónde se despliega (VPS, Fly.io, Render, AWS…) y el dominio.
9. **Login social** (Google o Apple) desde el principio o más adelante.
10. **Móvil**: solo web responsive o apps nativas más adelante (con las normas de las tiendas).

---

## 8. Dirección visual: Iron Crown Poker

### Identidad
- **Paleta tomada del logo**: azul marino profundo (fondos y emblemas), oro viejo y latón (acentos,
  bordes, botones principales), marfil (cartas y texto sobre oscuro) y madera oscura (texturas de fondo).
  El rojo queda solo para los palos de corazones y diamantes y para los estados de error.
- **Estilo**: artesanal, preciso y elegante, con un aire de **relojería y alquimia retro-futurista**:
  engranajes finos, latón grabado, péndulos, balanzas y frascos. Debe ser sobrio, sin recargar la mesa:
  la ornamentación va en el lobby, los marcos y los cosméticos.
- **Tipografía**: una serif de alto contraste o de inscripción para los títulos (como en "REYES") y una sans
  legible para los números de fichas y los botones.

### Los cuatro conceptos: propuesta de uso
| Concepto | Uso propuesto | Por qué |
|---|---|---|
| **Péndulo** | Modalidad **Cash** ("Mesas Péndulo") | El ritmo constante de entrar y salir de la mesa. |
| **Cuerda Floja** | Modalidad **Sit & Go** ("Cuerda Floja") | Ciegas que se duplican cada 2 manos y un solo ganador: puro equilibrio y riesgo. |
| **Alquimia del Farol** | Modalidad **Omaha** ("Alquimia") | Cuatro cartas que se combinan y se transforman en la mejor mano. |
| **Contrapeso** | **Niveles de dificultad de los bots** (Contrapeso I, II y III) y monograma de la insignia "BOT" | Habla de equilibrio entre rivales; la dificultad publicada es literalmente el contrapeso de la mesa. |

Los nombres técnicos (Cash, Omaha, Sit & Go) siguen visibles bajo cada nombre temático, para que nadie se pierda.

### Los 16 conceptos: un papel para cada grupo
| Grupo | Papel | Contenido |
|---|---|---|
| **2. Relojería y alquimia** | **Identidad base** de Iron Crown Poker (encaja con el logo oro y azul marino) | Péndulo = Cash · Cuerda Floja = Sit & Go · Alquimia del Farol = Omaha · Contrapeso = niveles de los bots |
| **1. Sueños y mente** | **Colección cosmética** de la tienda ("Colección Nocturna") | Noche de Tinta, Espejo Ciego, Insomnio & Cartas, Subconsciente: cada uno es un set de fieltro, baraja, avatar y animación de victoria |
| **3. Naturaleza y expedición** | **Colección cosmética** de la tienda ("Colección Expedición") | Marea Baja, Viento en Contra, Cosecha de Fichas, Brújula Rota: mismos tipos de set |
| **4. Nombres cortos** | **Dorsos y sellos premium** de cartas | Kuro, Faro Negro, Tregua, Vértice |

- Las colecciones se lanzan **por temporadas**: novedades sin cambiar la identidad base.
- Dentro de la mesa, los sets cambian el fieltro, la baraja, el avatar y la animación, pero **nunca** la
  legibilidad de las cartas, las fichas o la insignia "BOT".
- Primera versión: la identidad base y **una** colección (la Nocturna). El resto se añade por temporadas.

### Referencias de diseño
Referencias: el lobby de una sala grande (tarjetas de modos de juego, banner destacado, fila de torneos) y mesas
de varias salas online (verde, azul y roja). **Se toman los patrones, no la identidad**: ningún nombre, logo,
ilustración ni marca de terceros. Spin & Go, Sunday Million, Zoom, MicroMillions, PokerStars, GGPoker, 888,
Winamax y WPT son marcas registradas.

Referencias: el lobby de una sala grande (tarjetas de modos de juego, banner destacado, fila de torneos) y mesas
de varias salas online (verde, azul y roja). **Se toman los patrones, no la identidad**: ningún nombre, logo,
ilustración ni marca de terceros. Spin & Go, Sunday Million, Zoom, MicroMillions, PokerStars, GGPoker, 888,
Winamax y WPT son marcas registradas.

**Lobby**
- Fondo azul marino casi negro con textura sutil de madera oscura y acentos dorados para los elementos activos.
- Arriba, una **fila de tarjetas grandes por modalidad**: Cash, Omaha y Sit & Go (solo las tres pedidas), cada una con ilustración original, título y una línea de descripción.
- Un **banner destacado** con una mesa en perspectiva, ilustración propia y dos botones ("Más información" y "Jugar ahora").
- Debajo, la **lista de mesas** de la modalidad elegida: ciegas, jugadores, nivel de los bots y buy-in en fichas virtuales.
- La cabecera muestra siempre el saldo de fichas, el acceso a la tienda y el perfil.

**Mesa**
- Fieltro ovalado con un borde grueso (verde por defecto; el color de fieltro puede ser un cosmético de la tienda) sobre un fondo oscuro.
- Asientos alrededor: avatar circular, nombre y stack debajo; el jugador propio siempre abajo en el centro.
- **Los bots llevan siempre una insignia "BOT" visible** junto al nombre y un avatar claramente de IA, además del nivel de la mesa.
- Bote y cartas comunitarias grandes en el centro; fichas apostadas delante de cada asiento; botón de dealer.
- Botones de acción abajo a la derecha (Retirarse / Pasar o Igualar / Subir con deslizador y atajos de ½ bote, ¾ y bote), con un reloj de turno visible.
- Cartas grandes y legibles con los palos en 4 colores opcionales; animaciones breves de reparto, de fichas al bote y de "ganador".
- Diseño adaptable: escritorio primero, pero jugable en móvil.

## 9. Economía de fichas (moderada)

Las fichas no tienen valor fuera de la plataforma, no se retiran y no se transfieren. Sin rake al inicio: la
pérdida de fichas en la mesa y los cosméticos ya actúan como sumidero.

| Concepto | Cantidad |
|---|---|
| Fichas de bienvenida | 10.000 |
| Bono diario (al entrar una vez al día) | 1.000 |
| Rescate (si el saldo baja de 200, una vez al día) | 2.000 |

**Mesas Cash** (Texas Hold'em No-Limit; el servidor exige el nivel del perfil al sentarse)

| Mesa | Ciegas | Buy-in | Nivel mínimo |
|---|---|---|---|
| Mesa del León Valiente | 100 / 200 | 1.000 – 10.000 | 1 |
| La Torre Real | 500 / 1.000 | 10.000 – 100.000 | 3 |
| El Dragón Esmeralda | 2.500 / 5.000 | 40.000 – 300.000 | 8 |
| Torre del Mago | 5.000 / 10.000 | 100.000 – 1.000.000 | 15 |
| El Salón del Rey | 25.000 / 50.000 | 500.000 – 5.000.000 | 25 |
| El Castillo Fantasma | 125.000 / 250.000 | 1.000.000 – 20.000.000 | 40 |

**Mesas Omaha** (apuestas pot-limit)

| Nivel | Ciegas | Buy-in |
|---|---|---|
| Iniciación | 5 / 10 | 200 – 1.000 |
| Medio | 25 / 50 | 1.000 – 5.000 |
| Alto | 100 / 200 | 4.000 – 20.000 |

**Sit & Go "Cuerda Floja"** (3 jugadores, ciegas que se duplican cada 2 manos, el ganador se lo lleva todo)

| Inscripción | Stack inicial | Ciegas iniciales | Premio |
|---|---|---|---|
| 500 | 500 | 10 / 20 | 1.500 |
| 2.000 | 500 | 10 / 20 | 6.000 |
| 10.000 | 500 | 10 / 20 | 30.000 |

Con 25 ciegas grandes iniciales y ciegas dobles cada 2 manos, una partida dura unas 10-15 manos.

**Paquetes de fichas** (precios orientativos en euros)

| Paquete | Precio | Fichas |
|---|---|---|
| Bolsa | 0,99 € | 10.000 |
| Cofre | 4,99 € | 55.000 |
| Arca | 9,99 € | 120.000 |
| Tesoro real | 19,99 € | 260.000 |

- **Cosméticos**: se compran con fichas (5.000 – 50.000): avatares, marcos, fieltros, barajas y animaciones de victoria.
- **Límite de gasto**: 100 € al mes por defecto; el usuario puede bajarlo, y subirlo solo con espera de 72 h.

## 7. Lo que no se hará

- Dinero real en juego, retiros, canje o premios con valor (la opción 2 queda para cuando haya licencia y sin bots).
- Bots que se hagan pasar por personas o que vean cartas ocultas.
- Transferencias de fichas entre usuarios.
- Activar cobros reales sin que el dueño configure su propia cuenta de pagos.
