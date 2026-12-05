import unittest

from poker_ai import analysis as A
from poker_ai.engine import HandResult
from poker_ai.online.tables import Settings, hand_moments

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


if __name__ == "__main__":
    unittest.main()
