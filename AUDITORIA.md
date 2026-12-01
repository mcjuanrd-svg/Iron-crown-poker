# Auditoría de POKER AI TRAINER

Fecha: 30/11/2026 · Python 3.14 · Windows 11 · Sin dependencias externas

**Resumen.** Las 10 comprobaciones pedidas están verificadas con pruebas automáticas. La auditoría encontró
**12 errores nuevos**: 2 de seguridad graves, 1 de pérdida de datos en las respuestas y 1 de lógica que invertía
el sentido de una instrucción. Los 12 están corregidos y cubiertos por pruebas. Quedan **funciones incompletas
y limitaciones de diseño**, listadas abajo sin maquillar: la más importante es que el aprendizaje autónomo solo
compara estrategias en heads-up.

Resultado final: **87 pruebas OK** y 1 prueba exhaustiva opcional también OK.

---

## 1. Comprobaciones pedidas

| # | Comprobación | Resultado | Cómo se verificó |
|---|---|---|---|
| 1 | Reglas de Texas Hold'em | ✅ Correctas | El evaluador clasifica las **2.598.960 manos de 5 cartas** con las cifras combinatorias exactas y produce las **7.462 clases** de equivalencia. 0 discrepancias en 20.000 manos de 7 cartas frente a fuerza bruta. 300 manos caóticas de 2-9 jugadores sin ninguna acción ilegal: nadie actúa tras retirarse ni sin fichas, las subidas respetan el mínimo salvo all-in y las calles van en orden. Side pots, all-in corto, devolución de apuestas no igualadas y fichas impares tienen pruebas propias. |
| 2 | Cálculos matemáticos | ✅ Correctos | Equity exacta por enumeración: AA vs KK da 82,64% con palos compartidos y 81,26% sin ellos, sobre 1.712.304 boards cada una, igual que las tablas publicadas. Probabilidad de proyectos con fórmula combinatoria exacta. Identidad EV(call) > 0 ⇔ equity > pot odds. Outs: 9 a color, 8 a escalera abierta, 4 a escalera interna. |
| 3 | Instrucciones guardadas y aplicadas | ✅ Con limitaciones | Se guardan siempre, también las ambiguas y las que entran en conflicto. Se aplican y se pueden comprobar en el Cerebro. **Se corrigió** un caso en que el intérprete invertía la orden (ver error N5). Limitaciones en §3. |
| 4 | Memoria tras reiniciar | ✅ Correcta | Prueba de reinicio: una segunda instancia del programa sobre el mismo archivo ve las mismas reglas, instrucciones, manos, decisiones, horas de entrenamiento y tabla Q, y la regla enseñada sigue aplicándose. Una base de una versión anterior se actualiza sola sin perder datos. |
| 5 | Aprendizaje autónomo | ✅ Funciona, ⚠️ solo heads-up | Q-learning aprende a no retirarse nunca contra un rival que siempre se retira. Detecta una regla perjudicial ("retirarse siempre en el botón") con IC 95% por encima de cero. Las propuestas no cambian nada hasta que el entrenador las acepta. |
| 6 | Reproducibilidad con semilla | ✅ Correcta | La misma semilla da sesiones idénticas mano a mano (resultados y cada acción), incluso con la IA adaptativa y los perfiles impredecible y farolero. La misma semilla da la misma tabla Q y la misma comparación de estrategias. Una semilla distinta da otra sesión. |
| 7 | Estadísticas | ✅ Correctas | Los desgloses por posición y por tipo de mano suman exactamente las fichas totales. BB/100 se comprueba con la fórmula. PFR ≤ VPIP y 3-bet ≤ oportunidades en todas las sesiones. VPIP, PFR, 3-bet y faroles se comprueban en una mano guionizada. |
| 8 | El panel muestra datos reales | ✅ Correcto | Las 6 pruebas de integración usan un servidor HTTP real. Revisado en el navegador: enseñar, cambiar política, desactivar y borrar reglas, simular, entrenar, aceptar y rechazar propuestas, sin errores en la consola. No hay datos de demostración en el código. |
| 9 | Errores críticos | ✅ Ninguno abierto | 12 encontrados y corregidos (§2). Prueba de estrés: la IA en mesas de 6 a 9 jugadores con stacks aleatorios de 30 a 3000 fichas, sin excepciones y conservando las fichas. |
| 10 | Módulos conectados | ✅ Correcto | Cada sección del panel llama a su módulo real. `modes.py`, que estaba vacío, se eliminó, y ARCHITECTURE.md se actualizó con el mapa real de módulos y modos. |

