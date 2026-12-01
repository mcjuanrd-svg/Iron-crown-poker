"""python -m poker_ai.web [--port 8000] [--db data/poker.db]"""
import argparse

from ..memory import DEFAULT_DB
from .server import serve

ap = argparse.ArgumentParser(description="Panel de POKER AI TRAINER")
ap.add_argument("--port", type=int, default=8000)
ap.add_argument("--db", default=str(DEFAULT_DB))
args = ap.parse_args()
_app, server = serve(args.db, port=args.port)
print(f"POKER AI TRAINER en http://127.0.0.1:{args.port}  (Ctrl+C para salir)")
try:
    server.serve_forever()
except KeyboardInterrupt:
    pass
