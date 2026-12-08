"""Operación de la sala: copias de seguridad, verificación, migraciones y estado.

    python -m poker_ai.online.ops backup            # copia consistente aunque la sala esté funcionando
    python -m poker_ai.online.ops verify data\\backups\\online-20261201-120000.db
    python -m poker_ai.online.ops migrate           # aplica migraciones pendientes (la sala también lo hace al arrancar)
    python -m poker_ai.online.ops status            # versión del esquema, auditoría del libro, denuncias abiertas

Restaurar (con la sala parada): verificar la copia, mover data/online.db a un lado y copiar la copia en su
lugar; al arrancar, la sala devuelve a la cartera las fichas de las mesas abiertas en el momento de la copia.
"""
import argparse
import datetime
import sqlite3
from pathlib import Path

from . import db, ledger

KEEP = 14  # copias que se conservan


def backup(online_db, dest_dir=None, keep=KEEP):
    dest_dir = Path(dest_dir or Path(online_db).parent / "backups")
    dest_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d-%H%M%S-%f")
    target = dest_dir / f"online-{stamp}.db"
    src = sqlite3.connect(str(online_db))
    dst = sqlite3.connect(str(target))
    with dst:
        src.backup(dst)  # API de copia de SQLite: consistente con escrituras en curso (WAL)
    src.close()
    dst.close()
    copies = sorted(dest_dir.glob("online-*.db"))
    for old in copies[:-keep]:
        old.unlink()
    return target


def verify(path):
    """Comprueba que una copia es legible, íntegra, tiene la versión de esquema esperada y un libro coherente."""
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        integrity = conn.execute("PRAGMA integrity_check").fetchone()[0]
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        audit = ledger.audit(conn)
        users = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    finally:
        conn.close()
    return {"integrity": integrity, "schema_version": version, "expected_schema": db.SCHEMA_VERSION,
            "ledger_ok": audit["ok"], "users": users,
            "ok": integrity == "ok" and version <= db.SCHEMA_VERSION and audit["ok"]}


def status(online_db):
    with db.connect(online_db) as conn:
        audit = ledger.audit(conn)
        return {"schema_version": conn.execute("PRAGMA user_version").fetchone()[0],
                "expected_schema": db.SCHEMA_VERSION, "users": conn.execute("SELECT COUNT(*) FROM users").fetchone()[0],
                "ledger_ok": audit["ok"], "chips_in_wallets": audit["total"],
                "negative_balances": len(audit["negative_balances"]),
                "open_reports": conn.execute("SELECT COUNT(*) FROM reports WHERE status = 'open'").fetchone()[0],
                "open_table_sessions": conn.execute("SELECT COUNT(*) FROM table_sessions WHERE closed_at IS NULL").fetchone()[0]}


def main(argv=None):
    ap = argparse.ArgumentParser(description="Operación de Iron Crown Poker")
    ap.add_argument("--online-db", default=str(db.DEFAULT_ONLINE_DB))
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("backup")
    b.add_argument("--dest")
    v = sub.add_parser("verify")
    v.add_argument("path")
    sub.add_parser("migrate")
    sub.add_parser("status")
    args = ap.parse_args(argv)
    if args.cmd == "backup":
        target = backup(args.online_db, args.dest)
        print(f"Copia creada: {target}\n{verify(target)}")
    elif args.cmd == "verify":
        result = verify(args.path)
        print(result)
        raise SystemExit(0 if result["ok"] else 1)
    elif args.cmd == "migrate":
        db.init(args.online_db)
        print(f"Esquema en la versión {db.SCHEMA_VERSION}.")
    else:
        db.init(args.online_db)
        print(status(args.online_db))


if __name__ == "__main__":
    main()