---

## 2. Errores

### Encontrados y corregidos en esta auditoría

| # | Gravedad | Error | Corrección |
|---|---|---|---|
| N1 | **Alta (seguridad)** | **CSRF**: cualquier web abierta en el navegador podía enviar órdenes al panel (`POST` text/plain aceptado): enseñar reglas, desactivarlas o aceptar propuestas. | Los cambios exigen `Content-Type: application/json`, que obliga al navegador a hacer una comprobación CORS previa, y se rechaza un `Origin` ajeno (403). |
| N2 | **Alta (seguridad)** | **DNS rebinding**: una web podía leer los datos del panel apuntando su dominio a 127.0.0.1. | Solo se aceptan peticiones con `Host` localhost, 127.0.0.1 o ::1 (403 en otro caso). |
| N3 | **Alta (datos)** | En Windows, **~45% de las respuestas de más de 64 KB llegaban cortadas** (medido: 13 de 30; el `http.server` de Python sin modificar también falla 14 de 30). Las Estadísticas y la Memoria fallarían en cuanto crecieran. | El servidor usa HTTP/1.1 (cierra el cliente): 0 de 60 cortadas. Las peticiones rechazadas se leen antes de responder para no provocar resets. |
| N4 | Media | Enseñar o analizar durante una simulación quedaba **bloqueado hasta 3-4 s**, con riesgo de "database is locked" en simulaciones largas. | SQLite en modo WAL, una transacción por mano y espera de 30 s. Latencia medida: **0,09 s**. |
| N5 | Media (lógica) | "Si el rival pasa en el river, apuesta" se interpretaba como **CHECK**, justo lo contrario: tomaba el "pasa" del rival como orden, y además faltaba la acción apostar. | Solo se lee la parte de acción, y se añadió BET ("apuesta", "apostar"). "Siempre sube, cuando estés en el botón" (acción antes de la coma) también funciona. |
| N6 | Media (estadística) | Propuestas con un IC 95% que incluía el cero se recomendaban como **"Aceptar: alta confianza"**. | "Aceptar" exige el IC completo por encima de 0; si no, la propuesta sale como "Prometedora: simular más". |
| N7 | Media | Una base de datos de una versión anterior rompía el panel ("no such column"). | Migración automática de columnas al abrir la base. |
| N8 | Baja | `?limit=-1` se saltaba el tope de 500 filas. | Validación de 1 a 500 (400 en otro caso). |
| N9 | Baja | `App(":memory:")` aceptaba la ruta y perdía todo en silencio (cada petición veía una base vacía). | Ahora da un error explícito. |
| N10 | Baja | Sin límite de tamaño del cuerpo de las peticiones. | Máximo 1 MB (413). |
| N11 | Baja (coherencia) | `modes.py` era un archivo vacío que aparentaba un módulo inexistente, y ARCHITECTURE.md estaba desactualizado. | Eliminado y documentado dónde vive cada modo. |
| N12 | Baja (documentación) | El EV de apostar supone un solo rival que paga y no lo decía. | Documentado como atajo en el código. |

### Encontrados y corregidos en fases anteriores

| Fase | Error |
|---|---|
| 2 | El evaluador fallaba con manos de 4 cartas sin kicker. |
| 2 | La IA iba all-in con AK por 1000 fichas a un bote de 150: calculaba la equity contra manos aleatorias en vez de contra el rango que paga. |
| 3 | "En posición de ciega pequeña" activaba también "en posición" (posición tardía). |
| 4 | Una condición escrita después de la coma se perdía ("…, retírate con cartas débiles"). |
| 5 | El perfil "muy agresivo" jugaba como pasivo (umbral de subida mal calibrado). |
| 5 | Una subida de la BB preflop se registraba como BET. |
| 6 | Todas las secciones del panel se mostraban a la vez (CSS), y las etiquetas de los gráficos chocaban. |

