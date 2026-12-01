"""A local, turn-by-turn Hold'em table with one human seat and simulated rivals."""
import secrets
import threading
import time

from . import analysis as A
from .engine import Action, Game, seat_positions, shuffled_deck
from .agents import PROFILES_ES
from .bots import DEFAULT_ROSTER, build_bot
from .tournament import RULES as SITGO_RULES, blinds_for_hand, next_button, record_eliminations

BOT_STYLES = {"tight": "Conservador", "loose": "Suelto", "aggressive": "Agresivo", "maniac": "Muy agresivo",
              "passive": "Pasivo", "bluffer": "Farolero", "unpredictable": "Impredecible", "engine": "Cerebro"}


class TableBusy(ValueError):
    pass


def validate_action(obs, action, amount=0):
    """Traduce la acción pedida por una persona a (Action, fichas), o ValueError si no es legal ahora."""
    action = str(action).lower()
    top = obs.stack if obs.max_raise is None else obs.max_raise
    if action == "fold":
        return Action.FOLD, 0
    if action == "check":
        if obs.to_call:
            raise ValueError("Hay una apuesta que debes igualar o retirarte")
        return Action.CHECK, 0
    if action == "call":
        return (Action.CALL, obs.to_call) if obs.to_call else (Action.CHECK, 0)
    if action == "all_in":
        return Action.ALL_IN, obs.stack
    if action == "raise":
        if obs.min_raise <= obs.to_call or top <= obs.to_call:
            raise ValueError("No puedes subir en esta situación")
        try:
            chips = int(amount)
        except (TypeError, ValueError):
            raise ValueError("Indica cuántas fichas quieres poner")
        if not obs.min_raise <= chips <= top:
            limit = " (límite del bote)" if top < obs.stack else ""
            raise ValueError(f"La subida debe estar entre {obs.min_raise} y {top} fichas{limit}")
        return Action.RAISE, chips
    raise ValueError("Acción desconocida")


def legal_actions(obs):
    legal = ["fold", "call" if obs.to_call else "check", "all_in"]
    top = obs.stack if obs.max_raise is None else obs.max_raise
    if obs.min_raise > obs.to_call and top > obs.to_call:
        legal.append("raise")
    return legal


class _HumanSeat:
    def __init__(self, table):
        self.table = table
        self.name = "Tú"

    def act(self, obs):
        table = self.table
        with table.condition:
            table.pending = obs
            table.reply = None
            table.status = "waiting"
            table.condition.notify_all()
            while table.reply is None:
                table.condition.wait()
            answer = table.reply
            table.reply = None
            table.pending = None
            table.status = "playing"
            return answer


class _Paced:
    """Bot con una pausa antes de actuar, para que la mano se pueda seguir en pantalla."""

    def __init__(self, agent, delay):
        self.agent, self.delay = agent, delay

    def act(self, obs):
        time.sleep(self.delay)
        return self.agent.act(obs)

    def end_hand(self, result, seat):
        self.agent.end_hand(result, seat)


def _make_bot(profile, rng, variant="holdem"):
    """Bot de la mesa local: sale del mismo catálogo que los de la sala online."""
    return build_bot(PROFILES_ES.get(profile, profile), DEFAULT_ROSTER, variant, rng)


