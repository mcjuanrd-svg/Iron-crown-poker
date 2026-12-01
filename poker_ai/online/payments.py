"""Compra de paquetes de fichas virtuales con dinero. DESACTIVADA por defecto.

Se activa solo con POKER_PAYMENTS_ENABLED=1, y solo debería hacerlo el dueño del producto tras revisar los
requisitos de cada mercado y tienda de apps (en apps nativas las tiendas exigen su propio sistema de compras).

Diseño:
- Pago alojado (Stripe Checkout): la tarjeta se escribe en la página del proveedor; aquí nunca hay datos de tarjeta.
- Las fichas se acreditan solo con el aviso del proveedor (webhook), con la firma verificada en el servidor; la
  página de "pago correcto" del navegador no acredita nada.
- Una sola entrega: cada evento se procesa una vez y cada pedido tiene su clave en el libro contable.
- Importe y moneda del pago deben coincidir con el pedido; si no, no se acredita.
- Reembolso: se retiran las fichas del pedido (el saldo puede quedar negativo) y el pedido queda reembolsado.
- Límite de gasto mensual por cuenta.

shortcut: probado con eventos firmados localmente; falta probarlo contra Stripe en modo test con las claves del
dueño antes de activarlo.
"""
import hashlib
import hmac
import json
import os
import time
import urllib.parse
import urllib.request
import uuid

from . import db, ledger
from .economy import PACKS

MONTHLY_LIMIT_CENTS = 10_000  # 100 € al mes por cuenta
SIGNATURE_TOLERANCE = 300     # segundos


class PaymentError(ValueError):
    pass


def enabled():
    return os.environ.get("POKER_PAYMENTS_ENABLED") == "1"


# ---------------------------------------------------------------- proveedor (Stripe Checkout)
def _urllib_post(url, data, headers):
    req = urllib.request.Request(url, data=urllib.parse.urlencode(data).encode(), headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=15) as res:
        return json.loads(res.read())


class StripeCheckout:
    API = "https://api.stripe.com/v1/checkout/sessions"

    def __init__(self, secret_key, transport=_urllib_post):
        if not secret_key:
            raise PaymentError("Falta STRIPE_SECRET_KEY")
        self.secret_key, self.transport = secret_key, transport

    def create_session(self, order, success_url, cancel_url):
        data = {
            "mode": "payment", "success_url": success_url, "cancel_url": cancel_url,
            "client_reference_id": order["id"], "metadata[order_id]": order["id"],
            "line_items[0][quantity]": 1,
            "line_items[0][price_data][currency]": order["currency"],
            "line_items[0][price_data][unit_amount]": order["amount_cents"],
            "line_items[0][price_data][product_data][name]": f"{order['chips']} fichas virtuales (sin valor de canje)",
        }
        session = self.transport(self.API, data, {"Authorization": f"Bearer {self.secret_key}",
                                                  "Idempotency-Key": order["id"]})
        return {"id": session["id"], "url": session["url"]}


def verify_signature(payload, header, secret, now=None, tolerance=SIGNATURE_TOLERANCE):
    """Comprueba la cabecera Stripe-Signature (t=...,v1=...) y devuelve el evento. PaymentError si no es válida."""
    try:
        parts = dict(item.split("=", 1) for item in header.split(","))
        timestamp = int(parts["t"])
    except (AttributeError, ValueError, KeyError):
        raise PaymentError("Firma con formato no válido")
    signatures = [v for k, v in (item.split("=", 1) for item in header.split(",")) if k == "v1"]
    expected = hmac.new(secret.encode(), f"{timestamp}.".encode() + payload, hashlib.sha256).hexdigest()
    if not any(hmac.compare_digest(expected, s) for s in signatures):
        raise PaymentError("Firma no válida")
    if abs((now or time.time()) - timestamp) > tolerance:
        raise PaymentError("Evento demasiado antiguo")
    return json.loads(payload)


