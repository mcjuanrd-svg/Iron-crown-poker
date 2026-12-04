"""Tiempo de decisión (≤ 10 s, autoritativo en el servidor) y pausas variadas de los bots, con un reloj falso."""
import os
import random
import statistics
import tempfile
import threading
import unittest
from types import SimpleNamespace

from poker_ai.engine import Action
from poker_ai import lobby as LOBBY
from poker_ai.online import db
from poker_ai.online.tables import MAX_TURN_SECONDS, OnlineTable, Registry, Seat, Settings, TurnError, bot_think_time


class FakeClock:
    """Reloj determinista: wait() avanza el tiempo al momento y, si se indica, ejecuta algo «mientras» espera."""

    def __init__(self, during_wait=None):
        self.t, self.waits, self.during_wait = 1000.0, [], during_wait

    def now(self):
        return self.t

    def wait(self, cond, timeout):
        self.waits.append(timeout)
        if self.during_wait and self.during_wait(len(self.waits)):
            return  # llegó algo (acción, salida, cierre): se despierta antes de agotar el tiempo
        self.t += timeout


def obs(to_call=0, street="flop"):
    return SimpleNamespace(to_call=to_call, stack=500, max_raise=None, min_raise=10, street=street, pot=30, board=(),
                           bets=[0] * 6, stacks=[500] * 6, folded=[False] * 6, positions={})


class Base(unittest.TestCase):
    def make_table(self, **settings):
        path = os.path.join(tempfile.mkdtemp(), "online.db")
        db.init(path)
        s = Settings(**{"hand_pause": 0, "max_timeouts": 2, **settings})
        registry = Registry(path, s)
        table = OnlineTable("t1", LOBBY.TABLES[0], s, path, registry)
        table.seats[0] = Seat(user={"id": 1, "username": "ana", "display_name": "Ana"}, stack=500)
        table.seats[1] = Seat(bot_id=registry.lineup(LOBBY.TABLES[0])[0], stack=500)
        table.status, table.hand_no = "playing", 1
        return table


class SettingsTest(unittest.TestCase):
    def test_deadline_is_ten_seconds_or_less(self):
        self.assertLessEqual(Settings().turn_seconds, MAX_TURN_SECONDS)
        Settings(turn_seconds=MAX_TURN_SECONDS)
        for bad in (10.5, 25, 0, -1):
            with self.assertRaises(ValueError):
                Settings(turn_seconds=bad)

    def test_bot_delay_always_below_the_deadline(self):
        lo, hi = Settings().bot_delay
        self.assertLess(hi, Settings().turn_seconds)
        with self.assertRaises(ValueError):
            Settings(turn_seconds=3, bot_delay=(1, 3))
        with self.assertRaises(ValueError):
            Settings(bot_delay=(2, 1))
        self.assertEqual(Settings(bot_delay=0).bot_delay, (0.0, 0.0))  # sin pausa (pruebas)


class BotThinkTimeTest(unittest.TestCase):
    def test_bounded_varied_and_reproducible_with_a_seeded_source(self):
        lo, hi = Settings().bot_delay
        a = [bot_think_time(random.Random(7), lo, hi, obs()) for _ in range(3)]
        self.assertEqual(len(set(a)), 1)  # misma semilla, mismo valor: determinista
        rng = random.Random(7)
        xs = [bot_think_time(rng, lo, hi, obs(to_call=i % 3 * 10), tempo=rng.uniform(0.6, 1.6)) for i in range(500)]
        self.assertTrue(all(lo <= x <= hi < Settings().turn_seconds for x in xs))
        self.assertEqual(len(set(xs)), len(xs))          # nunca dos pausas idénticas
        self.assertGreater(statistics.pstdev(xs), 0.3)    # nada de ritmo mecánico
        self.assertTrue(all(abs(x - y) > 1e-6 for x, y in zip(xs, xs[1:])))

    def test_harder_decisions_take_longer_on_average(self):
        rng = random.Random(3)
        easy = statistics.mean(bot_think_time(rng, 0.8, 3.2, obs()) for _ in range(2000))
        hard = statistics.mean(bot_think_time(rng, 0.8, 3.2, obs(to_call=50)) for _ in range(2000))
        self.assertGreater(hard, easy + 0.1)

    def test_tempo_gives_each_bot_its_own_pace(self):
        rng = random.Random(5)
        fast = statistics.mean(bot_think_time(rng, 0.8, 3.2, obs(), tempo=0.6) for _ in range(2000))
        slow = statistics.mean(bot_think_time(rng, 0.8, 3.2, obs(), tempo=1.6) for _ in range(2000))
        self.assertGreater(slow, fast + 0.1)


