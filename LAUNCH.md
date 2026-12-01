# Reyes Poker: preparación para un lanzamiento controlado

Este documento describe lo que ya está hecho en el código para un lanzamiento pequeño y vigilado
(pocas personas, por invitación o por un país), cómo operarlo, y **qué decisiones no puede tomar el código**
y debe revisar el propietario con asesoría legal y con cada plataforma.

> **Importante.** Nada de este documento ni del producto afirma que Reyes Poker esté aprobado por un regulador
> ni que cumpla la ley de ningún país. Esa revisión no está hecha (ver §8). Tampoco hay apuestas con dinero real
> ni forma de convertir fichas en dinero: las fichas son virtuales, no se canjean, no se retiran y no se transfieren.

Resumen de qué hay y qué falta:

| Área | Estado |
|---|---|
| Autenticación y sesiones | Hecho (§1) |
| Chat, bloquear, denunciar, moderación | Hecho, con CLI para moderadores (§2) |
| Prevención de abusos | Hecho lo básico; colusión solo con señales para revisar (§3) |
| Auditoría de juego y economía | Hecho (§4) |
| Copias, migraciones, monitorización, recuperación | Hecho, falta programarlo en el servidor (§5, §6) |
| Avisos de bots de IA y fichas virtuales | Hecho en entrada, lobby, mesa, tienda y página de normas (§7) |
| Revisión legal y de plataformas | **Pendiente: decisiones del propietario** (§8) |
| Borrado de cuenta, exportar datos, recuperar contraseña | **No implementado** (§9) |

---

## 1. Autenticación y sesiones

- **Contraseñas** con scrypt (sal aleatoria por cuenta); nunca se guardan ni se registran en claro.
  Mínimo 10 caracteres. El inicio de sesión tarda lo mismo exista o no el usuario.
- **Sesiones**: token aleatorio de 256 bits en una cookie `HttpOnly`, `SameSite=Lax` y `Secure` con
  `POKER_SECURE_COOKIES=1`. En la base solo se guarda el SHA-256 del token. Caducan a los 30 días; cerrar sesión
  las borra; suspender una cuenta borra todas sus sesiones.
- **CSRF**: las peticiones que cambian algo exigen `Content-Type: application/json` y un `Origin` del propio sitio.
- **Hosts**: `POKER_ALLOWED_HOSTS` limita los nombres aceptados (DNS rebinding).
- **Edad**: crear cuenta o entrar como invitado exige marcar "tengo 18 años o más". Es una declaración, no una
  verificación (ver §8).
- **Límites de intentos**: 10 por minuto en registro/entrada por conexión; acciones, WebSocket, chat y denuncias
  también tienen límite.

En producción: HTTPS obligatorio delante (proxy inverso), `POKER_SECURE_COOKIES=1`,
`POKER_ALLOWED_HOSTS=tu-dominio` y `POKER_TRUSTED_PROXY=<IP del proxy>` para que la IP real llegue al servidor.
Sin esta última, todas las personas parecerían venir de la misma conexión y el límite de cuentas y la
anticolusión bloquearían a gente legítima.

## 2. Chat, bloqueos, denuncias y moderación

**En la mesa (para las personas):**
- Chat por mesa, solo para quien está sentado. Máximo 200 caracteres, sin enlaces, insultos de la lista tapados
  con `***`, 5 mensajes cada 10 s. Se puede ocultar el chat entero desde la mesa.
- Junto a cada mensaje de otra persona: **Bloquear** (deja de ver sus mensajes, en todas las mesas) y
  **Denunciar** (motivo + detalles; el mensaje queda adjunto). Máximo 5 denuncias por hora.
- Los bots no escriben ni leen el chat.

**Para moderadores** (`python -m poker_ai.online.moderation ...`, en el servidor):

| Comando | Para qué |
|---|---|
| `reports` | Denuncias abiertas con el mensaje denunciado |
| `resolve ID resolved\|dismissed "nota"` | Cerrar una denuncia |
| `mute USER_ID HORAS "motivo"` | Silenciar el chat de alguien |
| `suspend USER_ID DIAS "motivo"` | Suspender la cuenta (cierra sus sesiones) |
| `unsuspend USER_ID` | Levantar la suspensión |
| `hide MESSAGE_ID "motivo"` | Ocultar un mensaje a todo el mundo |
| `audit [USER_ID]` | Últimos eventos del registro de auditoría |
| `flows` | Parejas con flujo de fichas sospechoso (posible traspaso) |

Todas las acciones de moderación quedan en el registro de auditoría con `actor = operator`.

