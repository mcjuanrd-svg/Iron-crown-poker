"""Mesas online con estado autoritativo en el servidor.

El servidor tiene la baraja, las cartas, los stacks, el bote, el orden de turno, las acciones legales y el
resultado. Un cliente solo puede pedir una acción cuando es su turno, citando el action_id vigente; el servidor
la valida con las mismas reglas que el motor. Cada persona recibe solo sus cartas (las ajenas, en el showdown).

Cada mesa juega en su propio hilo con el motor existente (Game.play); las personas esperan su turno con un
tiempo límite y, si no responden, el servidor pasa o se retira por ellas.
"""
import itertools
import json
import secrets
import threading
import time
import zlib
from dataclasses import dataclass

from .. import analysis as A
from .. import lobby as LOBBY
from ..engine import VARIANTS, Game, deal, format_history, seat_positions, shuffled_deck
from .. import bots as BOTS
from ..interactive import legal_actions, validate_action
from ..simulator import replay_json
from ..tournament import RULES as SITGO_RULES, blinds_for_hand, draw_prize_multiplier, next_button, record_eliminations
from . import audit, db, ledger, moderation, profile, strategies
from .ledger import InsufficientChips


class GameError(ValueError):
    """Petición no válida (400)."""


class TurnError(GameError):
    """Acción fuera de turno, duplicada o caducada (409)."""


MAX_TURN_SECONDS = 14.0  # tope del tiempo de decisión de cada turno
# Nombre del bot de cada asiento: la lista empieza en un punto fijo por mesa (así salen todos los nombres en alguna
# mesa) y sigue por asiento; las mesas tienen como mucho 6 asientos, así que en una mesa no se repiten. Deben coincidir con el campo nombre de PERSONAJES en web/static/sala/personajes.js (lo comprueba un test).
BOT_NAMES = ["Marie", "Riccardo", "Christian", "James", "Jon", "Raymer", "Joseph"]


def bot_name(table_id, seat):
    return BOT_NAMES[(zlib.crc32(table_id.encode()) + seat) % len(BOT_NAMES)]


@dataclass
class Settings:
    turn_seconds: float = 14.0      # tiempo para actuar (como mucho MAX_TURN_SECONDS)
    bot_delay: tuple = (1.0, 4.0)   # pausa de los bots (mín, máx) en segundos; 0 = sin pausa (pruebas)
    hand_pause: float = 5.6         # pausa entre manos para ver el resultado (≥ 5 s; un 25 % más que los 4,5 s de antes); «Siguiente mano» la acorta
    sitgo_fill_seconds: float = 20  # espera de otros jugadores antes de completar el Sit & Go con bots
    max_timeouts: int = 5           # manos seguidas sin responder antes de levantar a la persona (cash)
    one_connection_per_table: bool = True  # anticolusión: dos cuentas de la misma conexión, nunca en la misma mesa
    # reacciones grandes de los personajes (solo decorado; no cambian el juego)
    big_pot_bb: float = 25.0        # bote grande: al menos tantas ciegas grandes
    strong_hand_category: int = 4   # mano fuerte en el showdown: de escalera (CATEGORY_NAMES[4]) para arriba
    big_loss_share: float = 0.5     # derrota grande también si se pierde esta parte de las fichas con que se empezó

    def __post_init__(self):
        if not 0 < self.turn_seconds <= MAX_TURN_SECONDS:
            raise ValueError(f"turn_seconds debe estar entre 0 y {MAX_TURN_SECONDS:g} s")
        lo, hi = self.bot_delay if self.bot_delay else (0.0, 0.0)
        if not 0 <= lo <= hi < self.turn_seconds:  # un bot siempre decide antes de que acabaría el tiempo
            raise ValueError("bot_delay debe ser (mín, máx) con 0 ≤ mín ≤ máx < turn_seconds")
        self.bot_delay = (float(lo), float(hi))


def hand_moments(res, hand_start, big_blind, omaha, settings):
    """Por asiento: "big_win", "big_loss" o None, a partir del resultado real de la mano.
    big_win: ganó fichas con un bote grande o con mano fuerte en el showdown.
    big_loss: perdió (sin retirarse) un bote grande, buena parte de sus fichas o con mano fuerte en el showdown."""
    pot = sum(chips for chips, _eligible, _winners in res.pots)
    big_pot = pot >= settings.big_pot_bb * big_blind
    rank = A.omaha_rank if omaha else (lambda hole, board: A.hand_rank(list(hole) + list(board)))
    out = []
    for i, net in enumerate(res.net):
        live = i < len(res.folded) and not res.folded[i]
        strong = (res.showdown and live and bool(res.holes[i]) and len(res.board) == 5
                  and rank(res.holes[i], res.board)[0] >= settings.strong_hand_category)
        if net > 0 and (big_pot or strong):
            out.append("big_win")
        elif net < 0 and live and (big_pot or strong or -net >= settings.big_loss_share * max(hand_start[i], 1)):
            out.append("big_loss")
        else:
            out.append(None)
    return out


REBUY_SECONDS = 4.0  # cash: tiempo con el aviso de recompra al quedarte sin fichas; después sigues sentado, inactivo
GIFT_TTL, GIFT_KEEP = 12.0, 12  # s que un regalo sigue en la vista (para animar su llegada); regalos guardados por mesa
GIFT_HANDS = 3                  # manos seguidas que el regalo se queda delante del avatar de quien lo recibe
HAND_KEYS = ["high_card", "pair", "two_pair", "trips", "straight", "flush", "full_house", "quads", "straight_flush"]


def best_five(hole, board, omaha):
    """Las 5 cartas que forman la mejor jugada (y su rango), con las reglas de cada variante."""
    if omaha:
        combos = (h + b for h in itertools.combinations(hole, 2) for b in itertools.combinations(board, 3))
    else:
        combos = itertools.combinations(list(hole) + list(board), 5)
    return max(((A.hand_rank(list(c)), c) for c in combos), key=lambda x: x[0])


def hand_summary(res, omaha):
    """Resultado para la pantalla: quién cobra, cuánto y con qué jugada (solo si hubo showdown).
    Sin showdown (todos los demás se retiraron) no se inventa jugada: se cobra el bote sin disputa."""
    winners = []
    for seat, amount in sorted(res.payout.items(), key=lambda x: (-x[1], x[0])):
        if amount <= 0:
            continue
        w = {"seat": seat, "amount": amount, "hand": None, "rank": None, "cards": []}
        if res.showdown and res.holes[seat] and len(res.board) == 5:
            rank, cards = best_five(res.holes[seat], res.board, omaha)
            key = HAND_KEYS[rank[0]]
            w.update(hand="royal_flush" if key == "straight_flush" and rank[1] == 14 else key,
                     rank=list(rank[1:]), cards=[A.card_str(c) for c in cards])
        winners.append(w)
    return {"uncontested": not res.showdown, "pot": sum(res.payout.values()), "winners": winners}


class Clock:
    """Reloj real. Las pruebas ponen uno falso (now/wait) para que los tiempos sean deterministas."""

    now = staticmethod(time.monotonic)

    @staticmethod
    def wait(cond, timeout):
        cond.wait(timeout)


