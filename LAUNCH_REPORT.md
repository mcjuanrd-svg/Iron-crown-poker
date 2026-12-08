# Iron Crown Poker: informe de verificación y de lanzamiento

Fecha: 01/12/2026 · Alcance: todo el proyecto (entrenador, motor, sala online, tienda, moderación y operación).

> Este informe describe el estado técnico. **No afirma que el producto esté aprobado por ningún regulador ni que
> cumpla la ley de ningún mercado**: esa revisión no está hecha (ver §5). No hay apuestas con dinero real ni
> retiradas de fichas; las fichas son virtuales y no se transfieren.

**Veredicto**: técnicamente listo para una **beta cerrada pequeña con pagos apagados**, después de inicializar git
(§5.1). **No está listo para un lanzamiento público** hasta revisar las decisiones legales y de plataforma (§5.2) y
completar lo que exige el RGPD (borrado y exportación de datos, términos, privacidad).

---

## 1. Funciones terminadas (verificadas)

| Área | Qué se verificó y cómo |
|---|---|
| Evaluador de Hold'em | Las 2.598.960 manos de 5 cartas (prueba exhaustiva) y 20.000 pares de manos de 7 cartas contra un evaluador ingenuo escrito aparte: 0 discrepancias |
| Evaluador de Omaha PLO-4 | Regla de **exactamente 2 propias + 3 del board**: 4.000 pares (flop, turn y river) contra el evaluador ingenuo con 0 discrepancias, más casos trampa (color o escalera en el board, póker en el board, trío propio) |
| Apuestas y fichas en el motor | 6.000 manos con jugadores aleatorios (Hold'em y Omaha, 2 a 6 jugadores, stacks extremos, importes absurdos): nunca se pasa del límite de bote, nunca hay subida menor que la mínima ni check con apuesta pendiente, las fichas se conservan y los eliminados no reciben cartas |
| Mesas Cash | Entrar, jugar, levantarse a mitad de mano, cola de entrada, recompra de bots, cierre de mesa |
| Sit & Go | Inscripción, retirada con reembolso, relleno con bots, ciegas dobles cada 2 manos, eliminaciones, puestos y premio solo al ganador (y nada si gana un bot) |
| Tiempo real y reconexión | Varios clientes WebSocket en la misma mesa; cortes de red con el asiento conservado; tiempo de turno con acción automática; reinicio del servidor con devolución de fichas |
| Servidor autoritativo | Cada acción se valida en el servidor con `action_id`; 0 acciones legales rechazadas y 0 ilegales aceptadas en la prueba de carga (§3) |
| Contabilidad de fichas | Libro inmutable e idempotente; en la carga, para cada persona, entradas y salidas de Cash == suma de sus resultados por mano (0 descuadres) |
| Bots | Siempre "Bot N" con insignia BOT, avatar propio, estilo y nivel publicados; los nombres que empiezan por "bot", "ia_" o "ai_" están reservados; ninguna API expone el razonamiento de los bots; estrategias aprobadas como copias congeladas |
| Aislamiento de datos | Cada persona solo ve su cartera, sus manos, su inventario y sus propias cartas (0 cartas ajenas en 14.907 estados enviados); el entrenador y sus reglas viven en otra base y no tienen ruta en la sala |
| Tienda | Cosméticos sin ventaja, compras idempotentes, sin descubierto con compras simultáneas; paquetes de fichas con webhooks firmados, duplicados, reembolsos y límite mensual, **desactivados** |
| Lobby y panel | Ocupación real tomada de las mesas abiertas; el panel del entrenador lee su base real; sin cifras inventadas |
| Moderación | Chat filtrado (enlaces rechazados, insultos tapados), bloquear, denunciar, silenciar, suspender (ahora también levanta de la mesa), ocultar mensajes, detección de traspasos |
| Seguridad | scrypt, cookie `HttpOnly`/`SameSite`, CSRF, hosts permitidos, límites de ritmo, IP nunca en claro, SQL siempre parametrizado, cabeceras CSP / anti-iframe / `nosniff` (nuevas) |
| Migraciones y copias | Migración v0→v2 probada sobre copia de la base real; copia, verificación y restauración completa ensayadas sobre la base real |

## 2. Funciones incompletas (no se marcan como terminadas)

| Falta | Impacto |
|---|---|
| **Git y control de versiones** | El proyecto no está bajo git. No hay historial ni forma de volver atrás un despliegue |
| Pagos reales de paquetes de fichas | Implementados pero apagados; nunca probados contra Stripe en modo test |
| Recuperación de contraseña y email | No hay email; quien olvide la contraseña pierde la cuenta |
| Borrar la cuenta y exportar datos (RGPD) | No implementado |
| Términos y condiciones, política de privacidad | No existen |
| Verificación de edad | Solo declaración de 18+ |
| Recurso de sanciones desde el producto | Solo por soporte |
| Mano en curso tras un reinicio | Se pierde; se devuelve el stack del final de la mano anterior |
| Varios procesos de servidor | Las mesas viven en la memoria de un único proceso |
| Nivel III (Cerebro) en Omaha | Omaha usa solo bots por perfil (niveles I y II) |
| Copia fuera del servidor programada | El comando existe; falta programarlo y sacarlo de la máquina |
| Panel del entrenador | Herramienta de un solo operador, sin cuentas; solo debe escuchar en 127.0.0.1 |
| Prueba en producción real | No probado detrás de HTTPS, proxy inverso ni red real; carga probada en una sola máquina |
| Bloquear/denunciar en el navegador | Probados por API; en el navegador se probó el chat con una sola persona |

## 3. Pruebas y rendimiento

**Pruebas automáticas** (`python -m unittest discover -s tests`)

| Entorno | Resultado |
|---|---|
| venv con dependencias de la sala | **184 pruebas, OK** (1 omitida por defecto: la exhaustiva de 2,6 M manos, ejecutada aparte: OK en 17 s) |
| Python global sin FastAPI | 184 pruebas, OK (29 de la sala omitidas por falta de dependencias, como está previsto) |

**Comprobaciones nuevas guardadas en el proyecto** (no las ejecuta unittest):
- `python -m tests.crosscheck_engine`: evaluadores contra uno ingenuo y fuzzing de apuestas (§1).
- `.venv\Scripts\python -m tests.load_online 40 90`: carga en vivo con contabilidad.

**Carga en vivo** (servidor real, una máquina Windows, clientes que juegan al azar, se desconectan y se levantan):

| | 24 clientes, 60 s | 40 clientes, 90 s |
|---|---|---|
| Manos jugadas | 421 (Hold'em 359, Omaha 62; Sit & Go 116) | 624 (Hold'em 491, Omaha 133; Sit & Go 187) |
| Acciones legales aceptadas / enviadas | 812 / 812 | 1.266 / 1.266 |
| Acciones ilegales aceptadas | 0 de 42 | 0 de 67 |
| Reconexiones · salidas de mesa | 84 · 114 | 148 · 235 |
| Cartas ajenas vistas | 0 | 0 |
| Latencia acción → siguiente estado | p50 68 ms · p95 245 ms · máx 585 ms | p50 118 ms · p95 339 ms · máx 879 ms |
| Libro · descuadres Cash · Sit & Go incorrectos | OK · 0 · 0 | OK · 0 · 0 |

**Tiempo de decisión de los bots en sus mesas reales**: niveles I y II < 1 ms; nivel III (Cerebro) en Cash de 6
asientos p50 19 ms, p95 101 ms; en Sit & Go de 3, p95 22 ms. Muy por debajo del tiempo de turno.

**Motor y entrenador** (`python -m tests.perf`): 162.000 manos de 7 cartas/s; equity de 3.000 iteraciones en
51 ms (1 rival) y 210 ms (8 rivales); decisión completa del Cerebro del entrenador 0,7 s (6 jugadores) y **7,2 s en
mesa de 9** (solo panel del entrenador; la sala no tiene mesas de 9); API del panel < 15 ms.

**Base de datos**: copia de la base real 13 ms; verificación íntegra; restauración y arranque correctos.

## 4. Errores encontrados y corregidos en esta auditoría

| # | Gravedad | Error | Corrección |
|---|---|---|---|
| 1 | **Crítica** | **Bloqueo mutuo que congelaba todo el servidor** con varias personas: alguien que entraba a una mesa tomaba el cerrojo general y esperaba el de la mesa, mientras la mesa, entre manos, tenía el suyo y esperaba el general para devolver las fichas de quien se levantaba. Se reprodujo con 12–24 clientes; el servidor dejaba de responder incluso por HTTP | Orden de cerrojos fijo (general → mesa). Las devoluciones se apuntan con el cerrojo de la mesa y se pagan al soltarlo. Verificado con dos cargas de 24 y 40 clientes sin bloqueos |
| 2 | Media | Una persona podía registrarse como "Bot1" y parecer un bot | Nombres que empiezan por "bot", "ia_" o "ai_" reservados (prueba incluida; no había cuentas así en la base real) |
| 3 | Media | Sin cabeceras de seguridad: otra web podía meter la mesa en un iframe (clickjacking sobre los botones) | CSP con `frame-ancestors 'none'`, `X-Frame-Options`, `nosniff`, `Referrer-Policy`; comprobado en el navegador sin romper la página |
| 4 | Media | Una cuenta suspendida y sentada sin hacer nada seguía jugando | La mesa comprueba suspensiones entre manos y la levanta con sus fichas de vuelta (prueba incluida) |
| 5 | Baja | (Fase 7) Los mensajes de chat rechazados no quedaban en la auditoría porque el error deshacía la transacción | Registro en su propia transacción |

## 5. Riesgos conocidos y decisiones de producto pendientes

**5.1 Técnicos**
- **Sin control de versiones**: el mayor riesgo operativo. Inicializar git antes de cualquier despliegue.
- Un solo proceso: si se cae, se caen todas las mesas (las fichas se recuperan; la mano en curso no).
- Límites por conexión (5 cuentas al día, separación en mesas): se esquivan con VPN y pueden molestar a gente
  que comparte conexión (residencias, universidades). Detrás de un proxy hace falta `POKER_TRUSTED_PROXY`.
- La detección de traspasos de fichas es una señal para revisar, no una prueba.
- (Resuelto después: el chat libre se sustituyó por reacciones predefinidas, sin lista de palabras.)
- La carga se probó hasta 40 clientes en una máquina; no se conoce el límite real en producción.

**5.2 Decisiones que requieren revisión legal y de plataforma** (detalle en [LAUNCH.md](LAUNCH.md) §8)
1. Si cada país europeo de lanzamiento permite vender fichas virtuales para un casino social (atención especial a
   Bélgica, Países Bajos y Reino Unido).
2. Si un Sit & Go con entrada pagada en fichas que se pueden comprar cuenta como juego regulado en algún mercado.
3. Método de verificación de edad.
4. Medidas de juego responsable (límites de tiempo, autoexclusión).
5. Activación de pagos: impuestos, desistimiento, reembolsos, límite de gasto y proveedor.
6. Términos y condiciones y política de privacidad.
7. RGPD: bases legales, plazos de conservación (chat, auditoría, IP cifrada), derechos de acceso y borrado.
8. Normas de Apple y Google si hay app (casino social, edad, compras dentro de la app).
9. Restricciones de publicidad del "social casino".
10. Obligaciones de moderación de la Ley de Servicios Digitales de la UE.
11. Registro de la marca "Iron Crown Poker".

## 6. Siguiente fase recomendada

**Fase "Beta cerrada": cuenta completa y RGPD, sobre git.**
1. Inicializar git y una integración continua que ejecute las 184 pruebas en cada cambio.
2. Email de cuenta: verificación, recuperación de contraseña y avisos de moderación.
3. Borrar la cuenta y exportar los datos propios; plazos de conservación aplicados por código.
4. Páginas de términos y privacidad (texto redactado por asesoría legal).
5. Despliegue en un servidor de pruebas con HTTPS y proxy, copias programadas fuera de la máquina y monitor de
   `/healthz`; repetir `tests.load_online` allí.

En paralelo, fuera del código: la revisión legal de §5.2. Pagos apagados hasta que termine. Después de la beta: motor
por pasos (para no perder la mano en curso) y varios procesos.
