import unittest

from poker_ai import analysis as A
from poker_ai.engine import HandResult
from poker_ai.online.tables import Settings, hand_moments, hand_summary

C = A.parse_cards


def result(net, pot, holes, board="2c 7d 9h Js Kd", folded=None, showdown=True):
    return HandResult(net=net, ev_net=net, board=C(board), holes=[C(h) if h else [] for h in holes],
                      pots=[(pot, [0, 1, 2], [0])], folded=folded or [False] * len(net), showdown=showdown)


class HandMomentsTest(unittest.TestCase):
    S = Settings(bot_delay=(0, 0))

    def test_small_pot_weak_hand_is_ordinary(self):
        r = result([4, -2, -2], 6, ["As 3c", "4h 5h", "6d 8s"])
        self.assertEqual(hand_moments(r, [100, 100, 100], 2, False, self.S), [None, None, None])

    def test_large_pot_makes_big_win_and_big_losses(self):
        r = result([60, -30, -30], 60, ["As 3c", "4h 5h", "6d 8s"])  # 60 ≥ 25 × 2
        self.assertEqual(hand_moments(r, [200, 200, 200], 2, False, self.S), ["big_win", "big_loss", "big_loss"])

    def test_folded_loser_does_not_react(self):
        r = result([60, -30, -30], 60, ["As 3c", "4h 5h", None], folded=[False, False, True])
        self.assertEqual(hand_moments(r, [200, 200, 200], 2, False, self.S)[2], None)

    def test_strong_showdown_hand_is_big_even_in_small_pot(self):
        r = result([6, -6, 0], 12, ["Qc Th", "4h 5h", None], folded=[False, False, True])  # escalera 9-K
        self.assertEqual(hand_moments(r, [100, 100, 100], 2, False, self.S)[0], "big_win")

    def test_losing_half_the_stack_is_big_loss(self):
        r = result([10, -10, 0], 20, ["As 3c", "4h 5h", None], folded=[False, False, True])
        self.assertEqual(hand_moments(r, [100, 18, 100], 2, False, self.S)[1], "big_loss")

    def test_threshold_is_configurable(self):
        r = result([60, -30, -30], 60, ["As 3c", "4h 5h", "6d 8s"])
        self.assertEqual(hand_moments(r, [200] * 3, 2, False, Settings(bot_delay=(0, 0), big_pot_bb=100))[0], None)

    def test_omaha_uses_omaha_ranking(self):
        # color en el board con un solo corazón propio: en Omaha no es color (hacen falta dos)
        r = result([6, -6, 0], 12, ["Ah Kc Qd 2s", "3c 4d 5s 6c", None], board="2h 7h 9h Jh 4s",
                   folded=[False, False, True])
        self.assertEqual(hand_moments(r, [100] * 3, 2, True, self.S)[0], None)
        self.assertEqual(hand_moments(r, [100] * 3, 2, False, self.S)[0], "big_win")



class HandSummaryTest(unittest.TestCase):
    def test_uncontested_has_no_invented_hand(self):
        r = result([15, -10, -5], 15, ["As 3c", None, None], folded=[False, True, True], showdown=False)
        r.payout = {0: 15}
        s = hand_summary(r, False)
        self.assertTrue(s["uncontested"])
        self.assertEqual(s["winners"], [{"seat": 0, "amount": 15, "hand": None, "rank": None, "cards": []}])

    def test_two_pair_winner_names_the_five_cards(self):
        r = result([40, -40, 0], 80, ["Kc Qh", "4h 5h", None], board="Kd Qs 7c 2h 3s", folded=[False, False, True])
        r.payout = {0: 80}
        w = hand_summary(r, False)["winners"][0]
        self.assertEqual((w["hand"], w["rank"][:2]), ("two_pair", [13, 12]))
        self.assertEqual(sorted(w["cards"]), sorted(["K♣", "Q♥", "K♦", "Q♠", "7♣"]))

    def test_split_pot_lists_every_winner_and_share(self):
        r = result([0, 0, -20], 40, ["As 3c", "Ad 4c", "2c 2d"], board="Kd Ks Kc Kh Qs")
        r.payout = {0: 20, 1: 20}
        s = hand_summary(r, False)
        self.assertEqual([(w["seat"], w["amount"], w["hand"]) for w in s["winners"]], [(0, 20, "quads"), (1, 20, "quads")])
        self.assertEqual(s["pot"], 40)

    def test_royal_flush_is_named(self):
        r = result([10, -10, 0], 20, ["Ah Kh", "2c 3d", None], board="Qh Jh Th 2s 3s", folded=[False, False, True])
        r.payout = {0: 20}
        self.assertEqual(hand_summary(r, False)["winners"][0]["hand"], "royal_flush")


if __name__ == "__main__":
    unittest.main()