**Procedimiento recomendado**: revisar `reports` al menos una vez al día durante el lanzamiento; responder a
denuncias de acoso el mismo día; documentar en la nota de `resolve` qué se hizo. La lista de palabras es corta y
de ejemplo: ampliarla en `data/chat_blocklist.txt` (una por línea) para cada idioma del mercado.

**Efecto de una suspensión**: impide entrar, usar la API y abrir el WebSocket. Si la persona está sentada, se levanta al terminar la mano en curso (la mesa lo comprueba entre manos) y sus fichas de mesa vuelven a su cartera. En un Sit & Go su asiento pasa o se retira solo hasta quedar eliminado.

## 3. Prevención de abusos

| Riesgo | Medida |
|---|---|
| Fabricar cuentas para acumular fichas gratis | Máximo 5 cuentas nuevas por conexión y día (`accounts_per_connection_day`); los rechazos se auditan |
| Fuerza bruta de contraseñas | Límite de intentos por conexión; fallos auditados (sin la contraseña) |
| Acciones duplicadas, fuera de turno o manipuladas | El servidor decide todo; cada acción lleva `action_id`; rechazos auditados |
| Varias cuentas en la misma mesa (colusión) | Dos cuentas desde la misma conexión nunca se sientan en la misma mesa |
| Traspaso de fichas perdiendo a propósito | `moderation flows` señala parejas donde las fichas van casi siempre en un sentido. Es una señal para revisar, no una prueba |
| Saldos manipulados | Las fichas solo cambian con movimientos del libro (inmutable, idempotente). `ops status` y `ops verify` comprueban que cuadra y que no hay saldos negativos |
| Transferencias entre personas | No existen en el producto |
| Spam y enlaces en el chat | Filtro, límite de ritmo, silenciar, ocultar |

La IP nunca se guarda en claro: se guarda un hash SHA-256 con una sal secreta del servidor (`data/ip_salt`).
No copies esa sal fuera del servidor.

## 4. Registro de auditoría

Tabla `audit_log` en `data/online.db`, solo de añadir. Cada evento: fecha, actor (`user`, `system`,
`operator`), persona, persona afectada, mesa, detalles JSON y la IP cifrada cuando aplica.

- **Cuentas**: `auth.guest`, `auth.register`, `auth.login`, `auth.login_failed`, `auth.logout`,
  `auth.guest_refused`, `auth.register_refused`.
- **Juego**: `table.join`, `table.leave`, `sitgo.register`, `game.action`, `game.action_rejected`, `game.timeout`.
  Las manos completas están en `hands` / `hand_players` y las decisiones de los bots en `bot_decisions`.
- **Economía**: cada movimiento de fichas es una fila del libro `ledger` (bienvenida, bonos, compras de
  cosméticos, entradas y salidas de mesa, premios, y si se activan, compras y reembolsos de paquetes).
  Los eventos del proveedor de pagos están en `payment_events`.
- **Chat y moderación**: `chat.rejected`, `report.created`, `user.block`, `user.unblock`, `mod.*`.

**Retención**: no hay borrado automático. Definir cuánto tiempo se guardan chat, auditoría e IP cifrada es una
decisión de privacidad (§8).

## 5. Copias, migraciones y monitorización

**Copias** (`python -m poker_ai.online.ops backup`): usa la API de copia de SQLite, así que es consistente
aunque la sala esté funcionando. Guarda en `data/backups/` y conserva las 14 últimas. Después de copiar, verifica.

Programarla en Windows (cada 6 horas, como ejemplo):

```powershell
schtasks /Create /SC HOURLY /MO 6 /TN "ReyesPokerBackup" /TR "C:\ruta\poker_ai_trainer\.venv\Scripts\python.exe -m poker_ai.online.ops backup"
```

Las copias en el mismo disco no protegen de perder el disco: copiar `data/backups/` a otro sitio (otro disco,
almacenamiento externo cifrado) al menos una vez al día.

**Migraciones**: la versión del esquema está en `PRAGMA user_version`. La sala aplica las migraciones pendientes
al arrancar; `ops migrate` lo hace sin arrancarla. Las migraciones publicadas no se editan nunca: un cambio nuevo
es una entrada nueva en `db.MIGRATIONS`. **Antes de actualizar el código, haz una copia.**

**Monitorización**:
- `GET /healthz` devuelve estado, versión de esquema y mesas activas, sin datos personales. Apuntar ahí un
  monitor externo (p. ej. cada minuto) y alertar si falla o si `schema_version != expected_schema`.
- `python -m poker_ai.online.ops status`: versión, personas, libro cuadrado, fichas en carteras, saldos negativos,
  denuncias abiertas, sesiones de mesa abiertas. Revisarlo a diario durante el lanzamiento.
- Vigilar el espacio en disco (la base y las copias crecen con las manos y la auditoría).

