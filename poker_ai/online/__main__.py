"""python -m poker_ai.online [--port 8080] [--db data/online.db]"""
import argparse
import os

import uvicorn

from .app import create_app
from .tables import Settings

ap = argparse.ArgumentParser(description="Sala online Iron Crown Poker")
ap.add_argument("--host", default="127.0.0.1")
ap.add_argument("--port", type=int, default=8080)
ap.add_argument("--db", default=None, help="base de datos de la sala (por defecto data/online.db)")
args = ap.parse_args()
settings = Settings(turn_seconds=float(os.environ.get("POKER_TURN_SECONDS", 14)),
                    sitgo_fill_seconds=float(os.environ.get("POKER_SITGO_FILL_SECONDS", 20)),
                    big_pot_bb=float(os.environ.get("POKER_BIG_POT_BB", 25)))
print(f"Iron Crown Poker online en http://{args.host}:{args.port}/sala/  (Ctrl+C para salir)")
# Detrás de un proxy inverso, la IP real llega en X-Forwarded-For; solo se acepta del proxy indicado.
# Sin esto todas las personas compartirían la IP del proxy (límite de cuentas y anticolusión dejarían de servir).
proxy = os.environ.get("POKER_TRUSTED_PROXY")
uvicorn.run(create_app(args.db, settings), host=args.host, port=args.port, log_level="warning",
            proxy_headers=bool(proxy), forwarded_allow_ips=proxy or None)