def bot_think_time(rng, lo, hi, obs, tempo=1.0):
    """Pausa de un bot antes de actuar, muestreada de nuevo en cada decisión dentro de [lo, hi].

    Triangular con la moda cerca de lo cuando la decisión es fácil (nada que igualar) y más arriba ante una
    apuesta o en el river; tempo (propio de cada bot) desplaza la moda: unos son más rápidos que otros."""
    hard = obs.to_call > 0 or obs.street == "river"
    mode = lo + (hi - lo) * min(0.9, (0.45 if hard else 0.2) * tempo)
    return rng.triangular(lo, hi, mode)


class _Empty:
    """Asiento vacío o eliminado: el motor nunca le da el turno (stack 0)."""

    def act(self, obs):
        raise RuntimeError("Un asiento vacío no puede actuar")

    def end_hand(self, result, seat):
        pass


class Seat:
    def __init__(self, user=None, bot_id=None, agent=None, stack=0, session_id=None, entry_id=None):
        self.user, self.bot_id, self.agent, self.stack = user, bot_id, agent, stack
        self.session_id, self.entry_id = session_id, entry_id
        self.buy_in = stack          # cash: el buy-in con el que entró; recompra y AUTO RELOAD vuelven a él
        self.reload = 0              # fichas recompradas durante una mano: se suman al terminarla, nunca a la mano en juego
        self.rebuys = 0              # recompras de esta sesión (clave de idempotencia del cargo)
        self.rebuy_until = 0.0       # fin del aviso de recompra (reloj de la mesa)
        self.auto_reload = False
        self.reload_notice = None    # AUTO RELOAD sin saldo suficiente: "partial" o "none" (aviso en la mesa)
        self.leaving = False
        self.timeouts = 0         # manos seguidas en las que se le acabó el tiempo (inactividad)
        self.timeout_hand = None  # última mano contada: dos tiempos agotados en la misma mano cuentan una vez
        self.inactive = False     # se levanta por inactividad (no porque lo pidiera)
        self.tempo = 1.0  # ritmo propio de un bot (ver bot_think_time)

    @property
    def is_bot(self):
        return self.user is None


class _Logged:
    """Envuelve un bot y anota cada decisión con la explicación que da su propio agente."""

    def __init__(self, table, seat_no, bot_id, agent):
        self.table, self.seat_no, self.bot_id, self.agent = table, seat_no, bot_id, agent

    def act(self, obs):
        self.table._bot_pause(self.seat_no, obs)
        choice = self.agent.act(obs)
        self.table.decisions.append({"seat": self.seat_no, "bot_id": self.bot_id, "street": obs.street,
                                     "to_call": obs.to_call, "pot": obs.pot,
                                     "info": dict(getattr(self.agent, "last", None) or {})})
        return choice

    def end_hand(self, result, seat):
        self.agent.end_hand(result, seat)


class _Human:
    real_fold = True  # el botón Retirarse siempre retira la mano, aunque se pudiera pasar

    def __init__(self, table, seat_no):
        self.table, self.seat_no = table, seat_no

    def act(self, obs):
        return self.table._wait_for_human(self.seat_no, obs)

    def end_hand(self, result, seat):
        pass