### Errores conocidos sin corregir

Ninguno que rompa el funcionamiento. Lo que sigue son **limitaciones**, no fallos ocultos.

---

## 3. Funciones pendientes y limitaciones

| Prioridad | Pendiente | Impacto |
|---|---|---|
| ~~Alta~~ | ~~El aprendizaje autónomo solo funcionaba en heads-up.~~ **Resuelto** (ver la actualización al final). | — |
| **Alta** | **El Cerebro es demasiado conservador antes del flop en mesas grandes**: calcula la equity como si todos los rivales fueran a ver el showdown. En una mesa de 6 juega el 16% de las manos (VPIP) y sube el 3% (PFR); se retiró con KQ desde UTG. | Juego demasiado cerrado. El EV de apostar en botes multijugador también está simplificado (N12). |
| Media | El intérprete funciona por palabras clave e **ignora sin avisar los fragmentos que no entiende** ("si el rival pasa" no se guarda como condición). No hay condiciones sobre el board, el tamaño del stack ni el tamaño de la apuesta. | Una regla puede aplicarse en más situaciones de las que el entrenador quería. Mitigación actual: el nombre de la regla muestra lo que se entendió. |
| Media | **DQN no está implementado**: solo existe la interfaz (`encode()` y `TabularQ`, sustituibles). Requiere PyTorch. | El Q-learning es tabular, con 5 niveles de fuerza; aprende patrones gruesos. |
| Media | No se corrige por comparaciones múltiples al probar varias alternativas en una tanda. | Más falsos positivos en las propuestas "Prometedoras" (las "Aceptar" ya exigen IC > 0). |
| Baja | Los rivales simulados son heurísticos sencillos. | Ganarles no equivale a ganar a personas. |
| Baja | La estadística de faroles es una heurística: apostar con carta alta postflop o con Chen ≤ 4 preflop, incluidos los semifaroles. | Es orientativa. |
| Baja | No hay CLI para enseñar reglas ni analizar manos (solo el panel o Python). Sí la hay para simular y entrenar. | Ninguno si se usa el panel. |
| Baja | El panel no tiene autenticación: está pensado para uso local (127.0.0.1). | No debe exponerse en red. |
| Baja | El reparto toma las cartas de la baraja barajada por bloques, no carta a carta a la izquierda del botón, y no hay cartas quemadas. | Estadísticamente equivalente con una baraja uniforme (verificado). |

---

## 4. Resultados de las pruebas

| Archivo | Pruebas | Tipo | Resultado |
|---|---|---|---|
| test_analysis | 12 | Unitarias: evaluador, Chen, odds, outs, EV, equity | OK |
| test_decision | 7 | Unitarias: Cerebro | OK |
| test_strategy | 12 | Unitarias: intérprete, reglas, conflictos | OK |
| test_learning | 15 | Unitarias e integración: simulador heads-up, Q-learning, propuestas | OK |
| test_simulator | 16 | Reglas del juego, side pots, estadísticas, perfiles | OK |
| test_memory | 1 | Esquema | OK |
| test_web | 6 | Integración: servidor HTTP real | OK |
| test_audit | 18 | Auditoría: legalidad, persistencia, reproducibilidad, seguridad, estrés | OK (1 omitida por defecto) |
| test_audit (exhaustiva) | 2.598.960 manos | `POKER_FULL_AUDIT=1` | OK en 21 s |
| **Total** | **87 + exhaustiva** | | **OK**; la suite completa pasó dos veces seguidas |

Ejecutar: `python -m unittest discover -s tests -t .` (~40 s)

### Rendimiento (`python -m tests.perf`)

| Operación | Tiempo |
|---|---|
| Evaluar manos de 7 cartas | 111.000 manos/s |
| Equity Monte Carlo, 1 rival / 8 rivales | 42.700 / 10.700 iteraciones/s |
| Decisión del Cerebro (3000 iteraciones), 3 / 9 jugadores | 0,20 s / 0,55 s |
| Simulación heads-up con la IA | 98 manos/s |
| Mesa de 6 con la IA | 59 manos/s |
| Mesa de 6 solo bots | 153 manos/s (cuello de botella: el cálculo de outs de los bots) |
| Entrenamiento Q-learning con self-play | 1.700 manos/s |
| Simular y guardar desde el panel | 63 manos/s (2000 manos en 32 s) |
| API con 2000 manos guardadas: overview / stats / memory / analyze | 8 / 12 / 4 / 205 ms |

