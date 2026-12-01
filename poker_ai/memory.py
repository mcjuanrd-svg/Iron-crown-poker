"""Persistencia SQLite: instrucciones, estrategias, manos, decisiones y errores."""
import sqlite3
from pathlib import Path

DEFAULT_DB = Path(__file__).resolve().parent.parent / "data" / "poker.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS instructions (
    id INTEGER PRIMARY KEY,
    text TEXT NOT NULL,                 -- lo que escribió el entrenador
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS strategies (
    id INTEGER PRIMARY KEY,
    instruction_id INTEGER REFERENCES instructions(id) ON DELETE SET NULL,
    name TEXT NOT NULL,
    description TEXT NOT NULL,          -- texto original del entrenador
    conditions TEXT NOT NULL,           -- JSON: cuándo aplica la regla
    action TEXT NOT NULL,               -- JSON: style / force / forbid
    priority INTEGER NOT NULL DEFAULT 5,
    kind TEXT NOT NULL,                 -- mandatory | preference | experimental
    weight REAL NOT NULL DEFAULT 1.0,   -- solo lo cambia el entrenador o un aprendizaje que él apruebe
    active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    times_applied INTEGER NOT NULL DEFAULT 0,
    result_chips INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS simulations (
    id INTEGER PRIMARY KEY,
    label TEXT NOT NULL,
    opponent TEXT NOT NULL,
    hands INTEGER NOT NULL,
    bb100 REAL NOT NULL,                -- resultado bruto
    ev_bb100 REAL NOT NULL,             -- ajustado por equity en all-in: lo que mide la calidad
    ci95 REAL NOT NULL,                 -- +- del intervalo de confianza del 95% sobre ev_bb100
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS proposals (
    id INTEGER PRIMARY KEY,
    kind TEXT NOT NULL,                 -- deactivate | add
    rule_id INTEGER REFERENCES strategies(id) ON DELETE CASCADE,
    current TEXT NOT NULL,
    alternative TEXT NOT NULL,
    payload TEXT,                       -- JSON de la regla nueva (kind = add)
    hands INTEGER NOT NULL,
    current_bb100 REAL NOT NULL,
    alternative_bb100 REAL NOT NULL,
    diff_bb100 REAL NOT NULL,
    ci_low REAL NOT NULL,
    ci_high REAL NOT NULL,
    confidence REAL NOT NULL,           -- probabilidad de que la alternativa sea mejor
    recommendation TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',  -- pending | accepted | rejected
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS hands (
    id INTEGER PRIMARY KEY,
    mode TEXT NOT NULL,                 -- trainer | simulation | analysis | evaluation
    hole_cards TEXT NOT NULL,
    board TEXT NOT NULL DEFAULT '',
    position TEXT,
    result_chips INTEGER,               -- NULL hasta terminar la mano
    ev_chips REAL,                      -- resultado ajustado por equity en all-in
    history TEXT,                       -- historial completo legible
    replay TEXT,                        -- JSON paso a paso para reproducir la mano
    played_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE IF NOT EXISTS decisions (
    id INTEGER PRIMARY KEY,
    hand_id INTEGER NOT NULL REFERENCES hands(id) ON DELETE CASCADE,
    street TEXT NOT NULL,               -- preflop | flop | turn | river
    action TEXT NOT NULL,
    amount INTEGER NOT NULL DEFAULT 0,
    equity REAL,
    pot_odds REAL,
    ev REAL,
    rules_applied TEXT NOT NULL DEFAULT '[]',  -- JSON con ids de strategies
    reasoning TEXT
);
CREATE TABLE IF NOT EXISTS errors (
    id INTEGER PRIMARY KEY,
    decision_id INTEGER NOT NULL REFERENCES decisions(id) ON DELETE CASCADE,
    source TEXT NOT NULL,               -- trainer | ev_analysis
    note TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
"""


# Columnas añadidas después de crear la tabla: una base de una versión anterior las recibe al abrirse.
ADDED_COLUMNS = [
    ("hands", "ev_chips", "REAL"),
    ("hands", "history", "TEXT"),
    ("hands", "replay", "TEXT"),
    ("errors", "created_at", "TEXT"),
]


def connect(path=DEFAULT_DB):
    """Abre la base (la crea con el esquema si no existe y la pone al día si es antigua)."""
    path = str(path)
    if path != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    # timeout: el panel escribe desde varios hilos; se espera al otro escritor en vez de fallar
    conn = sqlite3.connect(path, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    if path != ":memory:":
        conn.execute("PRAGMA journal_mode = WAL")  # lectores no bloquean al escritor
    conn.executescript(SCHEMA)
    for table, column, ctype in ADDED_COLUMNS:
        if column not in {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ctype}")
    conn.commit()
    return conn