class OnlineTable:
    def __init__(self, table_id, catalog, settings, db_path, registry):
        self.id, self.catalog, self.settings, self.db_path, self.registry = table_id, catalog, settings, db_path, registry
        self.mode, self.variant = catalog["mode"], catalog["variant"]
        self.hole_count, limit = VARIANTS[self.variant]  # PLO4 = 4 cartas, PLO5 = 5: lo fija la mesa, no el cliente
        self.omaha, self.pot_limit = self.variant.startswith("omaha"), limit == "pot_limit"
        self.n = catalog["seats"]
        self.seats = [None] * self.n
        self.cond = threading.Condition(threading.RLock())
        self.rng = secrets.SystemRandom()
        self.base_blinds = (catalog["small_blind"], catalog["big_blind"])
        self.blinds = self.base_blinds
        self.button = self.rng.randrange(self.n)
        # Sit & Go: el premio se sortea una sola vez aquí, al crear el torneo; igual para todos y fijo hasta el final
        self.prize_multiplier = draw_prize_multiplier(self.rng) if self.mode == "sitgo" else None
        self.prize = self.prize_multiplier * catalog["min_buy_in"] if self.mode == "sitgo" else None
        self.hand_no = 0
        self.status = "waiting"          # waiting | playing | between | finished | closed
        self.pending, self.reply, self.action_seq = None, None, 0
        self.clock = Clock()
        self.bot_timer = None             # pausa de bot en curso; None = cancelada o sin pausa
        self.bot_seat = None              # asiento del bot que está «pensando», para mostrar a quién le toca
        self.events, self.result, self.holes, self.hand_start = [], None, {}, [0] * self.n
        self.next_votes = set()  # quienes pulsaron «Siguiente mano» en esta pausa
        self.join_queue = []             # personas que se sientan al acabar la mano en curso
        self.places = {}
        self.thread = None
        self.fill_timer = None
        # Orden de cerrojos: registry.lock y después table.cond, nunca al revés. Por eso las devoluciones de fichas
        # (que toman registry.lock) se apuntan aquí con cond tomado y se pagan al soltarlo, en _pay_out.
        self.payouts = []
        self.chat = []                    # últimos mensajes del chat de la mesa (el historial completo está en la base)
        self.gifts = []                   # últimos regalos (solo visuales; se animan al llegar y caducan enseguida)
        # regalo que se queda delante de cada asiento (uno por asiento: el nuevo sustituye al anterior) y manos
        # terminadas en la mesa, con las que se cuenta su duración: caduca al acabar la tercera mano
        self.gift_shown, self.hands_done = {}, 0

    def _hand_done(self):
        """Una mano más terminada (con cond tomado): cuenta para la duración de los regalos fijos y quita los caducados."""
        self.hands_done += 1
        self.gift_shown = {k: g for k, g in self.gift_shown.items() if g["ends"] > self.hands_done}

    # ------------------------------------------------------------ consultas
    def shares_connection(self, user):
        """Anticolusión: ¿hay ya en la mesa otra cuenta desde la misma conexión?"""
        h = user.get("ip_hash")
        if not self.settings.one_connection_per_table:
            return False
        people = [s.user for s in self.seats if s and s.user] + [s.user for s in self.join_queue]
        return bool(h) and any(u.get("ip_hash") == h and u["id"] != user["id"] for u in people)

    def humans(self):
        return [s for s in self.seats if s and not s.is_bot]

    def _everyone_ready(self):
        people = {s.user["id"] for s in self.humans() if s.user and s.stack > 0 and not s.leaving}
        rebuying = any(s.rebuy_until > self.clock.now() for s in self.humans())  # el aviso de recompra no se acorta
        return bool(people) and people <= self.next_votes and not rebuying

    def vote_next(self, user_id):
        """«Siguiente mano»: solo entre manos y solo cuenta el de quien está sentado; nunca salta el resultado a los demás."""
        with self.cond:
            if self.status != "between" or self.seat_of(user_id) is None:
                return False
            self.next_votes.add(user_id)
            self.cond.notify_all()
            return True

    def seat_of(self, user_id):
        return next((i for i, s in enumerate(self.seats) if s and s.user and s.user["id"] == user_id), None)

    def occupancy(self):
        with self.cond:
            humans = len(self.humans()) + len(self.join_queue)
            bots = sum(1 for s in self.seats if s and s.is_bot)
            return {"humans": humans, "bots": bots, "status": self.status}

    # ------------------------------------------------------------ entrar y salir (llamado desde la API)
    def add_cash_player(self, user, stack, session_id):
        with self.cond:
            if self.status in ("finished", "closed"):
                raise GameError("La mesa está cerrada")
            if len(self.humans()) + len(self.join_queue) >= self.n:
                raise GameError("La mesa está llena")
            self.join_queue.append(Seat(user=user, stack=stack, session_id=session_id))
            if self.thread is None:
                self._start()
            self._notify()

    def register_sitgo(self, user, entry_id):
        with self.cond:
            if self.status != "waiting":
                raise GameError("El torneo ya empezó")
            free = [i for i, s in enumerate(self.seats) if s is None]
            self.seats[free[0]] = Seat(user=user, stack=SITGO_RULES["starting_stack"], entry_id=entry_id)
            if not [i for i, s in enumerate(self.seats) if s is None]:
                self._start()
            elif self.fill_timer is None:
                self.fill_timer = threading.Timer(self.settings.sitgo_fill_seconds, self._fill_and_start)
                self.fill_timer.daemon = True
                self.fill_timer.start()
            self._notify()

    def unregister_sitgo(self, user_id):
        with self.cond:
            if self.status != "waiting":
                raise GameError("El torneo ya empezó: no puedes retirar la inscripción")
            seat = self.seat_of(user_id)
            if seat is None:
                raise GameError("No estás inscrito en este torneo")
            entry = self.seats[seat].entry_id
            self.seats[seat] = None
            if not self.humans() and self.fill_timer:
                self.fill_timer.cancel()
                self.fill_timer = None
            self._notify()
            return entry

    def request_leave(self, user_id):
        """Cash: entre manos te levantas ya (fichas a la cartera al momento); durante una mano, al acabarla (el servidor
        se retira por ti y la mano sigue para los demás). Sit & Go: te retiras del torneo."""
        queued, status = self._request_leave(user_id)
        if queued:
            self.registry._cash_out(queued, self.id)
            return "left"
        return status

    def _request_leave(self, user_id):
        with self.cond:
            queued = next((s for s in self.join_queue if s.user["id"] == user_id), None)
            if queued:
                self.join_queue.remove(queued)
                return queued, "left"
            seat = self.seat_of(user_id)
            if seat is None:
                raise GameError("No estás sentado en esta mesa")
            self.seats[seat].leaving = True
            self.cond.notify_all()  # deja de esperar su acción (el servidor se retira por él) y corta pausas de bots
            self._notify()
            if self.mode == "cash" and self.status != "playing":
                # entre manos su pila ya está liquidada: cobra ya. El asiento se vacía antes de repartir la siguiente
                # (_between_hands) y ese segundo cobro no hace nada (_cash_out es idempotente)
                return self.seats[seat], "left"
            return None, "leaving"

    def rebuy(self, user_id):
        """Cash, sin fichas: recompra el buy-in con el que entraste (o lo que te alcance, con el mínimo de la mesa).
        Con la mesa bloqueada y en una transacción: un doble clic o una reconexión no cobran dos veces. Durante una
        mano las fichas se guardan aparte y llegan al terminarla: nunca entras en una mano empezada."""
        with self.cond:
            seat_no = self.seat_of(user_id)
            seat = self.seats[seat_no] if seat_no is not None else None
            if self.mode != "cash" or seat is None or seat.leaving:
                raise GameError("No estás sentado en una mesa cash")
            if seat.stack > 0 or seat.reload > 0:
                raise GameError("Aún tienes fichas en la mesa")
            amount = self._charge(seat, seat.buy_in, f"rebuy:{seat.session_id}:{seat.rebuys}", self.catalog["min_buy_in"])
            if not amount:
                raise GameError("No tienes fichas suficientes en la cartera para recomprar")
            seat.rebuys += 1
            if self.status == "playing":
                seat.reload = amount
            else:
                seat.stack = amount
            seat.rebuy_until, seat.reload_notice = 0.0, None
            self.cond.notify_all()
            self._notify()
            return amount

    def set_auto_reload(self, user_id, on):
        with self.cond:
            seat_no = self.seat_of(user_id)
            if self.mode != "cash" or seat_no is None:
                raise GameError("No estás sentado en una mesa cash")
            self.seats[seat_no].auto_reload = bool(on)
            self._notify()

    def _charge(self, seat, want, idem_key, minimum=1):
        """Pasa de la cartera a la mesa hasta `want` fichas (con cond tomado). Devuelve lo cobrado; 0 si no llega a
        `minimum` o si esa clave ya se cobró. Cargo y sesión van en la misma transacción."""
        with db.transaction(self.db_path) as conn:
            amount = min(want, ledger.balance(conn, seat.user["id"]))
            if amount < max(1, minimum):
                return 0
            if not ledger.post(conn, seat.user["id"], -amount, "buy_in", ref=self.catalog["id"], idem_key=idem_key):
                return 0
            conn.execute("UPDATE table_sessions SET buy_in = buy_in + ?, stack = stack + ? WHERE id = ?",
                         (amount, amount, seat.session_id))
        return amount

    def _auto_reload(self):
        """Entre manos (con cond tomado): AUTO RELOAD repone hasta el buy-in con el que entraste, aunque falte una
        ficha. Una vez por paso de mano (la clave lleva el número de mano). Sin saldo: lo que alcance, y si te quedas
        a cero, el aviso de recompra."""
        for seat in self.humans():
            if not seat.auto_reload or seat.leaving or seat.stack >= seat.buy_in:
                continue
            need = seat.buy_in - seat.stack
            got = self._charge(seat, need, f"reload:{seat.session_id}:{self.hand_no}")
            seat.stack += got
            seat.reload_notice = None if got == need else "partial" if got else "none"
            if seat.stack == 0:
                seat.rebuy_until = self.clock.now() + REBUY_SECONDS

    def submit(self, user_id, action_id, action, amount=0):
        with self.cond:
            p = self.pending
            seat = self.seat_of(user_id)
            if p is None or seat is None or p["seat"] != seat:
                raise TurnError("No es tu turno")
            if action_id != p["action_id"] or self.reply is not None:
                raise TurnError("Acción duplicada o caducada")
            if self.clock.now() >= p["deadline"]:  # el reloj del servidor manda: pasado el tiempo ya actuó la mesa por él
                raise TurnError("Se acabó el tiempo")
            try:
                self.reply = validate_action(p["obs"], action, amount)
            except ValueError as exc:
                raise GameError(str(exc))
            self.cond.notify_all()

    # ------------------------------------------------------------ bucle de juego (hilo de la mesa)
    def _start(self):
        self.thread = threading.Thread(target=self._run, name=f"mesa-{self.id}", daemon=True)
        self.thread.start()

    def _fill_and_start(self):
        with self.cond:
            if self.status == "waiting" and self.thread is None and self.humans():
                self._start()

    def _fill_bots(self):
        bot_ids = self.registry.lineup(self.catalog)
        for i, seat in enumerate(self.seats):
            if seat is None:
                bot_id = bot_ids[i % len(bot_ids)]
                stack = SITGO_RULES["starting_stack"] if self.mode == "sitgo" else self.catalog["max_buy_in"]
                agent = _Logged(self, i, bot_id, self.registry.make_bot(bot_id, self.variant, self.rng))
                self.seats[i] = Seat(bot_id=bot_id, agent=agent, stack=stack)
                self.seats[i].tempo = self.rng.uniform(0.6, 1.6)

    def _between_hands(self):
        """Aplica salidas, entradas, recompras de bots y bots de relleno. Devuelve False si la mesa termina."""
        humans = [s for s in self.seats if s and not s.is_bot]
        if humans:  # la moderación trabaja en otro proceso: una cuenta suspendida se levanta al acabar la mano
            with db.connect(self.db_path) as conn:
                for seat in humans:
                    if not seat.leaving and moderation.sanctions(conn, seat.user["id"])["banned"]:
                        seat.leaving = True
        if self.mode == "cash":
            for i, seat in enumerate(self.seats):
                if seat and not seat.is_bot and seat.leaving:  # sin fichas sigue sentado: puede recomprar
                    self.payouts.append(seat)
                    self.seats[i] = None
            self._auto_reload()
            for seat in list(self.join_queue):  # una persona ocupa un asiento vacío o el de un bot
                target = next((i for i, s in enumerate(self.seats) if s is None), None)
                if target is None:
                    target = next((i for i, s in enumerate(self.seats) if s and s.is_bot), None)
                if target is None:
                    break
                self.seats[target] = seat
                self.join_queue.remove(seat)
            if not self.humans():
                return False
            for i, seat in enumerate(self.seats):
                if seat and seat.is_bot and seat.stack < self.blinds[1]:
                    seat.stack = self.catalog["max_buy_in"]  # el bot recompra
            self._fill_bots()
            self.button = (self.button + 1) % self.n if self.hand_no else self.button
            return True
        # Sit & Go
        if self.hand_no == 0:
            self._fill_bots()
            with db.transaction(self.db_path) as conn:
                for s in self.humans():
                    conn.execute("UPDATE sitgo_entries SET status = 'playing' WHERE id = ?", (s.entry_id,))
        stacks = [s.stack for s in self.seats]
        if sum(1 for x in stacks if x > 0) <= 1:
            return False
        if self.hand_no:
            self.button = next_button(stacks, self.button)
        self.blinds = blinds_for_hand(self.hand_no, *self.base_blinds, SITGO_RULES["double_every"])
        return True

    def _run(self):
        try:
            while True:
                with self.cond:
                    playing = self._between_hands()
                self._pay_out()
                if not playing:
                    break
                with self.cond:
                    agents = [(_Human(self, i) if not s.is_bot else s.agent) if s and s.stack > 0 else _Empty()
                              for i, s in enumerate(self.seats)]
                    stacks = [s.stack if s else 0 for s in self.seats]
                    game = Game(small_blind=self.blinds[0], big_blind=self.blinds[1], variant=self.variant)
                    deck = shuffled_deck(self.rng)
                    self.holes, _ = deal(deck, stacks, game.hole_count)
                    self.hand_start = stacks
                    self.hand_no += 1
                    self.events, self.result, self.status = [], None, "playing"
                    self.decisions = []
                    self._notify()
                res = game.play(agents, deck, button=self.button, rng=self.rng, stacks=stacks,
                                on_action=self._on_action)
                with self.cond:
                    for i, seat in enumerate(self.seats):
                        if seat:
                            seat.stack = stacks[i] + res.net[i] + seat.reload  # + lo recomprado durante la mano
                            seat.reload = 0
                            if (self.mode == "cash" and not seat.is_bot and seat.stack == 0 and not seat.leaving
                                    and not seat.auto_reload):
                                seat.rebuy_until = self.clock.now() + REBUY_SECONDS
                    self.result, self.status, self.button = res, "between", res.button
                    self._hand_done()
                    if self.mode == "sitgo":
                        record_eliminations(self.places, stacks, [s.stack if s else 0 for s in self.seats])
                    self._persist_hand(res)
                    self.next_votes = set()
                    self._notify()
                    # el resultado se queda en pantalla; si todas las personas sentadas piden la siguiente, se acorta
                    end = time.monotonic() + self.settings.hand_pause
                    while (left := end - time.monotonic()) > 0 and not self._everyone_ready():
                        self.cond.wait(left)
            self._finish()
        except Exception as exc:  # una mesa rota no debe tumbar el servidor ni perder fichas
            with self.cond:
                self.status, self.error = "closed", str(exc)
            self._pay_out()
            for seat in [s for s in self.seats if s and not s.is_bot] + self.join_queue:
                self.registry._cash_out(seat, self.id)
            self.registry._table_closed(self)
            raise

    def _finish(self):
        with self.cond:
            if self.mode == "sitgo":
                self.status = "finished"
                self.registry._sitgo_finished(self)
            else:
                self.status = "closed"
                self.payouts.extend(self.join_queue)
                self.join_queue = []
            self._notify()
        self._pay_out()
        self.registry._table_closed(self)

    def _pay_out(self):
        """Devuelve a la cartera las fichas de quien dejó la mesa. Se llama sin cond tomado (ver self.payouts)."""
        with self.cond:
            seats, self.payouts = self.payouts, []
        for seat in seats:
            self.registry._cash_out(seat, self.id)

    def _on_action(self, event):
        with self.cond:
            self.events.append(event)
            self._notify()

    def _watchers(self):
        return any(not s.leaving for s in self.humans())

    def _bot_pause(self, seat_no, obs):
        """Pausa de un bot para que la mano se pueda seguir. Se corta si cambia la mano, la mesa deja de jugar o ya
        no queda nadie mirando; la decisión del bot no depende de la pausa."""
        lo, hi = self.settings.bot_delay
        if hi <= 0:
            return
        with self.cond:
            seat, hand = self.seats[seat_no], self.hand_no
            delay = bot_think_time(self.rng, lo, hi, obs, seat.tempo if seat else 1.0)
            self.bot_timer = token = object()
            self.bot_seat = seat_no
            self._notify()
            end = self.clock.now() + delay
            while (self.bot_timer is token and self.status == "playing" and self.hand_no == hand
                   and self._watchers()):
                left = end - self.clock.now()
                if left <= 0:
                    break
                self.clock.wait(self.cond, left)
            if self.bot_timer is token:
                self.bot_timer = None
            self.bot_seat = None

    def _wait_for_human(self, seat_no, obs):
        with self.cond:
            seat = self.seats[seat_no]
            auto = validate_action(obs, "check" if obs.to_call == 0 else "fold")
            if seat.leaving:  # se levanta: tira su mano (aunque pasar fuera gratis); la mano sigue para los demás
                return validate_action(obs, "fold")
            self.action_seq += 1
            self.bot_timer = None  # ninguna pausa de bot sobrevive a un cambio de turno
            deadline = self.clock.now() + self.settings.turn_seconds
            self.pending = {"seat": seat_no, "obs": obs, "action_id": self.action_seq, "deadline": deadline}
            self.reply = None
            self._notify()
            while self.reply is None and not seat.leaving:
                left = deadline - self.clock.now()
                if left <= 0:
                    break
                self.clock.wait(self.cond, left)
            answer = self.reply
            if answer is None:
                answer = validate_action(obs, "fold") if seat.leaving else auto
                if not seat.leaving:
                    with db.transaction(self.db_path) as conn:
                        audit.log(conn, "game.timeout", actor="system", target_user_id=seat.user["id"], table_id=self.id,
                                  details={"hand": self.hand_no, "auto": answer[0].value})
                    if seat.timeout_hand != self.hand_no:
                        seat.timeouts, seat.timeout_hand = seat.timeouts + 1, self.hand_no
                    if self.mode == "cash" and seat.timeouts >= self.settings.max_timeouts:
                        seat.leaving = seat.inactive = True  # max_timeouts manos seguidas sin responder: se levanta al acabar la mano
            else:
                seat.timeouts, seat.timeout_hand = 0, None  # respondió (también con fold): vuelve a contar desde cero
            self.pending, self.reply = None, None
            return answer

    def _persist_hand(self, res):
        names = [self._name(i) for i in range(self.n)]
        # cada decisión de bot se empareja con la acción final que aplicó el motor (mismo asiento, mismo orden)
        final = {}
        for seat, _street, action, chips, _tc in res.log:
            final.setdefault(seat, []).append((action.value, chips))
        with db.transaction(self.db_path) as conn:
            hand_id = conn.execute(
                "INSERT INTO hands (table_id, hand_no, variant, mode, history, replay) VALUES (?, ?, ?, ?, ?, ?)",
                (self.id, self.hand_no, self.variant, self.mode, format_history(res, names),
                 replay_json(res, names))).lastrowid
            for d in self.decisions:
                action, chips = final[d["seat"]].pop(0)
                conn.execute("INSERT INTO bot_decisions (hand_id, seat, bot_id, street, action, chips, to_call, pot, info)"
                             " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                             (hand_id, d["seat"], d["bot_id"], d["street"], action, chips, d["to_call"], d["pot"],
                              json.dumps(d["info"], ensure_ascii=False, default=str)))
            for i, seat in enumerate(self.seats):
                if seat and not seat.is_bot and self.hand_start[i] > 0:
                    # jugada con la que ganó en el enfrentamiento final (sin enfrentamiento no se enseña: no cuenta)
                    rank = (A.hand_meter(tuple(res.holes[i]), tuple(res.board), self.omaha)["made"]
                            if res.showdown and res.net[i] > 0 and not res.folded[i] and res.holes[i]
                            and len(res.board) == 5 else None)
                    conn.execute("INSERT INTO hand_players (hand_id, user_id, seat, net, won_rank) VALUES (?, ?, ?, ?, ?)",
                                 (hand_id, seat.user["id"], i, res.net[i], rank))
                    if self.mode == "cash" and res.net[i] > 0:  # el nivel solo puede subir al ganar una mano cash
                        seat.user["level"] = profile.add_winnings(conn, seat.user["id"], res.net[i])
                elif seat and seat.is_bot and self.hand_start[i] > 0:
                    conn.execute("INSERT INTO bot_results (hand_id, seat, bot_id, net, big_blind) VALUES (?, ?, ?, ?, ?)",
                                 (hand_id, i, seat.bot_id, res.net[i], self.blinds[1]))
                    if seat.session_id:  # el stack queda guardado tras cada mano
                        conn.execute("UPDATE table_sessions SET stack = ? WHERE id = ?", (seat.stack, seat.session_id))

    def _notify(self):
        self.registry._notify(self.id)

    # ------------------------------------------------------------ vista de cada persona
    def _name(self, i):
        seat = self.seats[i]
        if seat is None:
            return "Libre"
        # cada bot lleva el nombre de su personaje (personajes.js lo empareja por nombre); sigue marcado como bot
        return seat.user["display_name"] if seat.user else bot_name(self.catalog["id"], i)

    def view(self, user_id, blocked=(), hidden=()):
        """Vista de una persona. blocked: personas cuyo chat no quiere ver; hidden: mensajes ocultados por moderación."""
        with self.cond:
            me = self.seat_of(user_id)
            queued = any(s.user["id"] == user_id for s in self.join_queue)
            event = self.events[-1] if self.events else None
            p = self.pending
            my_turn = bool(p and me is not None and p["seat"] == me and self.reply is None)
            obs = p["obs"] if my_turn else None
            res = self.result if self.status in ("between", "finished", "closed") else None
            stacks = [s.stack if s else 0 for s in self.seats]
            live_stacks = event["stacks"] if event and not res else stacks
            bets = event["bets"] if event and not res else [0] * self.n
            folded = event["folded"] if event and not res else [s == 0 for s in self.hand_start]
            positions = event["positions"] if event else seat_positions(
                self.hand_start if any(self.hand_start) else [1] * self.n, self.button)[1]
            board = list(event["board"]) if event and not res else []
            if p:
                board = list(p["obs"].board)
            if res:
                board = res.board if res.showdown else board
            players = []
            for i, seat in enumerate(self.seats):
                hole = None
                if res and res.showdown and not res.folded[i] and res.holes[i]:
                    hole = [A.card_str(c) for c in res.holes[i]]
                elif i == me and i in self.holes and self.hand_start[i] > 0:
                    hole = [A.card_str(c) for c in self.holes[i]]
                players.append({
                    "seat": i, "name": self._name(i), "empty": seat is None, "bot": bool(seat and seat.is_bot),
                    "style": BOTS.label(seat.bot_id, self.registry.roster) if seat and seat.is_bot else None,
                    "hero": i == me, "stack": live_stacks[i], "bet": bets[i], "folded": bool(folded[i]),
                    "out": self.mode == "sitgo" and seat is not None and stacks[i] == 0 and self.hand_no > 0,
                    "position": positions.get(i, "") if isinstance(positions, dict) else positions[i],
                    "acting": bool(p and p["seat"] == i) or self.bot_seat == i, "hole": hole,
                    "player_id": seat.user["id"] if seat and seat.user else None,  # para bloquear o denunciar
                    "leaving": bool(seat and seat.leaving), "inactive": bool(seat and seat.inactive),
                    # cash, sin fichas: sigue sentado; rebuy_seconds es lo que queda del aviso de recompra
                    "no_chips": bool(self.mode == "cash" and seat and not seat.is_bot and seat.stack == 0
                                     and not seat.reload),
                    "rebuy_seconds": round(max(0.0, seat.rebuy_until - self.clock.now()), 1)
                    if self.mode == "cash" and seat and not seat.is_bot and seat.stack == 0 else 0,
                    "cosmetics": seat.user.get("cosmetics") if seat and seat.user else None,
                    "level": seat.user.get("level") if seat and seat.user else None,
                    "rank": profile.rank_of(seat.user["level"]) if seat and seat.user and seat.user.get("level") else None})
            return {
                "started": True, "table_id": self.id, "catalog_id": self.catalog["id"], "mode": self.mode,
                "variant": self.variant, "hole_cards": self.hole_count,
                "pot_limit": self.pot_limit, "blinds": list(self.blinds), "hand_number": self.hand_no,
                "status": self.status, "my_seat": me, "queued": queued, "players": players,
                "auto_reload": bool(me is not None and self.seats[me].auto_reload),
                "rebuy_amount": self.seats[me].buy_in if me is not None and self.mode == "cash" else None,
                "reload_notice": self.seats[me].reload_notice if me is not None else None,
                "board": [A.card_str(c) for c in board],
                "pot": (p["obs"].pot if p else event["pot"] if event and not res else 0),
                "your_turn": my_turn, "action_id": p["action_id"] if my_turn else None,
                "seconds_left": max(0.0, round(p["deadline"] - self.clock.now(), 1)) if p else None,
                "turn_seconds": self.settings.turn_seconds,
                "to_call": obs.to_call if obs else 0, "min_raise": obs.min_raise if obs else 0,
                "max_raise": (obs.stack if obs.max_raise is None else obs.max_raise) if obs else 0,
                "hero_stack": obs.stack if obs else (stacks[me] if me is not None else 0),
                "legal": legal_actions(obs) if obs else [],
                "history": [{"seat": e["seat"], "name": self._name(e["seat"]), "position": e["positions"].get(e["seat"], ""),
                             "street": e["street"], "action": e["action"], "chips": e["chips"],
                             # all-in confirmado: puso fichas y se quedó sin ninguna (subida, igualada o ciega)
                             "all_in": e["chips"] > 0 and e["stacks"][e["seat"]] == 0} for e in self.events],
                "result": {"net": res.net, "showdown": res.showdown, **hand_summary(res, self.omaha),
                           "next_votes": len(self.next_votes),
                           "moments": hand_moments(res, self.hand_start, self.blinds[1], self.omaha,
                                                   self.settings)} if res else None,
                # medidor de tu mano (lo que tienes ahora, no la probabilidad de ganar); solo para ti. Si te retiraste sigue
                # con cada carta común: lo que habrías tenido (solo informa; no te devuelve a la mano ni cambia nada)
                "hand_meter": A.hand_meter(tuple(self.holes[me]), tuple(board), self.omaha)
                if me is not None and me in self.holes and self.hand_start[me] > 0 else None,
                "tournament": self._tournament_view(user_id) if self.mode == "sitgo" else None,
                "chat": [m for m in self.chat if m["user_id"] not in blocked and m["id"] not in hidden],
                # sin el remitente: solo asientos y nombres; los viejos no se repiten al volver a la mesa
                "gifts": [{k: g[k] for k in ("id", "key", "from_seat", "to_seat", "from_name", "to_name")}
                          for g in self.gifts if g["user_id"] not in blocked and time.time() - g["at"] < GIFT_TTL],
                # el regalo que sigue delante de cada avatar y cuántas manos le quedan (incluida la que se juega ahora)
                "gifts_shown": [{"seat": k, "id": g["id"], "key": g["key"], "from_name": g["from_name"],
                                 "hands_left": g["ends"] - self.hands_done}
                                for k, g in sorted(self.gift_shown.items())
                                if g["user_id"] not in blocked and self.seats[k] is g["occupant"]
                                and g["ends"] > self.hands_done],
            }

    def _tournament_view(self, user_id):
        rules = SITGO_RULES
        hand = max(self.hand_no - 1, 0)
        to_next = rules["double_every"] - hand % rules["double_every"]
        me = self.seat_of(user_id)
        registered = sum(1 for s in self.seats if s and not s.is_bot)
        return {"level": hand // rules["double_every"] + 1, "blinds": list(self.blinds),
                "next_blinds": list(blinds_for_hand(hand + to_next, *self.base_blinds, rules["double_every"])),
                "hands_to_next_level": to_next, "finished": self.status == "finished",
                "places": self.places, "hero_place": self.places.get(me) if me is not None else None,
                "registered": registered, "seats": self.n, "prize": self.prize,
                "prize_multiplier": self.prize_multiplier, "fee": self.catalog["min_buy_in"]}


