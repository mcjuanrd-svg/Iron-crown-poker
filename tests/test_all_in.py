"""El servidor marca cada all-in confirmado en el historial que reciben los clientes."""
import unittest

from tests.test_decision_timer import Base


def event(seat, action, chips, stack_after):
    stacks = [500] * 6
    stacks[seat] = stack_after
    return {"seat": seat, "street": "preflop", "action": action, "chips": chips, "to_call": 0, "pot": 0,
            "bets": [0] * 6, "stacks": stacks, "folded": [False] * 6, "board": [], "positions": {}}


class AllInFlagTest(Base):
    def test_all_in_only_when_the_player_puts_in_their_last_chips(self):
        table = self.make_table()
        table.status = "between"
        table.events = [
            event(0, "big_blind", 10, 0),    # ciega que deja sin fichas: all-in
            event(1, "call", 400, 100),      # iguala pero le quedan fichas: no
            event(1, "all_in", 100, 0),      # se lo juega todo: sí
            event(0, "check", 0, 0),         # ya estaba all-in y no pone nada: no se repite
            event(1, "raise", 200, 0),       # subida que vacía el stack: sí
        ]
        history = table.view(1)["history"]
        self.assertEqual([h["all_in"] for h in history], [True, False, True, False, True])


if __name__ == "__main__":
    unittest.main()
