"""Base de datos de la sala online (data/online.db), separada de la del entrenador (data/poker.db).

Cuentas, sesiones, libro contable de fichas virtuales, sesiones de mesa, Sit & Go e historial de manos.
"""
import sqlite3
from contextlib import contextmanager
from pathlib import Path

DEFAULT_ONLINE_DB = Path(__file__).resolve().parent.parent.parent / "data" / "online.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    username TEXT UNIQUE COLLATE NOCASE,   -- NULL para invitados
    display_name TEXT NOT NULL,
    password_hash TEXT,                    -- scrypt; NULL para invitados
    is_guest INTEGER NOT NULL,
    age_confirmed_at TEXT NOT NULL,        -- confirmó tener 18 años o más
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS sessions (
    token_hash TEXT PRIMARY KEY,           -- sha256 del token: el token en claro solo lo tiene el navegador
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    expires_at TEXT NOT NULL
);
-- Libro contable: el saldo es la suma de movimientos inmutables. Nunca se edita un saldo.
CREATE TABLE IF NOT EXISTS ledger (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    amount INTEGER NOT NULL,               -- positivo: entra; negativo: sale
    kind TEXT NOT NULL,                    -- welcome | daily_bonus | buy_in | cash_out | sitgo_fee | sitgo_refund | sitgo_prize
    ref TEXT,
    idem_key TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE (user_id, idem_key)
);
CREATE INDEX IF NOT EXISTS ledger_user ON ledger(user_id);
-- Fichas de un usuario sentado en una mesa cash; el stack se guarda tras cada mano para no perderlo si el servidor cae.
CREATE TABLE IF NOT EXISTS table_sessions (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    table_id TEXT NOT NULL,
    buy_in INTEGER NOT NULL,
    stack INTEGER NOT NULL,
    opened_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    closed_at TEXT
);
CREATE TABLE IF NOT EXISTS sitgo_entries (
    id INTEGER PRIMARY KEY,
    sitgo_id TEXT NOT NULL,                -- instancia del torneo
    catalog_id TEXT NOT NULL,
    user_id INTEGER NOT NULL REFERENCES users(id),
    fee INTEGER NOT NULL,
    status TEXT NOT NULL,                  -- registered | playing | finished | refunded
    place INTEGER,
    prize INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS hands (
    id INTEGER PRIMARY KEY,
    table_id TEXT NOT NULL,
    hand_no INTEGER NOT NULL,
    variant TEXT NOT NULL,
    mode TEXT NOT NULL,
    history TEXT NOT NULL,
    replay TEXT NOT NULL,
    played_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
-- Estrategias aprobadas por el operador: copias congeladas. Los bots solo usan esto, nunca datos de usuarios.
CREATE TABLE IF NOT EXISTS rulesets (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    rules TEXT NOT NULL,                   -- JSON: reglas tal como estaban al aprobarlas
    source TEXT NOT NULL,
    approved_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS qtables (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    data TEXT NOT NULL,                    -- JSON de TabularQ
    source TEXT NOT NULL,
    approved_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
-- Registro de decisiones de los bots y su resultado, para explicarlas y evaluarlas (solo operador).
CREATE TABLE IF NOT EXISTS bot_decisions (
    id INTEGER PRIMARY KEY,
    hand_id INTEGER NOT NULL REFERENCES hands(id) ON DELETE CASCADE,
    seat INTEGER NOT NULL,
    bot_id TEXT NOT NULL,
    street TEXT NOT NULL,
    action TEXT NOT NULL,                  -- acción final aplicada por el motor
    chips INTEGER NOT NULL,
    to_call INTEGER NOT NULL,
    pot INTEGER NOT NULL,
    info TEXT NOT NULL                     -- JSON: explicación, equity, reglas aplicadas, valores Q...
);
CREATE TABLE IF NOT EXISTS bot_results (
    hand_id INTEGER NOT NULL REFERENCES hands(id) ON DELETE CASCADE,
    seat INTEGER NOT NULL,
    bot_id TEXT NOT NULL,
    net INTEGER NOT NULL,
    big_blind INTEGER NOT NULL,
    PRIMARY KEY (hand_id, seat)
);
-- Cosméticos: solo estéticos. Se compran con fichas virtuales; nunca dan ventaja en el juego.
CREATE TABLE IF NOT EXISTS inventory (
    user_id INTEGER NOT NULL REFERENCES users(id),
    item_id TEXT NOT NULL,
    acquired_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (user_id, item_id)
);
CREATE TABLE IF NOT EXISTS equipped (
    user_id INTEGER NOT NULL REFERENCES users(id),
    slot TEXT NOT NULL,                    -- avatar | outfit | theme | card_back
    item_id TEXT NOT NULL,
    PRIMARY KEY (user_id, slot)
);
-- Pedidos de paquetes de fichas (solo si los pagos están activados). Nunca se guardan datos de tarjeta:
-- el pago ocurre en la página del proveedor y aquí solo queda su referencia.
CREATE TABLE IF NOT EXISTS orders (
    id TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    pack_id TEXT NOT NULL,
    chips INTEGER NOT NULL,
    amount_cents INTEGER NOT NULL,
    currency TEXT NOT NULL,
    provider TEXT NOT NULL,
    provider_ref TEXT UNIQUE,              -- id de la sesión de pago del proveedor
    payment_ref TEXT,                      -- id del cobro (para enlazar reembolsos)
    status TEXT NOT NULL,                  -- created | paid | refunded
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS payment_events (
    event_id TEXT PRIMARY KEY,             -- cada aviso del proveedor se procesa una sola vez
    type TEXT NOT NULL,
    received_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS hand_players (
    hand_id INTEGER NOT NULL REFERENCES hands(id) ON DELETE CASCADE,
    user_id INTEGER NOT NULL REFERENCES users(id),
    seat INTEGER NOT NULL,
    net INTEGER NOT NULL,
    PRIMARY KEY (hand_id, user_id)
);
"""


# Migraciones: la versión de la base va en PRAGMA user_version. SCHEMA es la versión 1; cada cambio posterior
# es una entrada nueva (nunca se edita una ya publicada). Una base nueva y una antigua siguen el mismo camino.
MIGRATIONS = [
    (1, "esquema inicial", []),
    (2, "moderación, chat y auditoría", [
        "ALTER TABLE users ADD COLUMN banned_until TEXT",
        "ALTER TABLE users ADD COLUMN ban_reason TEXT",
        "ALTER TABLE users ADD COLUMN chat_muted_until TEXT",
        "ALTER TABLE users ADD COLUMN created_ip_hash TEXT",   # IP cifrada: limitar cuentas, nunca la IP en claro
        """CREATE TABLE audit_log (
            id INTEGER PRIMARY KEY,
            at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            actor TEXT NOT NULL,                  -- user | system | operator
            actor_user_id INTEGER,
            event TEXT NOT NULL,
            target_user_id INTEGER,
            table_id TEXT,
            details TEXT NOT NULL DEFAULT '{}',
            ip_hash TEXT)""",
        "CREATE INDEX audit_user ON audit_log(actor_user_id)",
        "CREATE INDEX audit_event ON audit_log(event)",
        """CREATE TABLE chat_messages (
            id INTEGER PRIMARY KEY,
            table_id TEXT NOT NULL,
            user_id INTEGER NOT NULL REFERENCES users(id),
            text TEXT NOT NULL,
            hidden INTEGER NOT NULL DEFAULT 0,    -- ocultado por moderación
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""",
        """CREATE TABLE reports (
            id INTEGER PRIMARY KEY,
            reporter_id INTEGER NOT NULL REFERENCES users(id),
            target_user_id INTEGER NOT NULL REFERENCES users(id),
            reason TEXT NOT NULL,                 -- chat | cheating | name | other
            details TEXT,
            message_id INTEGER REFERENCES chat_messages(id),
            table_id TEXT,
            status TEXT NOT NULL DEFAULT 'open',  -- open | resolved | dismissed
            resolution TEXT,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            resolved_at TEXT)""",
        """CREATE TABLE blocks (
            user_id INTEGER NOT NULL REFERENCES users(id),
            blocked_user_id INTEGER NOT NULL REFERENCES users(id),
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            PRIMARY KEY (user_id, blocked_user_id))""",
    ]),
    (3, "rueda de premios", [
        # una fila por tirada; el premio se decide en el servidor y se apunta aquí y en el libro (ledger)
        """CREATE TABLE wheel_spins (
            id INTEGER PRIMARY KEY,
            user_id INTEGER NOT NULL REFERENCES users(id),
            request_id TEXT NOT NULL,             -- lo genera el cliente; repetirlo devuelve la misma tirada
            segment INTEGER NOT NULL,
            chips INTEGER NOT NULL,
            spun_at TEXT NOT NULL,                -- ISO UTC del servidor; el tiempo de espera cuenta desde aquí
            UNIQUE (user_id, request_id))""",
        "CREATE INDEX wheel_user ON wheel_spins(user_id, spun_at)",
    ]),
    (4, "perfil y niveles", [
        "ALTER TABLE users ADD COLUMN avatar TEXT",          # personaje elegido en el perfil (NULL: el de la tienda)
        # jugada con la que ganó en el enfrentamiento final (high_card … royal_flush); se apunta desde esta versión
        "ALTER TABLE hand_players ADD COLUMN won_rank TEXT",
        "CREATE INDEX hand_players_user ON hand_players(user_id)",
    ]),
    (5, "nivel guardado y rangos", [
        # nivel y fichas ganadas dentro del nivel (profile.add_winnings); el nivel ya no se recalcula desde las manos
        "ALTER TABLE users ADD COLUMN level INTEGER NOT NULL DEFAULT 1",
        "ALTER TABLE users ADD COLUMN level_progress INTEGER NOT NULL DEFAULT 0",
        # nadie baja de nivel con la tabla de costes nueva: se conserva el que tenía con la antigua y lo que llevaba
        # ganado dentro de él (si ya paga el nivel siguiente, sube al leerlo; profile.advance)
        """UPDATE users SET level_progress = (SELECT COALESCE(SUM(hp.net), 0) FROM hand_players hp JOIN hands h ON h.id = hp.hand_id
             WHERE hp.user_id = users.id AND hp.net > 0 AND h.mode = 'cash')""",
        """UPDATE users SET level = CASE WHEN level_progress < 10000 THEN 1 WHEN level_progress < 20000 THEN 2
             WHEN level_progress < 3720000 THEN 3 + (level_progress - 20000) / 100000
             WHEN level_progress < 63720000 THEN 40 + (level_progress - 3720000) / 1000000
             ELSE 100 + (level_progress - 63720000) / 1000000000 END""",
        """UPDATE users SET level_progress = level_progress - CASE WHEN level = 1 THEN 0 WHEN level = 2 THEN 10000
             WHEN level <= 40 THEN 20000 + (level - 3) * 100000 WHEN level <= 100 THEN 3720000 + (level - 40) * 1000000
             ELSE 63720000 + (level - 100) * 1000000000 END""",
    ]),
]
SCHEMA_VERSION = MIGRATIONS[-1][0]


def init(path):
    path = str(path)
    if path != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    with connect(path) as conn:
        conn.executescript(SCHEMA)
        current = conn.execute("PRAGMA user_version").fetchone()[0]
        for version, _name, statements in MIGRATIONS:
            if version <= current:
                continue
            conn.execute("BEGIN IMMEDIATE")
            try:
                for sql in statements:
                    conn.execute(sql)
                conn.execute(f"PRAGMA user_version = {version}")
                conn.execute("COMMIT")
            except BaseException:
                conn.execute("ROLLBACK")
                raise


@contextmanager
def connect(path):
    """Una conexión por operación: segura entre hilos (el motor juega en hilos, la API en asyncio)."""
    conn = sqlite3.connect(str(path), timeout=30, isolation_level=None)  # transacciones explícitas
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    if str(path) != ":memory:":
        conn.execute("PRAGMA journal_mode = WAL")
    try:
        yield conn
    finally:
        conn.close()


@contextmanager
def transaction(path):
    """BEGIN IMMEDIATE: un solo escritor a la vez, así dos operaciones no pueden gastar el mismo saldo."""
    with connect(path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        try:
            yield conn
            conn.execute("COMMIT")
        except BaseException:
            conn.execute("ROLLBACK")
            raise
