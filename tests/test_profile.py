"""Perfil: niveles por fichas ganadas (nunca bajan), estadísticas reales, nombre y avatar que se guardan."""
import os
import sqlite3
import tempfile
import unittest

from poker_ai.online import db, profile
from tests.test_economy import new_db, new_user

try:
    from fastapi.testclient import TestClient

    from poker_ai.online.app import create_app
    from poker_ai.online.tables import Settings
    DEPS = True
except ImportError:
    DEPS = False


def mano(conn, uid, net, mode="cash", rank=None):
    hid = conn.execute("INSERT INTO hands (table_id, hand_no, variant, mode, history, replay) VALUES ('t', 1, 'holdem', ?, '', '')",
                       (mode,)).lastrowid
    conn.execute("INSERT INTO hand_players (hand_id, user_id, seat, net, won_rank) VALUES (?, ?, 0, ?, ?)", (hid, uid, net, rank))
    return hid


class LevelTest(unittest.TestCase):
    def test_thresholds(self):
        nivel = lambda won: profile.level_for(won)["level"]
        casos = {0: 1, 9_999: 1, 10_000: 2, 19_999: 2, 20_000: 3, 119_999: 3, 120_000: 4,
                 3_719_999: 39, 3_720_000: 40, 4_719_999: 40, 4_720_000: 41,
                 63_719_999: 99, 63_720_000: 100, 1_063_719_999: 100, 1_063_720_000: 101}
        for won, esperado in casos.items():
            self.assertEqual(nivel(won), esperado, won)
        info = profile.level_for(25_000)
        self.assertEqual((info["floor"], info["next"]), (20_000, 120_000))
        self.assertEqual(nivel(-500), 1)


class StatsTest(unittest.TestCase):
    def test_only_cash_winnings_count_and_losses_never_subtract(self):
        path = new_db()
        uid = new_user(path)
        with db.transaction(path) as conn:
            self.assertEqual(profile.get(conn, uid)["stats"]["biggest_win"], None)  # sin datos todavía
            h = mano(conn, uid, 8_000, rank="flush")
            mano(conn, uid, -5_000)
            mano(conn, uid, 2_500, rank="pair")      # bote dividido: cuenta solo su parte neta
            mano(conn, uid, 50_000, mode="sitgo")    # fichas de torneo: no suben de nivel
            with self.assertRaises(sqlite3.IntegrityError):  # la misma mano no se apunta dos veces
                conn.execute("INSERT INTO hand_players (hand_id, user_id, seat, net) VALUES (?, ?, 0, 8000)", (h, uid))
        with db.connect(path) as conn:
            p = profile.get(conn, uid)
        self.assertEqual(p["level"]["won"], 10_500)
        self.assertEqual(p["level"]["level"], 2)
        s = p["stats"]
        self.assertEqual((s["hands_played"], s["hands_lost"], s["biggest_win"]), (4, 1, 8_000))
        self.assertEqual(sorted((r["rank"], r["count"]) for r in s["hands_won_by_rank"]), [("flush", 1), ("pair", 1)])
        self.assertTrue(p["registered_at"])

    def test_name_and_avatar_rules(self):
        path = new_db()
        uid = new_user(path)
        for malo in ["Marie", "bot_juan", "Crupier", "ab", "x" * 21, "<script>"]:
            with self.assertRaises(profile.ProfileError, msg=malo), db.transaction(path) as conn:
                profile.update(conn, uid, display_name=malo)
        with self.assertRaises(profile.ProfileError), db.transaction(path) as conn:
            profile.update(conn, uid, avatar="godzilla")
        with db.transaction(path) as conn:
            profile.update(conn, uid, display_name="  Juan   Reyes ", avatar="reina")
        with db.connect(path) as conn:
            p = profile.get(conn, uid)
        self.assertEqual((p["display_name"], p["avatar"]), ("Juan Reyes", "reina"))
        for a in profile.AVATARS:
            self.assertTrue(os.path.exists(os.path.join(os.path.dirname(profile.__file__), "..", "web", "static",
                                                        "sala", "avatares", f"{a}.webp")), a)


@unittest.skipUnless(DEPS, "faltan las dependencias de la sala online (requirements-dev.txt)")
class ProfileApiTest(unittest.TestCase):
    def setUp(self):
        self.app = create_app(os.path.join(tempfile.mkdtemp(), "online.db"),
                              Settings(turn_seconds=0.05, bot_delay=0, hand_pause=0, max_timeouts=10_000),
                              allowed_hosts=["testserver"], accounts_per_connection_day=0)
        self.http = TestClient(self.app)
        self.http.__enter__()
        self.addCleanup(self.http.__exit__, None, None, None)
        self.http.headers.update({"Content-Type": "application/json"})
        self.assertEqual(self.http.post("/api/auth/guest", json={"age_confirmed": True}).status_code, 200)

    def test_edit_persists_and_shows_at_the_table(self):
        p = self.http.get("/api/me/profile").json()
        self.assertEqual((p["level"]["level"], p["stats"]["tables_played"], p["avatar"]), (1, 0, None))
        r = self.http.put("/api/me/profile", json={"display_name": "Doña Pepa", "avatar": "bufon"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(self.http.put("/api/me/profile", json={"display_name": "Raymer"}).status_code, 400)
        me = self.http.get("/api/me").json()
        self.assertEqual((me["display_name"], me["avatar"]), ("Doña Pepa", "bufon"))
        self.assertEqual(self.http.post("/api/tables/cash-1/join", json={"buy_in": 200}).status_code, 200)
        self.assertEqual(self.http.get("/api/me/profile").json()["stats"]["tables_played"], 1)
        self.assertEqual(self.http.put("/api/me/profile", json={"avatar": ""}).json()["avatar"], None)

    def test_avatar_change_reaches_the_table_at_once(self):
        self.assertEqual(self.http.post("/api/tables/cash-1/join", json={"buy_in": 200}).status_code, 200)
        uid = self.http.get("/api/me").json()["id"]
        self.http.put("/api/me/profile", json={"display_name": "Sir Pepe", "avatar": "caballero"})
        reg = self.app.state.registry
        yo = next(p for p in reg.view_for(reg.table_of(uid), uid)["players"] if p.get("hero"))
        self.assertEqual((yo["name"], yo["cosmetics"]["character"]), ("Sir Pepe", "caballero"))
