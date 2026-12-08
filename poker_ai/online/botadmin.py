"""Herramienta del operador para los bots de la sala (no tiene ruta web: los jugadores no pueden usarla).

    python -m poker_ai.online.botadmin approve-rules --id agresivo-v1 --name "Agresivo v1" [--rules 1,4]
    python -m poker_ai.online.botadmin approve-qtable --id aprendiz-v1 --name "Aprendiz v1"
    python -m poker_ai.online.botadmin report

Después de aprobar, asigna la estrategia a un bot en data/bots.json y reinicia la sala. Ejemplo:
    {"roster": {"cerebro_agresivo": {"label": "Cerebro agresivo", "kind": "engine", "ruleset": "agresivo-v1"}},
     "tables": {"cash-4": ["cerebro_agresivo"]}}
"""
import argparse
import json
from collections import Counter

from .. import memory
from . import db, strategies


def bot_report(online_db, examples=3):
    """Rendimiento y decisiones de cada bot: manos, fichas, BB/100, acciones y explicaciones recientes."""
    with db.connect(online_db) as conn:
        results = conn.execute("SELECT bot_id, COUNT(*) AS hands, SUM(net) AS net, SUM(net * 1.0 / big_blind) AS bb"
                               " FROM bot_results GROUP BY bot_id ORDER BY bot_id").fetchall()
        report = {}
        for r in results:
            actions = Counter(dict(conn.execute("SELECT action, COUNT(*) FROM bot_decisions WHERE bot_id = ?"
                                                " GROUP BY action", (r["bot_id"],)).fetchall()))
            recent = conn.execute("SELECT d.street, d.action, d.chips, d.info, h.variant FROM bot_decisions d"
                                  " JOIN hands h ON h.id = d.hand_id WHERE d.bot_id = ? ORDER BY d.id DESC LIMIT ?",
                                  (r["bot_id"], examples)).fetchall()
            report[r["bot_id"]] = {
                "hands": r["hands"], "net": r["net"], "bb100": round(r["bb"] / r["hands"] * 100, 1),
                "actions": dict(actions),
                "recent": [{"variant": x["variant"], "street": x["street"], "action": x["action"], "chips": x["chips"],
                            "explanation": json.loads(x["info"]).get("explanation")} for x in recent]}
    return report


def main(argv=None):
    ap = argparse.ArgumentParser(description="Bots de Iron Crown Poker: aprobar estrategias e informe")
    ap.add_argument("--online-db", default=str(db.DEFAULT_ONLINE_DB))
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("approve-rules", help="copiar reglas activas del entrenador a un conjunto aprobado")
    r.add_argument("--id", required=True)
    r.add_argument("--name", required=True)
    r.add_argument("--trainer-db", default=str(memory.DEFAULT_DB))
    r.add_argument("--rules", help="ids separados por comas (por defecto, todas las activas)")
    q = sub.add_parser("approve-qtable", help="copiar una tabla Q entrenada como estrategia aprobada")
    q.add_argument("--id", required=True)
    q.add_argument("--name", required=True)
    q.add_argument("--file", default=str(memory.DEFAULT_DB.parent / "q_table.json"))
    sub.add_parser("report", help="rendimiento y explicaciones de los bots")
    args = ap.parse_args(argv)
    db.init(args.online_db)

    if args.cmd == "approve-rules":
        ids = [int(x) for x in args.rules.split(",")] if args.rules else None
        n = strategies.approve_rules(args.trainer_db, args.online_db, args.id, args.name, ids)
        print(f"Conjunto {args.id!r} aprobado con {n} reglas. Asígnalo en data/bots.json y reinicia la sala.")
    elif args.cmd == "approve-qtable":
        n = strategies.approve_qtable(args.file, args.online_db, args.id, args.name)
        print(f"Tabla Q {args.id!r} aprobada ({n} estados). Asígnala en data/bots.json y reinicia la sala.")
    else:
        report = bot_report(args.online_db)
        if not report:
            print("Todavía no hay manos de bots registradas.")
        for bot_id, r in report.items():
            print(f"\n{bot_id}: {r['hands']} manos · {r['net']:+} fichas · {r['bb100']:+} BB/100 · acciones {r['actions']}")
            for x in r["recent"]:
                print(f"   [{x['variant']} {x['street']}] {x['action']} {x['chips']}: {x['explanation']}")


if __name__ == "__main__":
    main()