---

## 5. Próximos pasos recomendados

1. ~~Aprendizaje en mesas de 6 y 9 jugadores~~: hecho (ver la actualización).
2. **Corregir el juego cerrado antes del flop en mesas grandes**: estimar cuántos rivales llegan al flop (según su perfil y la acción previa) en vez de suponer que todos llegan, y modelar varios rivales que pagan en el EV de las apuestas.
3. **Intérprete más honesto**: avisar de las palabras que no entendió y preguntar antes de guardar; añadir condiciones sobre el board (color o escalera posible), el stack en ciegas grandes y el tamaño de la apuesta del rival.
4. **Corregir por comparaciones múltiples** (Holm o Bonferroni) en las tandas de propuestas.
5. **Velocidad**: cachear `outs()` en los bots o usar un evaluador por tablas para multiplicar las manos por segundo antes de entrenar a gran escala.
6. **DQN** sobre `encode()` cuando haya historial suficiente (requiere PyTorch).

---

## Actualización: aprendizaje en mesas grandes (01/12/2026)

**Hecho**
- **Entrenamiento, evaluación, comparación y propuestas en mesas de 3 a 9 jugadores**: `train`, `evaluate`, `compare`
  y `propose_improvements` aceptan `players`. En el panel: Simulador → Entrenamiento autónomo → "Jugadores por mesa".
  En la línea de comandos: `python -m poker_ai.learning --players 6`.
- **Mesa duplicada**: las estrategias A y B juegan exactamente las mismas manos (cartas, botón y decisiones de los
  rivales sincronizadas), así que la diferencia medida no es suerte.
- **El estado del Q-learning** distingue cuatro zonas (inicial, media, tardía y ciegas) y el tamaño de la mesa
  (heads-up, 3-4, 5+). Las reglas descubiertas usan todas las posiciones, no solo BTN y BB. Una tabla Q guardada
  con la versión anterior del estado se descarta en lugar de mezclarse.
- **Cada propuesta indica dónde se validó** ("validado en mesa de 6").

**Errores encontrados al hacerlo, corregidos**

| # | Error | Corrección |
|---|---|---|
| N13 | "Si estoy **en posición** inicial" activaba también "en posición" (tardía): la regla se aplicaba en UTG, UTG+1, MP **y CO, BTN**. Venía de la fase 3. | El patrón de posición tardía ya no captura "en posición inicial/temprana/media/de …". Con prueba. |
| N14 | El 91% del tiempo de entrenamiento en mesas grandes se iba en el EV ajustado de los all-in multijugador, que enumeraba todos los runouts para cada jugador. | Presupuesto de 2500 evaluaciones por all-in: exacto si cabe, Monte Carlo insesgado si no. |
| N15 | La detección de escaleras era el punto caliente del evaluador. | Máscara de bits: **5 veces más rápida** (medido en el mismo proceso, una versión tras otra). Verificado de nuevo con las 2.598.960 manos. |

**Lo que hay que saber**
- **En mesas grandes la varianza es enorme**: con 150 manos, el EV de la IA tiene un IC de ±350 BB/100, y la misma
  comparación dio −224 con una semilla y +186 con otra. Para conclusiones fiables hacen falta miles de manos por
  comparación. Con la IA a ~60-100 manos/s en mesa de 6, eso son varios minutos por propuesta.
- **Velocidad de entrenamiento** (con la máquina cargada, las cifras varían ±40% entre ejecuciones): heads-up
  ~900-1000 manos/s, mesa de 6 ~75-117, mesa de 9 ~46-72.
- **Sigue pendiente el punto 2**: el Cerebro se retira antes del flop en ~87% de las manos en mesas grandes
  (130 de 150 en mesa de 9).

**Pruebas**: 98 OK, más la exhaustiva (OK). Nuevas: `tests/test_multiway_learning.py` (9), 1 de integración en
`test_web` y 1 de auditoría del intérprete.