def sign(payload, secret, timestamp=None):
    """Firma un evento como lo hace Stripe (para pruebas locales)."""
    timestamp = int(timestamp or time.time())
    digest = hmac.new(secret.encode(), f"{timestamp}.".encode() + payload, hashlib.sha256).hexdigest()
    return f"t={timestamp},v1={digest}"


# ---------------------------------------------------------------- pedidos y entrega
def start_checkout(db_path, user_id, pack_id, provider, success_url, cancel_url):
    if not enabled():
        raise PaymentError("La compra de fichas con dinero está desactivada")
    pack = PACKS.get(pack_id)
    if pack is None:
        raise PaymentError("Ese paquete no existe")
    with db.transaction(db_path) as conn:
        spent = conn.execute(
            "SELECT COALESCE(SUM(amount_cents), 0) FROM orders WHERE user_id = ? AND status = 'paid'"
            " AND strftime('%Y-%m', created_at) = strftime('%Y-%m', 'now')", (user_id,)).fetchone()[0]
        if spent + pack["amount_cents"] > MONTHLY_LIMIT_CENTS:
            raise PaymentError("Has alcanzado tu límite de gasto mensual")
        order = {"id": uuid.uuid4().hex, "user_id": user_id, "pack_id": pack_id, **pack}
        conn.execute("INSERT INTO orders (id, user_id, pack_id, chips, amount_cents, currency, provider, status)"
                     " VALUES (?, ?, ?, ?, ?, ?, 'stripe', 'created')",
                     (order["id"], user_id, pack_id, pack["chips"], pack["amount_cents"], pack["currency"]))
    session = provider.create_session(order, success_url, cancel_url)
    with db.transaction(db_path) as conn:
        conn.execute("UPDATE orders SET provider_ref = ? WHERE id = ?", (session["id"], order["id"]))
    return {"order_id": order["id"], "url": session["url"]}


def handle_event(db_path, event):
    """Procesa un evento ya verificado. Devuelve qué hizo: fulfilled | refunded | duplicate | ignored | rejected."""
    obj = event.get("data", {}).get("object", {})
    with db.transaction(db_path) as conn:
        if conn.execute("SELECT 1 FROM payment_events WHERE event_id = ?", (event["id"],)).fetchone():
            return "duplicate"
        conn.execute("INSERT INTO payment_events (event_id, type) VALUES (?, ?)", (event["id"], event["type"]))
        if event["type"] == "checkout.session.completed":
            return _fulfill(conn, obj)
        if event["type"] == "charge.refunded":
            return _refund(conn, obj)
    return "ignored"


def _fulfill(conn, session):
    order = conn.execute("SELECT * FROM orders WHERE provider_ref = ?", (session.get("id"),)).fetchone()
    if order is None or session.get("metadata", {}).get("order_id") != order["id"]:
        return "rejected"
    if session.get("payment_status") != "paid" or session.get("amount_total") != order["amount_cents"] \
            or str(session.get("currency", "")).lower() != order["currency"]:
        return "rejected"  # importe, moneda o estado no cuadran: no se acredita nada
    if order["status"] != "created":
        return "duplicate"
    # las fichas van a la cuenta del pedido, nunca a una cuenta que diga el evento
    ledger.post(conn, order["user_id"], order["chips"], "purchase", ref=order["id"], idem_key=f"purchase:{order['id']}")
    conn.execute("UPDATE orders SET status = 'paid', payment_ref = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                 (session.get("payment_intent"), order["id"]))
    return "fulfilled"


def _refund(conn, charge):
    order = conn.execute("SELECT * FROM orders WHERE payment_ref = ? AND payment_ref IS NOT NULL",
                         (charge.get("payment_intent"),)).fetchone()
    if order is None or order["status"] != "paid":
        return "ignored"
    ledger.post(conn, order["user_id"], -order["chips"], "purchase_refund", ref=order["id"],
                idem_key=f"refund:{order['id']}", allow_negative=True)
    conn.execute("UPDATE orders SET status = 'refunded', updated_at = CURRENT_TIMESTAMP WHERE id = ?", (order["id"],))
    return "refunded"
