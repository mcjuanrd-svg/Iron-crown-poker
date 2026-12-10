# Cash sin fichas: sigues sentado, recompras (4 s de aviso) y AUTO RELOAD repone el buy-in de entrada entre manos.
# Mesa sin hilo: se prueban los cobros directamente (cartera, sesión, duplicados, saldo insuficiente, mano en juego).
import os
import tempfile
import unittest

from poker_ai import lobby as LOBBY
from poker_ai.online import accounts, db, ledger
from poker_ai.online.tables import REBUY_SECONDS, GameError, OnlineTable, Seat, Settings


class _Registry:
    def _notify(self, *a):
        pass


class _Clock:
    t = 100.0
    now = classmethod(lambda cls: cls.t)


class RebuyTest(unittest.TestCase):
    def setUp(self):
        self.path = os.path.join(tempfile.mkdtemp(), "rebuy.db")
        db.init(self.path)
        self.table = OnlineTable("cash-1#1", LOBBY.TABLE_BY_ID["cash-1"], Settings(), self.path, _Registry())
        self.table.clock = _Clock()

    def sit(self, buy_in=5_000, balance_after=None):
        """Una persona sentada con `buy_in` (cobrado como en join_cash); su cartera queda en `balance_after`."""
        with db.transaction(self.path) as conn:
            accounts.create_guest(conn, per_day=0)
            user = dict(conn.execute("SELECT * FROM users ORDER BY id DESC LIMIT 1").fetchone())
            sid = conn.execute("INSERT INTO table_sessions (user_id, table_id, buy_in, stack) VALUES (?, ?, ?, ?)",
                               (user["id"], "cash-1", buy_in, buy_in)).lastrowid
            ledger.post(conn, user["id"], -buy_in, "buy_in", idem_key=f"buyin:{sid}")
            if balance_after is not None:
                ledger.post(conn, user["id"], balance_after - ledger.balance(conn, user["id"]), "dev_adjust",
                            allow_negative=True)
        seat = Seat(user=user, stack=buy_in, session_id=sid)
        self.table.seats[0] = seat
        return seat

    def wallet(self, seat):
        with db.connect(self.path) as conn:
            return ledger.balance(conn, seat.user["id"])

    def session(self, seat):
        with db.connect(self.path) as conn:
            return dict(conn.execute("SELECT buy_in, stack FROM table_sessions WHERE id = ?", (seat.session_id,)).fetchone())

    def test_rebuy_once_back_to_entry_buy_in(self):
        seat = self.sit(5_000)
        before = self.wallet(seat)
        with self.assertRaises(GameError):  # con fichas no hay recompra
            self.table.rebuy(seat.user["id"])
        seat.stack = 0
        self.assertEqual(self.table.rebuy(seat.user["id"]), 5_000)
        self.assertEqual((seat.stack, self.wallet(seat)), (5_000, before - 5_000))
        self.assertEqual(self.session(seat), {"buy_in": 10_000, "stack": 10_000})  # tras un reinicio se devuelve
        with self.assertRaises(GameError):  # doble clic: no cobra dos veces
            self.table.rebuy(seat.user["id"])
        self.assertEqual(self.wallet(seat), before - 5_000)

    def test_rebuy_during_a_hand_waits_for_the_next_one(self):
        seat = self.sit(5_000)
        seat.stack, self.table.status = 0, "playing"
        self.table.rebuy(seat.user["id"])
        self.assertEqual((seat.stack, seat.reload), (0, 5_000))  # la mano en juego no lo ve
        with self.assertRaises(GameError):
            self.table.rebuy(seat.user["id"])
        self.assertEqual(self.table.view(seat.user["id"])["players"][0]["no_chips"], False)

    def test_rebuy_with_little_balance(self):
        seat = self.sit(5_000, balance_after=2_000)  # alcanza el mínimo de la mesa (1.000): recompra lo que tiene
        seat.stack = 0
        self.assertEqual(self.table.rebuy(seat.user["id"]), 2_000)
        seat2 = self.sit(5_000, balance_after=500)   # no llega al mínimo: no se cobra nada
        seat2.stack = 0
        with self.assertRaises(GameError):
            self.table.rebuy(seat2.user["id"])
        self.assertEqual((seat2.stack, self.wallet(seat2)), (0, 500))

    def test_auto_reload_tops_up_one_chip_once_per_hand(self):
        seat = self.sit(5_000)
        seat.auto_reload, seat.stack = True, 4_999
        before = self.wallet(seat)
        self.table._auto_reload()
        self.table._auto_reload()  # mismo paso de mano: no repone dos veces
        self.assertEqual((seat.stack, self.wallet(seat)), (5_000, before - 1))
        seat.auto_reload, seat.stack = False, 3_000
        self.table.hand_no += 1
        self.table._auto_reload()
        self.assertEqual(seat.stack, 3_000)  # apagado: nada

    def test_auto_reload_without_enough_balance(self):
        seat = self.sit(5_000, balance_after=300)
        seat.auto_reload, seat.stack = True, 1_000
        self.table._auto_reload()
        self.assertEqual((seat.stack, self.wallet(seat), seat.reload_notice), (1_300, 0, "partial"))
        seat.stack, self.table.hand_no = 0, 1
        self.table._auto_reload()
        self.assertEqual((seat.stack, seat.reload_notice), (0, "none"))
        view = self.table.view(seat.user["id"])["players"][0]
        self.assertTrue(view["no_chips"])
        self.assertEqual(view["rebuy_seconds"], REBUY_SECONDS)  # sin saldo: se ofrece la recompra manual

    def test_other_players_see_the_rebuy_but_not_your_settings(self):
        busted = self.sit(5_000)
        busted.stack, busted.auto_reload, busted.rebuy_until = 0, True, _Clock.t + REBUY_SECONDS
        other = self.sit(5_000)
        self.table.seats[0], self.table.seats[1] = busted, other
        view = self.table.view(other.user["id"])
        self.assertEqual((view["players"][0]["no_chips"], view["players"][0]["rebuy_seconds"]), (True, REBUY_SECONDS))
        self.assertEqual((view["auto_reload"], view["my_seat"]), (False, 1))  # solo ves tu AUTO RELOAD
        with self.assertRaises(GameError):  # nadie recompra por otro: la recompra es la del asiento de quien la pide
            self.table.rebuy(other.user["id"])
        self.assertEqual(busted.stack, 0)

    def test_busted_player_stays_seated(self):
        seat = self.sit(5_000)
        seat.stack = 0
        self.table.mode = "cash"
        self.table._fill_bots = lambda: None  # solo importa quién se queda sentado
        with self.table.cond:
            self.table._between_hands()
        self.assertIs(self.table.seats[0], seat)
        self.assertEqual(self.table.payouts, [])


if __name__ == "__main__":
    unittest.main()
