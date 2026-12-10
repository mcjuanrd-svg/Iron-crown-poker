"""API de la sala online Iron Crown Poker: cuentas, cartera, lobby, mesas y WebSocket en tiempo real.

Seguridad: sesión en cookie HttpOnly + SameSite; las peticiones que cambian datos exigen JSON y un Origin
propio (CSRF); hosts permitidos por configuración (DNS rebinding); límites de frecuencia por IP y por usuario.
No se guardan datos de tarjetas: no hay pagos en esta fase.
"""
import asyncio
import os
import time
from contextlib import asynccontextmanager
import time
from collections import defaultdict, deque
from pathlib import Path
from urllib.parse import urlparse

from fastapi import Depends, FastAPI, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, ValidationError
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import accounts, audit, db, devtools, economy, ledger, moderation, payments, profile, wheel
from ..lobby import TABLES
from .tables import GameError, InsufficientChips, Registry, Settings, TurnError

COOKIE = "rp_session"
SALA = Path(__file__).resolve().parent.parent / "web" / "static" / "sala"


# ---------------------------------------------------------------- límites de frecuencia
class RateLimiter:
    def __init__(self, limit, seconds):
        self.limit, self.seconds, self.hits = limit, seconds, defaultdict(deque)

    def check(self, key):
        now = time.monotonic()
        q = self.hits[key]
        while q and now - q[0] > self.seconds:
            q.popleft()
        if len(q) >= self.limit:
            raise HTTPException(429, "Demasiadas peticiones: espera un momento")
        q.append(now)


# ---------------------------------------------------------------- modelos de entrada
class GuestIn(BaseModel):
    age_confirmed: bool


class RegisterIn(BaseModel):
    username: str = Field(min_length=3, max_length=20)
    password: str = Field(min_length=10, max_length=200)
    age_confirmed: bool


class LoginIn(BaseModel):
    username: str = Field(max_length=20)
    password: str = Field(max_length=200)


class EquipIn(BaseModel):
    slot: str = Field(max_length=20)
    item_id: str | None = Field(default=None, max_length=40)


class CheckoutIn(BaseModel):
    pack_id: str = Field(max_length=20)


class JoinIn(BaseModel):
    buy_in: int = Field(ge=1, le=max(t["max_buy_in"] for t in TABLES))  # el rango de cada mesa lo comprueba lobby


class ProfileIn(BaseModel):
    display_name: str | None = Field(default=None, max_length=40)
    avatar: str | None = Field(default=None, max_length=20)   # "" = volver al avatar de la tienda


class SpinIn(BaseModel):
    request_id: str = Field(min_length=8, max_length=64)


class ReactionIn(BaseModel):
    type: str
    key: str = Field(max_length=40)


class AutoReloadIn(BaseModel):
    on: bool


class GiftIn(BaseModel):
    type: str
    key: str = Field(max_length=40)
    to_seat: int = Field(ge=0, le=9)
    # el mismo envío (doble clic, reintento) lleva el mismo id: se cobra y se entrega una sola vez
    request_id: str | None = Field(default=None, pattern=r"^[A-Za-z0-9-]{8,64}$")


class ReportIn(BaseModel):
    target_user_id: int
    reason: str = Field(pattern="^(chat|cheating|name|other)$")
    details: str | None = Field(default=None, max_length=500)
    message_id: int | None = None


class BlockIn(BaseModel):
    user_id: int


class ActionIn(BaseModel):
    type: str
    action_id: int
    action: str = Field(pattern="^(fold|check|call|raise|all_in)$")
    amount: int = Field(default=0, ge=0, le=10**12)  # tope de cordura: lo que vale de verdad lo decide el motor con el stack


