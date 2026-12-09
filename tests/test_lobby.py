"""Lobby de Iron Crown Poker y mesas del lobby: catálogo, entrar, jugar, levantarse e información oculta."""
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
        self.assertEqual({t["variant"] for t in L.TABLES if t["category"] == "omaha"}, {"omaha", "omaha5"})
        self.assertEqual({(t["variant"], t["mode"]) for t in L.TABLES if t["category"] == "sitgo"}, {("holdem", "sitgo")})
        # el Cerebro solo juega Hold'em: ninguna mesa de Omaha lo usa
        self.assertTrue(all("engine" not in L.bot_profiles(t) for t in L.TABLES if t["variant"].startswith("omaha")))
        self.assertEqual(L.validate_join("sitgo-1", 500)["starting_stack"], 500)
        with self.assertRaises(ValueError):
            L.validate_join("sitgo-1", 400)  # la inscripción es fija

    def test_sit_and_go_definition(self):
        for t in (t for t in L.TABLES if t["category"] == "sitgo"):
            fee = t["min_buy_in"]
            self.assertEqual((t["seats"], t["starting_stack"], t["prize_min"], t["prize_max"]), (3, 500, 2 * fee, 5 * fee))

    def test_sit_and_go_prize_draw(self):
        """75 % 2×; el resto 3×, 4× o 5× a partes iguales; nunca otra cosa."""
        from poker_ai.tournament import draw_prize_multiplier

        class Fijo:  # random() y choice() controlados para probar los bordes
            def __init__(self, r): self.r = r
            def random(self): return self.r
            def choice(self, xs): return xs[-1]
        self.assertEqual(draw_prize_multiplier(Fijo(0.0)), 2)
        self.assertEqual(draw_prize_multiplier(Fijo(0.7499)), 2)
        self.assertEqual(draw_prize_multiplier(Fijo(0.75)), 5)
        import collections, random
        rng = random.Random(7)
        n = 40_000
        cuenta = collections.Counter(draw_prize_multiplier(rng) for _ in range(n))
        self.assertEqual(set(cuenta), {2, 3, 4, 5})
        self.assertAlmostEqual(cuenta[2] / n, .75, delta=.01)
        for m in (3, 4, 5):
            self.assertAlmostEqual(cuenta[m] / n, .25 / 3, delta=.01)

    def test_occupancy_is_real_not_invented(self):
        empty = L.catalog()
        self.assertTrue(all(t["occupied"] == 0 and t["open"] == t["seats"] for t in empty["tables"]))
        seated = L.catalog({"table_id": "cash-2", "status": "waiting"})
        t = next(x for x in seated["tables"] if x["id"] == "cash-2")
        self.assertEqual((t["humans"], t["bots"], t["open"], t["you_are_seated"]), (1, 5, 0, True))

    def test_buy_in_limits_and_levels(self):
        with self.assertRaises(ValueError):
            L.validate_join("cash-1", 100)  # mínimo 1.000
        with self.assertRaises(KeyError):
            L.validate_join("nada", 500)
        self.assertEqual(set(L.bot_profiles(L.TABLE_BY_ID["cash-1"])), {"passive", "loose"})
        self.assertEqual(L.bot_profiles(L.TABLE_BY_ID["cash-4"]), ["engine"] * 5)


    def test_six_cash_tables_exact_data(self):
        cash = [(t["name"], t["small_blind"], t["big_blind"], t["min_buy_in"], t["max_buy_in"], t["min_player_level"])
                for t in L.TABLES if t["category"] == "cash"]
        self.assertEqual(cash, [("Mesa del León Valiente", 100, 200, 1_000, 10_000, 1),
                                ("La Torre Real", 500, 1_000, 10_000, 100_000, 3),
                                ("El Dragón Esmeralda", 2_500, 5_000, 40_000, 300_000, 8),
                                ("Torre del Mago", 5_000, 10_000, 100_000, 1_000_000, 15),
                                ("El Salón del Rey", 25_000, 50_000, 500_000, 5_000_000, 25),
                                ("El Castillo Fantasma", 125_000, 250_000, 1_000_000, 20_000_000, 40)])
        self.assertTrue(all(t["variant"] == "holdem" for t in L.TABLES if t["category"] == "cash"))  # No-Limit Hold'em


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
