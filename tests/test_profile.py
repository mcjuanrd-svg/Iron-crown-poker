"""Perfil: niveles y rangos por fichas ganadas en cada nivel (nunca bajan), estadísticas reales, nombre y avatar que se guardan."""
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
    def test_costs_per_level(self):
        paje = [100_000, 110_000, 120_000, 130_000, 140_000, 150_000, 160_000, 180_000, 200_000]
        self.assertEqual([profile.level_cost(n) for n in range(1, 10)], paje)
        casos = {10: 230_000, 11: 260_000, 39: 1_100_000,          # Escudero: +30.000
                 40: 1_140_000, 41: 1_180_000, 69: 2_300_000,      # Caballero: +40.000
                 70: 2_350_000, 99: 3_800_000,                     # Conde: +50.000
                 100: 3_850_000, 101: 3_900_000, 150: 6_350_000}   # Lord: +50.000, sin tope
        for nivel, coste in casos.items():
            self.assertEqual(profile.level_cost(nivel), coste, nivel)

    def test_ranks_do_not_overlap(self):
        casos = {1: "paje", 9: "paje", 10: "escudero", 39: "escudero", 40: "caballero", 69: "caballero",
                 70: "conde", 99: "conde", 100: "lord", 250: "lord"}
        for nivel, rango in casos.items():
            self.assertEqual(profile.rank_of(nivel), rango, nivel)

    def test_progress_resets_on_promotion_and_carries_the_rest(self):
        self.assertEqual(profile.advance(1, 99_999), (1, 99_999))
        self.assertEqual(profile.advance(1, 100_000), (2, 0))
        self.assertEqual(profile.advance(1, 210_005), (3, 5))
        self.assertEqual(profile.advance(0, -10), (1, 0))

    def test_winnings_persist_and_losses_never_lower_the_level(self):
        path = new_db()
        uid = new_user(path)
        with db.transaction(path) as conn:
            self.assertEqual(profile.add_winnings(conn, uid, 60_000), 1)
            self.assertEqual(profile.add_winnings(conn, uid, 50_000), 2)     # 110.000: sube y sobran 10.000
            self.assertEqual(profile.add_winnings(conn, uid, -90_000), 2)    # perder no resta
        with db.connect(path) as conn:
            self.assertEqual(profile.level_info(conn, uid), {"level": 2, "rank": "paje", "progress": 10_000, "cost": 110_000})

    def test_migration_keeps_the_old_level(self):
        """Con los costes nuevos nadie baja: el nivel antiguo (por fichas ganadas en total) se conserva."""
        path = new_db()
        uids = [new_user(path) for _ in range(3)]
        with db.transaction(path) as conn:
            mano(conn, uids[0], 25_000)                 # nivel 3 antiguo, 5.000 dentro del nivel
            mano(conn, uids[1], 4_720_000)              # nivel 41 antiguo justo
            mano(conn, uids[1], 9_000, mode="sitgo")    # torneo: no cuenta
            for sql in db.MIGRATIONS[-1][2][2:]:        # vuelve a pasar las actualizaciones de la migración 5
                conn.execute(sql)
            info = [profile.level_info(conn, u) for u in uids]
        self.assertEqual([(i["level"], i["progress"]) for i in info], [(3, 5_000), (41, 0), (1, 0)])
        self.assertEqual(info[1]["rank"], "caballero")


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
        self.assertEqual((p["level"]["level"], p["level"]["rank"]), (1, "paje"))  # el nivel lo sube la mesa (add_winnings)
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
        self.assertEqual(self.http.post("/api/tables/cash-1/join", json={"buy_in": 1000}).status_code, 200)
        self.assertEqual(self.http.get("/api/me/profile").json()["stats"]["tables_played"], 1)
        self.assertEqual(self.http.put("/api/me/profile", json={"avatar": ""}).json()["avatar"], None)

    def test_table_counts_only_the_net_won_in_cash_hands(self):
        """La mesa sube el progreso con lo neto que se lleva en cada mano (res.net), en la misma transacción que la mano."""
        from tests.test_online_bots import FAST, guest, play_hands
        from poker_ai.online.tables import Registry
        path = new_db()
        user = guest(path)
        play_hands(Registry(path, Settings(**FAST)), user, "cash-1", 10000, hands=12)
        with db.connect(path) as conn:
            won = conn.execute("SELECT COALESCE(SUM(hp.net), 0) FROM hand_players hp JOIN hands h ON h.id = hp.hand_id"
                               " WHERE hp.user_id = ? AND hp.net > 0 AND h.mode = 'cash'", (user["id"],)).fetchone()[0]
            info = profile.level_info(conn, user["id"])
        self.assertEqual((info["level"], info["progress"]), profile.advance(1, won))

    def test_avatar_change_reaches_the_table_at_once(self):
        self.assertEqual(self.http.post("/api/tables/cash-1/join", json={"buy_in": 1000}).status_code, 200)
        uid = self.http.get("/api/me").json()["id"]
        self.http.put("/api/me/profile", json={"display_name": "Sir Pepe", "avatar": "caballero"})
        reg = self.app.state.registry
        yo = next(p for p in reg.view_for(reg.table_of(uid), uid)["players"] if p.get("hero"))
        self.assertEqual((yo["name"], yo["cosmetics"]["character"]), ("Sir Pepe", "caballero"))