class HumanDeadlineTest(Base):
    def test_timeout_acts_for_the_player_after_exactly_the_deadline(self):
        table = self.make_table(turn_seconds=8)
        table.clock = FakeClock()
        self.assertEqual(table._wait_for_human(0, obs()), (Action.CHECK, 0))           # nada que igualar: pasa
        self.assertAlmostEqual(sum(table.clock.waits), 8)
        self.assertEqual(table._wait_for_human(0, obs(to_call=20)), (Action.FOLD, 0))  # con apuesta: se retira
        self.assertEqual(table.seats[0].timeouts, 2)
        self.assertTrue(table.seats[0].leaving)  # cash: dos turnos sin responder, se levanta al acabar la mano
        self.assertIsNone(table.pending)
        with db.connect(table.db_path) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM audit_log WHERE event = 'game.timeout'").fetchone()[0], 2)

    def test_late_duplicate_and_stale_actions_are_rejected(self):
        table = self.make_table()
        seen = {}

        def during(n):
            p = table.pending
            if n == 1:  # reconexión a mitad de turno: mismo action_id y el tiempo que queda, sin reiniciarlo
                table.clock.t += 4
                seen["left"] = table.view(1)["seconds_left"]
                seen["id"] = p["action_id"]
                table.submit(1, p["action_id"], "call")
                with self.assertRaises(TurnError):
                    table.submit(1, p["action_id"], "fold")  # doble clic: la segunda se rechaza
                return True
        table.clock = FakeClock(during)
        self.assertEqual(table._wait_for_human(0, obs(to_call=20)), (Action.CALL, 20))
        self.assertEqual(seen["left"], table.settings.turn_seconds - 4)
        self.assertEqual(table.seats[0].timeouts, 0)
        with self.assertRaises(TurnError):
            table.submit(1, seen["id"], "call")  # el turno ya pasó: acción caducada

        table.clock = FakeClock()
        table._wait_for_human(0, obs())  # este turno se agota
        with self.assertRaises(TurnError):
            table.submit(1, seen["id"] + 1, "check")  # llegar tarde tampoco sirve

    def test_view_reports_deadline_and_total(self):
        table = self.make_table(turn_seconds=6)
        views = []
        table.clock = FakeClock(lambda n: views.append(table.view(1)))
        table._wait_for_human(0, obs())
        self.assertEqual((views[0]["seconds_left"], views[0]["turn_seconds"]), (6, 6))


class BotPauseTest(Base):
    def test_pause_is_sampled_within_range(self):
        table = self.make_table(bot_delay=(1, 3))
        table.rng = random.Random(1)
        table.clock = FakeClock()
        for _ in range(20):
            table._bot_pause(1, obs())
        self.assertEqual(len(table.clock.waits), 20)
        self.assertTrue(all(1 <= w <= 3 for w in table.clock.waits))
        self.assertEqual(len(set(table.clock.waits)), 20)
        self.assertIsNone(table.bot_timer)

    def test_thinking_bot_is_shown_as_acting_without_a_clock(self):
        table = self.make_table()
        views = []
        table.clock = FakeClock(lambda n: views.append(table.view(1)))
        table._bot_pause(1, obs())
        self.assertTrue(views[0]["players"][1]["acting"])
        self.assertIsNone(views[0]["seconds_left"])  # solo las personas tienen tiempo límite
        self.assertIsNone(table.bot_seat)

    def test_no_pause_when_disabled(self):
        table = self.make_table(bot_delay=0)
        table.clock = FakeClock()
        table._bot_pause(1, obs())
        self.assertEqual(table.clock.waits, [])

    def test_pause_is_cancelled_when_state_changes(self):
        changes = {
            "table closes": lambda t: setattr(t, "status", "closed"),
            "new hand": lambda t: setattr(t, "hand_no", t.hand_no + 1),
            "timer cancelled (turn changed)": lambda t: setattr(t, "bot_timer", None),
            "last person leaves": lambda t: setattr(t.seats[0], "leaving", True),
        }
        for name, change in changes.items():
            with self.subTest(name):
                table = self.make_table()
                table.clock = FakeClock(lambda n, t=table, c=change: c(t) or True)
                table._bot_pause(1, obs())
                self.assertEqual(len(table.clock.waits), 1)  # se despierta una vez y no vuelve a esperar

    def test_real_clock_leave_wakes_a_waiting_bot(self):
        table = self.make_table(turn_seconds=10, bot_delay=(9, 9.5))
        done = threading.Event()
        threading.Thread(target=lambda: (table._bot_pause(1, obs()), done.set()), daemon=True).start()
        while table.bot_timer is None:
            pass
        table.request_leave(1)
        self.assertTrue(done.wait(2), "la pausa del bot no se canceló al irse la última persona")

    def test_each_bot_gets_its_own_tempo(self):
        table = self.make_table()
        table.seats[1] = None
        table._fill_bots()
        tempos = [s.tempo for s in table.seats if s and s.is_bot]
        self.assertEqual(len(set(tempos)), len(tempos))
        self.assertTrue(all(0.6 <= x <= 1.6 for x in tempos))


if __name__ == "__main__":
    unittest.main()