class Registry:
    """Todas las mesas en juego, la mesa de cada persona y las operaciones que tocan la cartera."""

    def __init__(self, db_path, settings=None, bots_config=None):
        self.db_path, self.settings = db_path, settings or Settings()
        config = BOTS.load_config(bots_config)
        self.roster, self.assignments = config["roster"], config["tables"]
        self.rulesets, self.qtables = strategies.load_approved(db_path)
        self._check_lineups()
        self.tables, self.user_table = {}, {}
        self.lock = threading.RLock()
        self.counter = 0
        self._gift_ids = itertools.count(1)
        self.notifier = None  # la API lo conecta al bucle asyncio de los WebSockets

    # ------------------------------------------------------------ bots
    def lineup(self, catalog):
        return LOBBY.bot_profiles(catalog, self.assignments)

    def make_bot(self, bot_id, variant, rng):
        return BOTS.build_bot(bot_id, self.roster, variant, rng, self.rulesets, self.qtables)

    def _check_lineups(self):
        """Al arrancar: cada mesa solo tiene bots que saben jugar su variante y cuyas estrategias existen."""
        import random
        for table in LOBBY.TABLES:
            for bot_id in set(self.lineup(table)):
                self.make_bot(bot_id, table["variant"], random.Random(0))

    # ------------------------------------------------------------ lobby
    def lobby(self):
        with self.lock:
            live = list(self.tables.values())
        out = LOBBY.catalog()
        for t in out["tables"]:
            humans = bots = 0
            waiting = None
            for table in live:
                if table.catalog["id"] != t["id"] or table.status in ("finished", "closed"):
                    continue
                occ = table.occupancy()
                humans += occ["humans"]
                bots += occ["bots"]
                if table.mode == "sitgo" and occ["status"] == "waiting":
                    waiting = occ["humans"]
            t["bot_lineup"] = sorted({BOTS.label(b, self.roster) for b in self.lineup(t)})
            t.update({"humans": humans, "bots": bots, "occupied": min(t["seats"], humans + bots),
                      "open": max(0, t["seats"] - humans - bots), "you_are_seated": False,
                      "tables_running": sum(1 for x in live if x.catalog["id"] == t["id"]
                                            and x.status not in ("finished", "closed")),
                      "registered": waiting})
        return out

    # ------------------------------------------------------------ cash
    def join_cash(self, user, catalog_id, buy_in):
        catalog = self._catalog(catalog_id, buy_in)
        if catalog["mode"] != "cash":
            raise GameError("Para un Sit & Go usa la inscripción")
        with db.connect(self.db_path) as conn:  # el nivel se lee de la base de datos, nunca de lo que mande el cliente
            level = profile.level_of(conn, user["id"])
        if level < catalog["min_player_level"]:
            raise GameError(f"Se necesita nivel {catalog['min_player_level']} para poder acceder a esta mesa")
        with self.lock:
            self._ensure_free(user["id"])
            with db.transaction(self.db_path) as conn:
                session_id = conn.execute("INSERT INTO table_sessions (user_id, table_id, buy_in, stack) VALUES (?, ?, ?, ?)",
                                          (user["id"], catalog_id, buy_in, buy_in)).lastrowid
                ledger.post(conn, user["id"], -buy_in, "buy_in", ref=catalog_id, idem_key=f"buyin:{session_id}")
            table = self._open_instance(catalog, lambda t: len(t.humans()) + len(t.join_queue) < t.n
                                        and not t.shares_connection(user))
            try:
                table.add_cash_player(user, buy_in, session_id)
            except GameError:
                self._cash_out(Seat(user=user, stack=buy_in, session_id=session_id), catalog_id)
                raise
            self.user_table[user["id"]] = table.id
            return table

    def _cash_out(self, seat, table_id):
        """Devuelve a la cartera las fichas de la mesa y cierra la sesión (idempotente)."""
        with db.transaction(self.db_path) as conn:
            row = conn.execute("SELECT closed_at FROM table_sessions WHERE id = ?", (seat.session_id,)).fetchone()
            if row is None or row["closed_at"]:
                return
            if seat.stack > 0:
                ledger.post(conn, seat.user["id"], seat.stack, "cash_out", ref=table_id,
                            idem_key=f"cashout:{seat.session_id}")
            conn.execute("UPDATE table_sessions SET stack = ?, closed_at = CURRENT_TIMESTAMP WHERE id = ?",
                         (seat.stack, seat.session_id))
        with self.lock:
            if self.user_table.get(seat.user["id"]) == table_id or table_id not in self.tables:
                self.user_table.pop(seat.user["id"], None)
        self._notify(table_id, seat.user["id"])

    # ------------------------------------------------------------ Sit & Go
    def register_sitgo(self, user, catalog_id):
        catalog = self._catalog(catalog_id, LOBBY.TABLE_BY_ID.get(catalog_id, {}).get("min_buy_in", 0))
        if catalog["mode"] != "sitgo":
            raise GameError("Esta mesa no es un Sit & Go")
        with self.lock:
            self._ensure_free(user["id"])
            table = self._open_instance(catalog, lambda t: t.status == "waiting" and any(s is None for s in t.seats)
                                        and not t.shares_connection(user))
            fee = catalog["min_buy_in"]
            with db.transaction(self.db_path) as conn:
                entry_id = conn.execute(
                    "INSERT INTO sitgo_entries (sitgo_id, catalog_id, user_id, fee, status) VALUES (?, ?, ?, ?, 'registered')",
                    (table.id, catalog_id, user["id"], fee)).lastrowid
                ledger.post(conn, user["id"], -fee, "sitgo_fee", ref=table.id, idem_key=f"sitgo:{entry_id}:fee")
            table.register_sitgo(user, entry_id)
            self.user_table[user["id"]] = table.id
            return table

    def unregister_sitgo(self, user):
        table = self.table_of(user["id"])
        if table is None or table.mode != "sitgo":
            raise GameError("No estás inscrito en ningún Sit & Go")
        entry_id = table.unregister_sitgo(user["id"])
        self._refund_entry(entry_id)
        with self.lock:
            self.user_table.pop(user["id"], None)

    def _refund_entry(self, entry_id):
        with db.transaction(self.db_path) as conn:
            e = conn.execute("SELECT * FROM sitgo_entries WHERE id = ?", (entry_id,)).fetchone()
            if e and e["status"] in ("registered", "playing"):
                ledger.post(conn, e["user_id"], e["fee"], "sitgo_refund", ref=e["sitgo_id"],
                            idem_key=f"sitgo:{entry_id}:refund")
                conn.execute("UPDATE sitgo_entries SET status = 'refunded' WHERE id = ?", (entry_id,))

    def _sitgo_finished(self, table):
        """Puestos finales y el único premio, en fichas virtuales, para el campeón (si es una persona; si gana un bot,
        no se paga a nadie). La sala pone el premio: las inscripciones no lo cubren cuando hay bots o sale más de 3×."""
        prize = table.prize
        with db.transaction(self.db_path) as conn:
            for i, seat in enumerate(table.seats):
                if not seat or seat.is_bot:
                    continue
                place = table.places.get(i)
                won = place == 1
                conn.execute("UPDATE sitgo_entries SET status = 'finished', place = ?, prize = ? WHERE id = ?",
                             (place, prize if won else 0, seat.entry_id))
                if won:
                    ledger.post(conn, seat.user["id"], prize, "sitgo_prize", ref=table.id,
                                idem_key=f"sitgo:{seat.entry_id}:prize")

    # ------------------------------------------------------------ comunes
    def leave(self, user):
        table = self.table_of(user["id"])
        if table is None:
            raise GameError("No estás en ninguna mesa")
        if table.mode == "sitgo" and table.status == "waiting":
            self.unregister_sitgo(user)
            return "left"
        if table.mode == "sitgo" and table.status == "finished":
            with self.lock:
                self.user_table.pop(user["id"], None)
            return "left"
        status = table.request_leave(user["id"])
        if table.mode == "sitgo":  # su asiento se retira solo hasta quedar eliminado; él ya puede ir a otra mesa
            with self.lock:
                self.user_table.pop(user["id"], None)
            return "left"
        return status

    def refresh_player(self, user):
        """Nombre y avatar son uno solo: al cambiarlos, cada mesa donde está sentado (o esperando) lo ve al momento."""
        with self.lock:
            live = list(self.tables.values())
        for table in live:
            with table.cond:
                seats = [s for s in table.seats + table.join_queue if s and s.user and s.user["id"] == user["id"]]
                for s in seats:
                    s.user.update(display_name=user["display_name"], avatar=user.get("avatar"), cosmetics=user["cosmetics"])
            if seats:
                table._notify()

    def rebuy(self, user):
        table = self.table_of(user["id"])
        if table is None:
            raise GameError("No estás en ninguna mesa")
        amount = table.rebuy(user["id"])
        with db.transaction(self.db_path) as conn:
            audit.log(conn, "game.rebuy", actor_user_id=user["id"], table_id=table.id, details={"amount": amount})
        return amount

    def set_auto_reload(self, user, on):
        table = self.table_of(user["id"])
        if table is None:
            raise GameError("No estás en ninguna mesa")
        table.set_auto_reload(user["id"], on)

    def table_of(self, user_id):
        with self.lock:
            tid = self.user_table.get(user_id)
            return self.tables.get(tid) if tid else None

    def act(self, user, action_id, action, amount=0):
        table = self.table_of(user["id"])
        if table is None:
            raise GameError("No estás en ninguna mesa")
        try:
            table.submit(user["id"], action_id, action, amount)
        except GameError as exc:
            with db.transaction(self.db_path) as conn:
                audit.log(conn, "game.action_rejected", actor_user_id=user["id"], table_id=table.id,
                          details={"action_id": action_id, "action": action, "amount": amount, "error": str(exc)})
            raise
        with db.transaction(self.db_path) as conn:
            audit.log(conn, "game.action", actor_user_id=user["id"], table_id=table.id,
                      details={"hand": table.hand_no, "action_id": action_id, "action": action, "amount": amount})

    # ------------------------------------------------------------ reacciones (no hay chat libre)
    def react(self, user, key):
        """Reacción predefinida para las personas de la mesa. Los bots no la reciben: solo ven el estado del juego."""
        table = self.table_of(user["id"])
        if table is None:
            raise GameError("Siéntate en una mesa para enviar reacciones")
        problem = None if key in moderation.REACTIONS else "Reacción desconocida"
        with db.transaction(self.db_path) as conn:
            if moderation.sanctions(conn, user["id"])["muted"]:
                problem = "Tus reacciones están silenciadas por moderación"
            if problem:  # se registra y se confirma; el error se lanza fuera de la transacción
                audit.log(conn, "chat.rejected", actor_user_id=user["id"], table_id=table.id, details={"reason": problem})
        if problem:
            raise GameError(problem)
        with db.transaction(self.db_path) as conn:
            mid = conn.execute("INSERT INTO chat_messages (table_id, user_id, text) VALUES (?, ?, ?)",
                               (table.id, user["id"], key)).lastrowid  # se guarda la clave, nunca un texto
        with table.cond:
            table.chat = (table.chat + [{"id": mid, "user_id": user["id"], "name": user["display_name"],
                                         "key": key, "at": time.time()}])[-50:]
        self._notify(table.id)
        return mid

    def gift(self, user, to_seat, key, request_id=None):
        """Regalo de broma a otro asiento (también a un bot). Cuesta ledger.GIFT_PRICE fichas de la cartera de quien
        lo envía (no de sus fichas en juego, y nadie las recibe); en la mesa es solo visual: no toca la mano.
        Con request_id, repetir el mismo envío no cobra ni entrega otra vez: devuelve None (si no, el id del regalo)."""
        table = self.table_of(user["id"])
        if table is None:
            raise GameError("Siéntate en una mesa para enviar regalos")
        with table.cond:
            me = table.seat_of(user["id"])
            target = table.seats[to_seat] if 0 <= to_seat < len(table.seats) else None
            problem = ("Regalo desconocido" if key not in moderation.GIFTS else "Siéntate en una mesa para enviar regalos"
                       if me is None else "Ese asiento está vacío" if target is None
                       else "No puedes regalarte a ti mismo" if to_seat == me else None)
            to_name = table._name(to_seat) if target else ""
        repeated = False
        with db.transaction(self.db_path) as conn:
            if not problem and moderation.sanctions(conn, user["id"])["muted"]:
                problem = "Tus reacciones están silenciadas por moderación"
            if not problem:  # se cobra en la misma transacción que la auditoría; cada regalo, un cobro
                try:
                    repeated = not ledger.post(conn, user["id"], -ledger.GIFT_PRICE, "gift",
                                               ref=f"regalo {key} al asiento {to_seat}",
                                               idem_key=f"gift:{request_id or secrets.token_hex(12)}")
                except ledger.InsufficientChips:
                    have = ledger.balance(conn, user["id"])
                    problem = (f"Necesitas {ledger.GIFT_PRICE} fichas en tu cartera para enviar un regalo y tienes {have}"
                               " (las fichas que tienes en la mesa no cuentan)")
            if repeated:  # el mismo envío otra vez: ni cobro, ni entrega, ni otra línea en la auditoría
                return None
            audit.log(conn, "gift.rejected" if problem else "gift.sent", actor_user_id=user["id"], table_id=table.id,
                      details={"reason": problem} if problem else {"key": key, "to_seat": to_seat})
        if problem:
            raise GameError(problem)
        with table.cond:
            gid = next(self._gift_ids)
            g = {"id": gid, "user_id": user["id"], "key": key, "from_seat": me,
                 "from_name": user["display_name"], "to_seat": to_seat, "to_name": to_name, "at": time.time()}
            table.gifts = (table.gifts + [g])[-GIFT_KEEP:]
            # delante del avatar durante GIFT_HANDS manos: la que se juega ahora cuenta como la primera; entre manos,
            # la siguiente. Si quien lo recibe se levanta, el regalo deja de verse (occupant ya no es ese asiento).
            if table.seats[to_seat] is not None:
                table.gift_shown[to_seat] = {**g, "ends": table.hands_done + GIFT_HANDS, "occupant": table.seats[to_seat]}
        self._notify(table.id)
        return gid

    def view_for(self, table, user_id):
        """Vista de la mesa para una persona, sin las reacciones de quien bloqueó ni las ocultadas."""
        ids = [m["id"] for m in table.chat]
        with db.connect(self.db_path) as conn:
            blocked = moderation.blocked_by(conn, user_id)
            hidden = {r[0] for r in conn.execute(
                f"SELECT id FROM chat_messages WHERE hidden = 1 AND id IN ({','.join('?' * len(ids))})", ids)} if ids else set()
        return table.view(user_id, blocked, hidden)

    def recover(self):
        """Tras un reinicio: devuelve las fichas de las mesas abiertas y la inscripción de los torneos sin terminar."""
        with db.transaction(self.db_path) as conn:
            for s in conn.execute("SELECT * FROM table_sessions WHERE closed_at IS NULL").fetchall():
                if s["stack"] > 0:
                    ledger.post(conn, s["user_id"], s["stack"], "cash_out", ref=s["table_id"],
                                idem_key=f"cashout:{s['id']}")
                conn.execute("UPDATE table_sessions SET closed_at = CURRENT_TIMESTAMP WHERE id = ?", (s["id"],))
            entries = conn.execute("SELECT id FROM sitgo_entries WHERE status IN ('registered', 'playing')").fetchall()
        for e in entries:
            self._refund_entry(e["id"])

    def _catalog(self, catalog_id, buy_in):
        try:
            return LOBBY.validate_join(catalog_id, buy_in)
        except KeyError as exc:
            raise GameError(str(exc).strip("'\""))
        except ValueError as exc:
            raise GameError(str(exc))

    def _ensure_free(self, user_id):
        if self.user_table.get(user_id) in self.tables:
            raise GameError("Ya estás en una mesa: levántate antes de entrar en otra")

    def _open_instance(self, catalog, has_room):
        for table in self.tables.values():
            if table.catalog["id"] == catalog["id"] and table.status not in ("finished", "closed") and has_room(table):
                return table
        self.counter += 1
        table = OnlineTable(f"{catalog['id']}#{self.counter}", catalog, self.settings, self.db_path, self)
        self.tables[table.id] = table
        return table

    def _table_closed(self, table):
        def drop():  # se conserva un momento para que todos vean el resultado final
            with self.lock:
                self.tables.pop(table.id, None)
                for uid in [u for u, t in self.user_table.items() if t == table.id and table.mode == "cash"]:
                    self.user_table.pop(uid, None)
        timer = threading.Timer(60 if table.mode == "sitgo" else 0, drop)
        timer.daemon = True
        timer.start()

    def _notify(self, table_id, user_id=None):
        if self.notifier:
            self.notifier(table_id, user_id)

    def viewers(self, table_id):
        with self.lock:
            return [u for u, t in self.user_table.items() if t == table_id]


InsufficientChips = InsufficientChips  # reexportado para la API