class InteractiveTable:
    """One persistent local table; the engine thread pauses whenever seat 0 must act."""

    def __init__(self, players, stack, profiles, small_blind=5, big_blind=10, table_id=None, bot_delay=0.0,
                 variant="holdem", mode="cash"):
        if mode not in ("cash", "sitgo"):
            raise ValueError(f"Modo desconocido: {mode}")
        self.mode = mode
        self.places = {}  # Sit & Go: {asiento: puesto final}
        self.players = players
        self.stacks = [stack] * players
        self.initial_stack = stack
        self.profiles = list(profiles)
        self.table_id = table_id
        self.blinds = (small_blind, big_blind)
        self.names = ["Tú"] + [f"Bot {i + 1}" for i in range(len(profiles))]
        self.rng = secrets.SystemRandom()  # mesa real: barajado no predecible
        self.base_blinds = (small_blind, big_blind)
        self.game = Game(stack=stack, small_blind=small_blind, big_blind=big_blind, variant=variant)
        self.button = 0
        self.hand_number = 0
        self.status = "finished"
        self.condition = threading.Condition()
        self.pending = None
        self.reply = None
        self.events = []
        self.result = None
        self.hand_hole = []
        self.last_state = None
        bots = [_make_bot(p, self.rng, variant) for p in profiles]
        self.agents = [_HumanSeat(self)] + ([_Paced(b, bot_delay) for b in bots] if bot_delay else bots)

    def start_hand(self):
        with self.condition:
            if self.status in ("playing", "waiting"):
                raise TableBusy("La mano actual sigue en juego")
            if self.mode == "sitgo":
                if self.tournament_over():
                    raise TableBusy("El Sit & Go ha terminado")
                sb, bb = blinds_for_hand(self.hand_number, *self.base_blinds, SITGO_RULES["double_every"])
                self.blinds = (self.game.sb, self.game.bb) = (sb, bb)
                if self.hand_number == 0:
                    self.button = self.rng.randrange(self.players)  # sorteo del primer botón
                else:
                    self.button = next_button(self.stacks, self.button)
            else:
                if self.stacks[0] <= 0:
                    raise TableBusy("Te quedaste sin fichas: levántate y vuelve a entrar con un nuevo buy-in")
                # mesa cash: un bot sin fichas suficientes recompra hasta el stack inicial
                self.stacks = [s if i == 0 or s >= self.blinds[1] else self.initial_stack
                               for i, s in enumerate(self.stacks)]
                if self.hand_number:
                    self.button = (self.button + 1) % self.players
            self.hand_start = list(self.stacks)
            self.hand_number += 1
            self.events, self.result = [], None
            self.pending, self.reply, self.last_state = None, None, None
            self.error = None
            self.status = "playing"
            deck = shuffled_deck(self.rng)
            # el motor reparte en orden de asiento a los que tienen fichas: el asiento 0 recibe las primeras
            self.hand_hole = [deck[0:self.game.hole_count] if self.stacks[0] > 0 else []]
        threading.Thread(target=self._run, args=(deck,), daemon=True).start()
        return self.state()

    def _run(self, deck):
        try:
            result = self.game.play(self.agents, deck, button=self.button, rng=self.rng,
                                    stacks=self.stacks, on_action=self._on_action)
            with self.condition:
                self.stacks = [s + n for s, n in zip(self.stacks, result.net)]
                if self.mode == "sitgo":
                    record_eliminations(self.places, self.hand_start, self.stacks)
                self.result = result
                self.status = "finished"
                self.pending = None
                self.last_state = self.events[-1] if self.events else None
                self.condition.notify_all()
        except Exception as exc:
            with self.condition:
                self.status, self.error = "error", str(exc)
                self.pending = None
                self.condition.notify_all()

    def _on_action(self, event):
        with self.condition:
            self.events.append(event)
            self.last_state = event
            self.condition.notify_all()

    def act(self, action, amount=0):
        with self.condition:
            obs = self.pending
            if self.status != "waiting" or obs is None or self.reply is not None:
                raise TableBusy("Ahora no te toca actuar")
            answer = validate_action(obs, action, amount)
            self.reply = answer
            self.condition.notify_all()
        return self.state()

    @staticmethod
    def _max_raise(obs):
        return obs.stack if obs.max_raise is None else obs.max_raise

    def tournament_over(self):
        alive = sum(1 for s in self.stacks if s > 0)
        return self.mode == "sitgo" and (alive <= 1 or self.stacks[0] <= 0)

    def _tournament_state(self):
        if self.mode != "sitgo":
            return None
        rules = SITGO_RULES
        hand = max(self.hand_number - 1, 0)  # mano en curso (o la última jugada)
        to_next = rules["double_every"] - hand % rules["double_every"]
        over = self.tournament_over()
        winner = next((i for i, p in self.places.items() if p == 1), None)
        return {"level": hand // rules["double_every"] + 1, "blinds": list(self.blinds),
                "next_blinds": list(blinds_for_hand(hand + to_next, *self.base_blinds, rules["double_every"])),
                "hands_to_next_level": to_next, "places": self.places, "finished": over,
                "hero_place": self.places.get(0), "winner": winner}

    def state(self):
        with self.condition:
            obs = self.pending
            event = self.last_state
            board = list(obs.board) if obs else (list(event["board"]) if event else [])
            bets = event["bets"] if event else [0] * self.players
            stacks = event["stacks"] if event else self.stacks
            base_stacks = getattr(self, "hand_start", self.stacks)
            folded = event["folded"] if event else [s == 0 for s in base_stacks]
            positions = event["positions"] if event else seat_positions(base_stacks, self.button)[1]
            legal = legal_actions(obs) if obs else []
            result = None
            if self.result:
                shown_board = self.result.board if self.result.showdown else board
                result = {"net": self.result.net, "showdown": self.result.showdown,
                          "board": [A.card_str(c) for c in shown_board],
                          "holes": [[A.card_str(c) for c in h] for h in self.result.holes] if self.result.showdown
                                   else [[A.card_str(c) for c in self.hand_hole[0]]] + [None] * (self.players - 1),
                          "log": [{"seat": s, "street": st, "action": a.value, "chips": c, "to_call": tc}
                                  for s, st, a, c, tc in self.result.log]}
                board = list(shown_board)
            pot = obs.pot if obs else (event["pot"] if event else 0)
            if self.status == "finished":
                stacks = self.stacks
            return {"started": True, "table_id": self.table_id, "blinds": list(self.blinds),
                    "variant": self.game.variant, "hole_cards": self.game.hole_count, "mode": self.mode,
                    "pot_limit": self.game.pot_limit, "tournament": self._tournament_state(),
                    "hand_number": self.hand_number, "status": self.status,
                    "error": getattr(self, "error", None), "button": self.button, "players": [
                        {"seat": i, "name": self.names[i], "position": positions[i], "stack": stacks[i],
                         "bet": bets[i], "folded": folded[i], "hero": i == 0, "bot": i != 0,
                         "out": self.mode == "sitgo" and base_stacks[i] == 0,
                         "style": BOT_STYLES.get(self.profiles[i - 1], self.profiles[i - 1]) if i else None,
                         "hole": ([A.card_str(c) for c in self.result.holes[i]] if self.result and self.result.showdown
                                  else [A.card_str(c) for c in self.hand_hole[0]] if i == 0 and self.hand_hole[0]
                                  else None)}
                        for i in range(self.players)],
                    "board": [A.card_str(c) for c in board], "pot": pot,
                    "to_call": obs.to_call if obs else 0,
                    "min_raise": obs.min_raise if obs else 0,
                    "max_raise": self._max_raise(obs) if obs else 0,
                    "hero_stack": obs.stack if obs else self.stacks[0],
                    "legal": legal, "your_turn": bool(obs),
                    "action_pending": bool(obs and self.reply is not None),
                    "history": [{"seat": e["seat"], "name": self.names[e["seat"]],
                                 "position": e["positions"][e["seat"]], "street": e["street"],
                                 "action": e["action"], "chips": e["chips"]} for e in self.events],
                    "result": result,
                    "can_next": self.status == "finished" and self.stacks[0] > 0 and not self.tournament_over()}


class TableManager:
    def __init__(self):
        self.lock = threading.Lock()
        self.table = None

    def start(self, players, stack, profiles, **options):
        with self.lock:
            if self.table and self.table.status in ("playing", "waiting"):
                raise TableBusy("Termina la mano actual antes de abrir otra mesa")
            self.table = InteractiveTable(players, stack, profiles, **options)
        return self.table.start_hand()

    def leave(self):
        with self.lock:
            if self.table and self.table.status in ("playing", "waiting"):
                raise TableBusy("Termina la mano actual antes de levantarte")
            self.table = None
        return {"started": False}

    def state(self):
        with self.lock:
            return self.table.state() if self.table else {"started": False}

    def act(self, action, amount=0):
        with self.lock:
            if not self.table:
                raise TableBusy("Primero inicia una mesa")
            table = self.table
        return table.act(action, amount)

    def next_hand(self):
        with self.lock:
            if not self.table:
                raise TableBusy("Primero inicia una mesa")
            table = self.table
        return table.start_hand()
