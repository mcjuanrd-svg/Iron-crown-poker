"""Lobby de Reyes Poker y mesas del lobby: catálogo, entrar, jugar, levantarse e información oculta."""
import unittest

from poker_ai import lobby as L
from poker_ai.interactive import InteractiveTable


class CatalogTest(unittest.TestCase):
    def test_exactly_three_categories(self):
        cat = L.catalog()
        self.assertEqual([c["kind"] for c in cat["categories"]], ["Cash", "Omaha", "Sit & Go"])
        self.assertEqual({t["category"] for t in cat["tables"]}, {"cash", "omaha", "sitgo"})

    def test_all_formats_are_joinable_with_the_right_rules(self):
        self.assertTrue(all(t["playable"] for t in L.TABLES))
        self.assertEqual({t["variant"] for t in L.TABLES if t["category"] == "omaha"}, {"omaha"})
        self.assertEqual({(t["variant"], t["mode"]) for t in L.TABLES if t["category"] == "sitgo"}, {("holdem", "sitgo")})
        # el Cerebro solo juega Hold'em: ninguna mesa de Omaha lo usa
        self.assertTrue(all("engine" not in L.bot_profiles(t) for t in L.TABLES if t["variant"] == "omaha"))
        self.assertEqual(L.validate_join("sitgo-1", 500)["starting_stack"], 500)
        with self.assertRaises(ValueError):
            L.validate_join("sitgo-1", 400)  # la inscripción es fija

    def test_sit_and_go_definition(self):
        for t in (t for t in L.TABLES if t["category"] == "sitgo"):
            self.assertEqual((t["seats"], t["starting_stack"], t["prize"]), (3, 500, 3 * t["min_buy_in"]))

    def test_occupancy_is_real_not_invented(self):
        empty = L.catalog()
        self.assertTrue(all(t["occupied"] == 0 and t["open"] == t["seats"] for t in empty["tables"]))
        seated = L.catalog({"table_id": "cash-2", "status": "waiting"})
        t = next(x for x in seated["tables"] if x["id"] == "cash-2")
        self.assertEqual((t["humans"], t["bots"], t["open"], t["you_are_seated"]), (1, 5, 0, True))

    def test_buy_in_limits_and_levels(self):
        with self.assertRaises(ValueError):
            L.validate_join("cash-1", 100)  # mínimo 200
        with self.assertRaises(KeyError):
            L.validate_join("nada", 500)
        self.assertEqual(set(L.bot_profiles(L.TABLE_BY_ID["cash-1"])), {"passive", "loose"})
        self.assertEqual(L.bot_profiles(L.TABLE_BY_ID["cash-4"]), ["engine"] * 5)


class InteractiveTableTest(unittest.TestCase):
    def test_bots_rebuy_but_hero_must_not(self):
        t = InteractiveTable(3, 300, ["passive", "loose"], small_blind=5, big_blind=10)
        t.stacks = [300, 0, 4]   # dos bots sin fichas suficientes
        t.status = "finished"
        t.start_hand()
        self.assertEqual(t.stacks[1:], [300, 300])
        self.assertEqual(t.state()["blinds"], [5, 10])


if __name__ == "__main__":
    unittest.main()
