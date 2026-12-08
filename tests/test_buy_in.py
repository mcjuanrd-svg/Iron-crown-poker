# El formulario de entrada acepta el buy-in máximo de cada mesa (el Castillo Fantasma llega a 20.000.000).
import unittest

from pydantic import ValidationError

from poker_ai.lobby import TABLES
from poker_ai.online.app import ActionIn, JoinIn


class BuyInTest(unittest.TestCase):
    def test_every_table_max_buy_in_passes_the_form(self):
        for t in TABLES:
            self.assertEqual(JoinIn(buy_in=t["max_buy_in"]).buy_in, t["max_buy_in"], t["id"])
        with self.assertRaises(ValidationError):
            JoinIn(buy_in=max(t["max_buy_in"] for t in TABLES) + 1)

    def test_all_in_with_a_big_stack_is_not_rejected_by_the_form(self):
        self.assertEqual(ActionIn(type="action", action_id=1, action="raise", amount=120_000_000).amount, 120_000_000)


if __name__ == "__main__":
    unittest.main()