def create_app(db_path=None, settings=None, allowed_hosts=None, secure_cookies=None, bots_config=None,
               payment_provider=None, accounts_per_connection_day=accounts.MAX_ACCOUNTS_PER_CONNECTION_DAY):
    db_path = str(db_path or os.environ.get("POKER_ONLINE_DB") or db.DEFAULT_ONLINE_DB)
    if db_path == ":memory:":
        raise ValueError("La sala necesita una base en disco")
    db.init(db_path)
    # bots del operador: data/bots.json junto a la base (opcional); las estrategias aprobadas, en la propia base
    bots_config = bots_config or os.environ.get("POKER_BOTS_CONFIG") or Path(db_path).parent / "bots.json"
    registry = Registry(db_path, settings or Settings(), bots_config)
    registry.recover()
    hosts = allowed_hosts or os.environ.get("POKER_ALLOWED_HOSTS", "127.0.0.1,localhost").split(",")
    secure = secure_cookies if secure_cookies is not None else os.environ.get("POKER_SECURE_COOKIES") == "1"

    loop_ref = {}

    @asynccontextmanager
    async def lifespan(_app):
        loop_ref["loop"] = asyncio.get_running_loop()  # las mesas (hilos) avisan a los WebSockets por aquí
        yield

    app = FastAPI(title="Iron Crown Poker", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=[h.strip() for h in hosts])
    app.state.registry = registry
    auth_limit, action_limit, ws_limit = RateLimiter(10, 60), RateLimiter(30, 60), RateLimiter(20, 10)
    chat_limit, report_limit = RateLimiter(5, 10), RateLimiter(5, 3600)
    gift_limit = RateLimiter(3, 10)
    app.state.limiters = (auth_limit, action_limit, ws_limit, chat_limit, report_limit, gift_limit)
    data_dir = str(Path(db_path).parent)
    started_at = time.monotonic()

    def ip_of(request):
        return audit.ip_hash(request.client.host if request.client else None, data_dir)

    def log(event, request=None, **kw):
        with db.transaction(db_path) as conn:
            audit.log(conn, event, ip=ip_of(request) if request else None, **kw)

    def check_banned(user_id):
        with db.connect(db_path) as conn:
            s = moderation.sanctions(conn, user_id)
        if s["banned"]:
            raise HTTPException(403, f"Cuenta suspendida hasta {s['banned_until'][:16].replace('T', ' ')} UTC: {s['ban_reason']}")
    sockets = defaultdict(set)  # user_id -> websockets abiertos

    # ------------------------------------------------------------ dependencias
    def same_origin(request: Request):
        if request.method in ("POST", "PUT", "PATCH", "DELETE"):
            origin = request.headers.get("origin")
            if origin and urlparse(origin).netloc != request.headers.get("host"):
                raise HTTPException(403, "Origen no permitido")
            if not request.headers.get("content-type", "").startswith("application/json"):
                raise HTTPException(415, "Se requiere Content-Type: application/json")

    def current_user(request: Request):
        with db.connect(db_path) as conn:
            user = accounts.user_for_token(conn, request.cookies.get(COOKIE))
        if not user:
            raise HTTPException(401, "Inicia sesión para continuar")
        check_banned(user["id"])
        return {**user, "ip_hash": ip_of(request)}

    def start_session(response, user_id):
        with db.transaction(db_path) as conn:
            token = accounts.new_session(conn, user_id)
        response.set_cookie(COOKIE, token, httponly=True, samesite="lax", secure=secure,
                            max_age=accounts.SESSION_DAYS * 86400)

    def me_payload(user):
        with db.connect(db_path) as conn:
            balance = ledger.balance(conn, user["id"])
            chosen = economy.equipped(conn, user["id"])
            sanction = moderation.sanctions(conn, user["id"])
        table = registry.table_of(user["id"])
        public = {k: v for k, v in user.items() if k != "ip_hash"}
        return {**public, "balance": balance, "table_id": table.id if table else None, "equipped": chosen,
                "chat_muted_until": sanction["muted_until"]}

    def with_cosmetics(user):
        """Lo que los demás ven de ti en la mesa: avatar y atuendo (el fieltro y el dorso son solo para ti)."""
        with db.connect(db_path) as conn:
            chosen = economy.equipped(conn, user["id"])
            level = profile.level_of(conn, user["id"])
        return {**user, "level": level,
                "cosmetics": {"avatar": chosen["avatar"], "outfit": chosen["outfit"], "character": user.get("avatar")}}

    @app.exception_handler(GameError)
    async def game_error(request, exc):
        return JSONResponse({"error": str(exc)}, status_code=409 if isinstance(exc, TurnError) else 400)

    @app.exception_handler(HTTPException)
    async def http_error(request, exc):
        return JSONResponse({"error": exc.detail}, status_code=exc.status_code)

    # ------------------------------------------------------------ cuentas
    @app.post("/api/auth/guest", dependencies=[Depends(same_origin)])
    def guest(body: GuestIn, request: Request, response: Response):
        auth_limit.check(("guest", request.client.host))
        if not body.age_confirmed:
            raise HTTPException(400, "Debes confirmar que tienes 18 años o más")
        try:
            with db.transaction(db_path) as conn:
                user_id = accounts.create_guest(conn, ip_of(request), accounts_per_connection_day)
                audit.log(conn, "auth.guest", actor_user_id=user_id, ip=ip_of(request))
        except accounts.AuthError as exc:
            log("auth.guest_refused", request, details={"reason": str(exc)})
            raise HTTPException(429, str(exc))
        start_session(response, user_id)
        with db.connect(db_path) as conn:
            return me_payload(_user(conn, user_id))

    @app.post("/api/auth/register", dependencies=[Depends(same_origin)])
    def register(body: RegisterIn, request: Request, response: Response):
        auth_limit.check(("register", request.client.host))
        if not body.age_confirmed:
            raise HTTPException(400, "Debes confirmar que tienes 18 años o más")
        try:
            with db.transaction(db_path) as conn:
                user_id = accounts.register(conn, body.username, body.password, ip_of(request), accounts_per_connection_day)
                audit.log(conn, "auth.register", actor_user_id=user_id, ip=ip_of(request))
        except accounts.AuthError as exc:
            if "demasiadas" in str(exc):
                log("auth.register_refused", request, details={"reason": str(exc)})
                raise HTTPException(429, str(exc))
            raise HTTPException(400, str(exc))
        start_session(response, user_id)
        with db.connect(db_path) as conn:
            return me_payload(_user(conn, user_id))

    @app.post("/api/auth/login", dependencies=[Depends(same_origin)])
    def login(body: LoginIn, request: Request, response: Response):
        auth_limit.check(("login", request.client.host))
        auth_limit.check(("login-user", body.username.lower()))
        try:
            with db.connect(db_path) as conn:
                user_id = accounts.login(conn, body.username, body.password)
        except accounts.AuthError as exc:
            log("auth.login_failed", request, details={"username": body.username[:20]})
            raise HTTPException(401, str(exc))
        check_banned(user_id)
        log("auth.login", request, actor_user_id=user_id)
        start_session(response, user_id)
        with db.connect(db_path) as conn:
            return me_payload(_user(conn, user_id))

    @app.post("/api/auth/logout", dependencies=[Depends(same_origin)])
    def logout(request: Request, response: Response):
        with db.transaction(db_path) as conn:
            user = accounts.user_for_token(conn, request.cookies.get(COOKIE))
            accounts.end_session(conn, request.cookies.get(COOKIE))
            if user:
                audit.log(conn, "auth.logout", actor_user_id=user["id"], ip=ip_of(request))
        response.delete_cookie(COOKIE)
        return {"ok": True}

    @app.get("/api/me")
    def me(user=Depends(current_user)):
        return me_payload(user)

    # ------------------------------------------------------------ cartera (solo la propia)
    @app.get("/api/wallet")
    def wallet(user=Depends(current_user)):
        with db.connect(db_path) as conn:
            return {"balance": ledger.balance(conn, user["id"]), "entries": ledger.history(conn, user["id"])}

    @app.post("/api/wallet/daily", dependencies=[Depends(same_origin)])
    def daily(user=Depends(current_user)):
        # idempotente: reintentar no acredita dos veces y devuelve el mismo estado (credited=False y la próxima hora)
        with db.transaction(db_path) as conn:
            claim = ledger.claim_daily_at(conn, user["id"])
            if claim["credited"]:
                audit.log(conn, "wallet.daily_bonus", actor="user", actor_user_id=user["id"],
                          details={"amount": claim["amount"]})
        return {**me_payload(user), "daily": claim}

    @app.post("/api/wallet/rescue", dependencies=[Depends(same_origin)])
    def rescue(user=Depends(current_user)):
        if registry.table_of(user["id"]):
            raise HTTPException(400, "Levántate de la mesa para pedir el rescate: cuentan también las fichas de la mesa")
        try:
            with db.transaction(db_path) as conn:
                credited = ledger.claim_rescue(conn, user["id"])
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        if not credited:
            raise HTTPException(400, "Ya has usado el rescate de hoy")
        return me_payload(user)

    # ------------------------------------------------------------ rueda de premios (fichas virtuales)
    @app.get("/api/wheel")
    def wheel_status(user=Depends(current_user)):
        with db.connect(db_path) as conn:
            return {**wheel.status(conn, user["id"]), "disclosure": wheel.DISCLOSURE}

    @app.post("/api/wheel/spin", dependencies=[Depends(same_origin)])
    def wheel_spin(body: SpinIn, user=Depends(current_user)):
        action_limit.check(("wheel", user["id"]))
        try:
            with db.transaction(db_path) as conn:
                result = wheel.spin(conn, user["id"], body.request_id)
        except wheel.Cooldown as exc:
            return JSONResponse(status_code=409, content={"error": str(exc), "next_at": exc.next_at})
        except wheel.WheelError as exc:
            raise HTTPException(400, str(exc))
        return {**me_payload(user), "spin": result}

    @app.post("/api/tables/tip", dependencies=[Depends(same_origin)])
    def tip(body: SpinIn, user=Depends(current_user)):
        """Propina de 10 fichas virtuales al crupier de tu mesa (sale de tu cartera, no de tus fichas en juego)."""
        action_limit.check(("tip", user["id"]))
        if not wheel.REQUEST_ID.match(body.request_id):
            raise HTTPException(400, "Identificador de propina no válido")
        table = registry.table_of(user["id"])
        if table is None:
            raise HTTPException(409, "Siéntate en una mesa para dar propina al crupier")
        try:
            with db.transaction(db_path) as conn:
                charged = ledger.tip_dealer(conn, user["id"], body.request_id)
                if charged:
                    audit.log(conn, "wallet.dealer_tip", actor="user", actor_user_id=user["id"],
                              details={"table": table.id, "chips": ledger.DEALER_TIP})
        except ledger.InsufficientChips:
            raise HTTPException(400, f"Necesitas al menos {ledger.DEALER_TIP} fichas en tu cartera para dar propina")
        return {**me_payload(user), "tip": {"chips": ledger.DEALER_TIP, "charged": charged}}

    # ------------------------------------------------------------ tienda
    @app.get("/api/store")
    def store(user=Depends(current_user)):
        with db.connect(db_path) as conn:
            return economy.store_view(conn, user["id"], payments.enabled())

    @app.post("/api/store/cosmetics/{item_id}/buy", dependencies=[Depends(same_origin)])
    def buy(item_id: str, user=Depends(current_user)):
        action_limit.check(("buy", user["id"]))
        try:
            with db.transaction(db_path) as conn:
                economy.buy_cosmetic(conn, user["id"], item_id)
        except (economy.StoreError, ledger.InsufficientChips) as exc:
            raise HTTPException(400, str(exc))
        with db.connect(db_path) as conn:
            return economy.store_view(conn, user["id"], payments.enabled())

    @app.post("/api/store/equip", dependencies=[Depends(same_origin)])
    def equip(body: EquipIn, user=Depends(current_user)):
        try:
            with db.transaction(db_path) as conn:
                economy.equip(conn, user["id"], body.slot, body.item_id)
        except economy.StoreError as exc:
            raise HTTPException(400, str(exc))
        registry.refresh_player(with_cosmetics(user))  # el avatar de la tienda también se ve al momento en la mesa
        with db.connect(db_path) as conn:
            return economy.store_view(conn, user["id"], payments.enabled())

    @app.post("/api/store/checkout", dependencies=[Depends(same_origin)])
    def checkout(body: CheckoutIn, request: Request, user=Depends(current_user)):
        if not payments.enabled():
            raise HTTPException(403, "La compra de fichas con dinero está desactivada")
        action_limit.check(("checkout", user["id"]))
        provider = payment_provider or payments.StripeCheckout(os.environ.get("STRIPE_SECRET_KEY"))
        base = str(request.base_url).rstrip("/")
        try:
            return payments.start_checkout(db_path, user["id"], body.pack_id, provider,
                                           f"{base}/sala/#/tienda?pago=ok", f"{base}/sala/#/tienda?pago=cancelado")
        except payments.PaymentError as exc:
            raise HTTPException(400, str(exc))

    @app.post("/api/payments/webhook")
    async def webhook(request: Request):
        # sin cookie ni Origin: lo llama el proveedor. La firma es la única prueba de que el aviso es auténtico.
        if not payments.enabled():
            raise HTTPException(404, "No encontrado")
        payload = await request.body()
        try:
            event = payments.verify_signature(payload, request.headers.get("stripe-signature", ""),
                                              os.environ.get("STRIPE_WEBHOOK_SECRET", ""))
        except payments.PaymentError as exc:
            raise HTTPException(400, str(exc))
        result = await asyncio.to_thread(payments.handle_event, db_path, event)
        return {"result": result}

    @app.get("/api/me/profile")
    def my_profile(request: Request, user=Depends(current_user)):
        with db.connect(db_path) as conn:
            return {**profile.get(conn, user["id"]), "dev_tools": devtools.enabled(request.client and request.client.host)}

    # solo desarrollo (POKER_DEV_TOOLS=1 y desde el propio ordenador): si no, la ruta no existe (404)
    @app.post("/api/dev/test-account", dependencies=[Depends(same_origin)])
    def dev_test_account(request: Request, user=Depends(current_user)):
        if not devtools.enabled(request.client and request.client.host):
            raise HTTPException(404, "Not Found")
        with db.transaction(db_path) as conn:
            devtools.set_test_account(conn, user["id"])
            return profile.get(conn, user["id"])

    @app.get("/api/dev/status")
    def dev_status(request: Request):
        if not devtools.enabled(request.client and request.client.host):
            raise HTTPException(404, "Not Found")
        return {"enabled": True}

    # botón «Desarrollo» de la pantalla de entrada: entra en la cuenta de pruebas con nivel 101 y saldo de pruebas
    @app.post("/api/dev/login", dependencies=[Depends(same_origin)])
    def dev_login(body: GuestIn, request: Request, response: Response):
        if not devtools.enabled(request.client and request.client.host):
            raise HTTPException(404, "Not Found")
        if not body.age_confirmed:
            raise HTTPException(400, "Debes confirmar que tienes 18 años o más")
        try:
            with db.transaction(db_path) as conn:
                user_id = devtools.dev_account(conn)
        except accounts.AuthError as exc:
            raise HTTPException(409, str(exc))
        start_session(response, user_id)
        with db.connect(db_path) as conn:
            return me_payload(_user(conn, user_id))

    @app.put("/api/me/profile", dependencies=[Depends(same_origin)])
    def edit_profile(body: ProfileIn, user=Depends(current_user)):
        action_limit.check(("profile", user["id"]))
        try:
            with db.transaction(db_path) as conn:
                profile.update(conn, user["id"], display_name=body.display_name,
                               avatar=body.avatar or None, clear_avatar=body.avatar == "")
                audit.log(conn, "profile.update", actor="user", actor_user_id=user["id"],
                          details={k: v for k, v in body.model_dump().items() if v is not None})
                out = profile.get(conn, user["id"])
        except profile.ProfileError as exc:
            raise HTTPException(400, str(exc))
        registry.refresh_player(with_cosmetics({**user, "display_name": out["display_name"], "avatar": out["avatar"]}))
        return out

    @app.get("/api/me/hands")
    def my_hands(user=Depends(current_user), limit: int = 50):
        limit = max(1, min(limit, 200))
        with db.connect(db_path) as conn:
            rows = conn.execute(
                "SELECT h.id, h.table_id, h.hand_no, h.variant, h.mode, h.played_at, hp.net, hp.seat FROM hand_players hp"
                " JOIN hands h ON h.id = hp.hand_id WHERE hp.user_id = ? ORDER BY h.id DESC LIMIT ?",
                (user["id"], limit)).fetchall()
        return {"hands": [dict(r) for r in rows]}

    # ------------------------------------------------------------ lobby y mesas
    @app.get("/api/lobby")
    def get_lobby(user=Depends(current_user)):
        out = registry.lobby()
        table = registry.table_of(user["id"])
        for t in out["tables"]:
            t["you_are_seated"] = bool(table and table.catalog["id"] == t["id"])
        with db.connect(db_path) as conn:
            out["player_level"] = profile.level_of(conn, user["id"])  # para pintar los candados; el servidor vuelve a mirarlo al entrar
        return out

    @app.post("/api/tables/{catalog_id}/join", dependencies=[Depends(same_origin)])
    def join(catalog_id: str, body: JoinIn, user=Depends(current_user)):
        action_limit.check(("join", user["id"]))
        try:
            table = registry.join_cash(with_cosmetics(user), catalog_id, body.buy_in)
        except InsufficientChips as exc:
            raise HTTPException(400, str(exc))
        log("table.join", actor_user_id=user["id"], table_id=table.id, details={"buy_in": body.buy_in})
        return registry.view_for(table, user["id"])

    @app.post("/api/sitgo/{catalog_id}/register", dependencies=[Depends(same_origin)])
    def sitgo_register(catalog_id: str, user=Depends(current_user)):
        action_limit.check(("join", user["id"]))
        try:
            table = registry.register_sitgo(with_cosmetics(user), catalog_id)
        except InsufficientChips as exc:
            raise HTTPException(400, str(exc))
        log("sitgo.register", actor_user_id=user["id"], table_id=table.id)
        return registry.view_for(table, user["id"])

    @app.post("/api/tables/leave", dependencies=[Depends(same_origin)])
    def leave(user=Depends(current_user)):
        table = registry.table_of(user["id"])
        status = registry.leave(user)
        log("table.leave", actor_user_id=user["id"], table_id=table.id if table else None, details={"status": status})
        return {"status": status}

    # ------------------------------------------------------------ denuncias y bloqueos
    @app.post("/api/reports", dependencies=[Depends(same_origin)])
    def create_report(body: ReportIn, user=Depends(current_user)):
        report_limit.check(("report", user["id"]))
        table = registry.table_of(user["id"])
        try:
            with db.transaction(db_path) as conn:
                rid = moderation.report(conn, user["id"], body.target_user_id, body.reason, body.details,
                                        body.message_id, table.id if table else None)
        except moderation.ModerationError as exc:
            raise HTTPException(400, str(exc))
        return {"report_id": rid, "message": "Denuncia recibida. La revisará un moderador."}

    @app.get("/api/blocks")
    def list_blocks(user=Depends(current_user)):
        with db.connect(db_path) as conn:
            return {"blocked": sorted(moderation.blocked_by(conn, user["id"]))}

    @app.post("/api/blocks", dependencies=[Depends(same_origin)])
    def add_block(body: BlockIn, user=Depends(current_user)):
        try:
            with db.transaction(db_path) as conn:
                moderation.block(conn, user["id"], body.user_id)
        except moderation.ModerationError as exc:
            raise HTTPException(400, str(exc))
        return list_blocks(user)

    @app.delete("/api/blocks/{other_id}", dependencies=[Depends(same_origin)])
    def remove_block(other_id: int, user=Depends(current_user)):
        with db.transaction(db_path) as conn:
            moderation.unblock(conn, user["id"], other_id)
        return list_blocks(user)

    # ------------------------------------------------------------ monitorización
    @app.get("/healthz")
    def healthz():
        """Para el monitor de disponibilidad: sin datos personales."""
        with db.connect(db_path) as conn:
            version = conn.execute("PRAGMA user_version").fetchone()[0]
        running = sum(1 for t in list(registry.tables.values()) if t.status not in ("finished", "closed"))
        return {"status": "ok", "schema_version": version, "expected_schema": db.SCHEMA_VERSION,
                "tables_running": running, "uptime_s": round(time.monotonic() - started_at)}

    @app.get("/api/tables/current")
    def current(user=Depends(current_user)):
        table = registry.table_of(user["id"])
        return registry.view_for(table, user["id"]) if table else {"started": False}

    @app.post("/api/tables/action", dependencies=[Depends(same_origin)])
    def http_action(body: ActionIn, user=Depends(current_user)):
        action_limit.check(("act", user["id"]))
        registry.act(user, body.action_id, body.action, body.amount)
        return {"ok": True}

    @app.post("/api/tables/next", dependencies=[Depends(same_origin)])
    def next_hand(user=Depends(current_user)):
        """«Siguiente mano»: acorta la pausa del resultado cuando todas las personas sentadas lo piden."""
        action_limit.check(("act", user["id"]))
        table = registry.table_of(user["id"])
        return {"ok": bool(table and table.vote_next(user["id"]))}

    @app.post("/api/tables/rebuy", dependencies=[Depends(same_origin)])
    def rebuy(user=Depends(current_user)):
        """Cash, sin fichas: recompra el buy-in de entrada (o lo que alcance). Las fichas llegan para la siguiente mano."""
        action_limit.check(("act", user["id"]))
        return {"ok": True, "amount": registry.rebuy(user)}

    @app.post("/api/tables/auto_reload", dependencies=[Depends(same_origin)])
    def auto_reload(body: AutoReloadIn, user=Depends(current_user)):
        action_limit.check(("act", user["id"]))
        registry.set_auto_reload(user, body.on)
        return {"ok": True}

    # ------------------------------------------------------------ tiempo real
    async def push(table_id, only_user=None):
        table = registry.tables.get(table_id)
        users = [only_user] if only_user else registry.viewers(table_id)
        for uid in users:
            if not sockets.get(uid):
                continue
            mine = registry.table_of(uid)
            payload = registry.view_for(mine, uid) if mine else {"started": False}  # ya no está sentado: al lobby
            for ws in list(sockets[uid]):
                try:
                    await ws.send_json({"type": "state", **payload})
                except Exception:
                    sockets[uid].discard(ws)

    def notifier(table_id, user_id=None):
        loop = loop_ref.get("loop")
        if loop and not loop.is_closed():
            loop.call_soon_threadsafe(lambda: asyncio.ensure_future(push(table_id, user_id)))

    registry.notifier = notifier

    @app.websocket("/ws")
    async def ws_endpoint(ws: WebSocket):
        origin = ws.headers.get("origin")
        if origin and urlparse(origin).netloc != ws.headers.get("host"):
            await ws.close(code=4403)
            return
        with db.connect(db_path) as conn:
            user = accounts.user_for_token(conn, ws.cookies.get(COOKIE))
        if not user:
            await ws.close(code=4401)
            return
        with db.connect(db_path) as conn:
            if moderation.sanctions(conn, user["id"])["banned"]:
                await ws.close(code=4403)
                return
        await ws.accept()
        sockets[user["id"]].add(ws)  # varias pestañas o una reconexión: todas reciben la mesa
        try:
            table = registry.table_of(user["id"])
            await ws.send_json({"type": "state", **(registry.view_for(table, user["id"]) if table else {"started": False})})
            while True:
                raw = await ws.receive_json()
                try:
                    ws_limit.check(("ws", user["id"]))
                    with db.connect(db_path) as conn:  # una suspensión surte efecto en el siguiente mensaje
                        if moderation.sanctions(conn, user["id"])["banned"]:
                            await asyncio.to_thread(registry.leave, user)
                            await ws.close(code=4403)
                            return
                    if isinstance(raw, dict) and raw.get("type") == "reaction":
                        chat_limit.check(("chat", user["id"]))  # 5 reacciones cada 10 s por persona
                        msg = ReactionIn.model_validate(raw)
                        await asyncio.to_thread(registry.react, user, msg.key)
                        continue
                    if isinstance(raw, dict) and raw.get("type") == "gift":
                        gift_limit.check(("gift", user["id"]))  # 3 regalos cada 10 s por persona
                        msg = GiftIn.model_validate(raw)
                        gid = await asyncio.to_thread(registry.gift, user, msg.to_seat, msg.key, msg.request_id)
                        with db.connect(db_path) as conn:  # el regalo se paga de la cartera: el saldo nuevo, a quien lo envió
                            await ws.send_json({"type": "gift_sent", "key": msg.key, "request_id": msg.request_id,
                                                "charged": gid is not None, "price": ledger.GIFT_PRICE,
                                                "balance": ledger.balance(conn, user["id"])})
                        continue
                    msg = ActionIn.model_validate(raw)
                    if msg.type != "action":
                        raise GameError("Mensaje desconocido")
                    await asyncio.to_thread(registry.act, user, msg.action_id, msg.action, msg.amount)
                except (GameError, ValidationError, HTTPException) as exc:
                    detail = exc.detail if isinstance(exc, HTTPException) else (
                        "Mensaje no válido" if isinstance(exc, ValidationError) else str(exc))
                    await ws.send_json({"type": "error", "error": detail,
                                        "stale": isinstance(exc, TurnError)})
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            sockets[user["id"]].discard(ws)

    # ------------------------------------------------------------ web del jugador
    app.mount("/sala", StaticFiles(directory=SALA, html=True), name="sala")

    @app.middleware("http")
    async def revalidate_static(request, call_next):
        response = await call_next(request)
        # sin marcos de otros sitios (clickjacking sobre los botones de la mesa) y sin scripts ajenos
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
            "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "same-origin"
        if request.url.path.startswith("/sala"):  # tras actualizar la sala, nadie se queda con CSS/JS viejos
            response.headers["Cache-Control"] = "no-cache"
        return response

    @app.get("/")
    def root():
        return RedirectResponse("/sala/")

    return app


def _user(conn, user_id):
    row = conn.execute("SELECT id, username, display_name, is_guest, avatar FROM users WHERE id = ?", (user_id,)).fetchone()
    return {"id": row["id"], "username": row["username"], "display_name": row["display_name"],
            "is_guest": bool(row["is_guest"]), "avatar": row["avatar"]}