## 6. Recuperación

| Situación | Qué hacer |
|---|---|
| La sala se cae o se reinicia | Arrancarla de nuevo. Al arrancar devuelve a cada cartera las fichas de las mesas abiertas (stack al final de la última mano completa). Una mano a medias se pierde |
| La base está dañada | Parar la sala. `ops verify` sobre la copia más reciente; si `ok`, mover `data/online.db` (y `-wal`, `-shm`) a un lado, copiar la copia en su lugar y arrancar |
| Una migración falla | Se deshace sola (transacción). Restaurar la copia previa y no desplegar esa versión |
| Saldos que no cuadran | `ops status` / `ops verify` lo detectan. No editar saldos a mano: corregir con un movimiento del libro y dejar nota |
| Cuenta comprometida | `moderation suspend` (cierra sus sesiones) y luego decidir con la persona |

Probar una restauración completa en una máquina de pruebas **antes** del lanzamiento.

## 7. Avisos en el producto

- **Bots de IA**: en la entrada, en el lobby ("los rivales marcados como BOT son programas de IA, no personas"),
  en cada asiento (insignia BOT, avatar de engranaje, estilo y nivel publicado), en la ficha de cada mesa
  ("IA: ...") y en la página **Normas y avisos** (`#/normas`, accesible sin cuenta).
- **Fichas virtuales**: en la casilla de 18+ al entrar, en la entrada, el lobby, la tienda y las normas: no tienen
  valor, no se canjean por dinero ni premios, no se retiran y no se transfieren; los premios de Sit & Go también
  son fichas virtuales; los cosméticos no dan ventaja.
- **Normas de conducta**, cómo bloquear y denunciar, y qué datos se guardan: en `#/normas`.

## 8. Decisiones que requieren revisión antes de lanzar

Estas decisiones no las resuelve el código. Necesitan asesoría legal en cada país y la lectura de las normas de
cada plataforma. Hasta entonces: **pagos apagados** (`POKER_PAYMENTS_ENABLED` vacío) y lanzamiento limitado.

**Mercados (Europa primero)**
1. **Clasificación del "casino social" en cada país.** Algunos países europeos tratan con más dureza que otros
   los juegos de azar sin dinero real cuando se pueden comprar fichas o cajas aleatorias (por ejemplo, ha habido
   debate y actuaciones en Bélgica y Países Bajos, y revisiones en Reino Unido). Confirmar para cada país de
   lanzamiento si vender fichas virtuales para un juego de póker con premios en fichas está permitido y con qué
   condiciones.
2. **Premios de Sit & Go.** El premio es solo en fichas virtuales sin valor. Confirmar que, con fichas compradas
   como entrada, eso no convierte el torneo en juego regulado en algún mercado.
3. **Verificación de edad.** Hoy es una casilla de 18+. Decidir si algún mercado o plataforma exige un método
   más fuerte y cuál.
4. **Juego responsable.** Decidir si se añaden límites de tiempo, recordatorios de sesión o autoexclusión, aunque
   no haya dinero real (algunos mercados o tiendas lo esperan).

**Pagos y consumo**
5. **Activar la compra de paquetes de fichas**: precios con impuestos por país, derecho de desistimiento en
   contenido digital, política de reembolsos, límite mensual (hoy 100 €), facturación y proveedor de pagos
   (sus propias normas sobre productos de "gambling-like").
6. **Términos y condiciones** y **política de privacidad**: no existen todavía.

**Privacidad (RGPD)**
7. Base legal de cada dato, plazos de conservación de chat, auditoría e IP cifrada, encargado del tratamiento
   (hosting, pagos), y cómo atender acceso, exportación y borrado (no implementados, §9).

**Plataformas**
8. **Tiendas de apps** (si hay app): Apple y Google tienen normas propias para casinos sociales, edad mínima,
   compras dentro de la app (en general exigen su propio sistema de pago) y regiones donde se permite.
9. **Publicidad**: las redes de anuncios suelen restringir el "social casino"; revisar antes de cualquier campaña.

**Contenido y moderación**
10. **Obligaciones de moderación** para servicios con chat en la UE (Ley de Servicios Digitales): punto de
    contacto, cómo se notifica una decisión de moderación y cómo se recurre.

**Marca**
11. Comprobar la disponibilidad de la marca "Reyes Poker" y su registro en los mercados de lanzamiento.

## 9. No implementado todavía

- Borrar la cuenta y exportar los datos propios desde el producto.
- Recuperación de contraseña (no hay email).
- Recurso de una sanción desde el producto (hoy sería por contacto con soporte).
- Verificación de edad más allá de la declaración.
- Varios procesos de servidor (las mesas viven en memoria de un único proceso).
