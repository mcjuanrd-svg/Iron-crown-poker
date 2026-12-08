"""Economía de Iron Crown Poker: fichas gratis, cosméticos y catálogo de la tienda.

Todo movimiento de fichas pasa por el libro contable (ledger.py) con una clave de idempotencia: repetir una
petición (doble clic, reintento de red) nunca cobra ni regala dos veces.
"""
from . import ledger

SLOTS = {"avatar": "Avatar", "outfit": "Atuendo", "theme": "Fieltro de mesa", "card_back": "Dorso de cartas"}
# Lo que lleva todo el mundo sin comprar nada.
# shortcut: «fieltro-pendulo» es solo el id interno (inventarios guardados); nunca se muestra, el nombre visible es «Corte Real».
DEFAULTS = {"avatar": "avatar-clasico", "outfit": "atuendo-ninguno", "theme": "fieltro-pendulo", "card_back": "dorso-reyes"}

_NOCTURNA = [  # Colección Nocturna: sueños y mente
    ("tinta", "Noche de Tinta", "Trazos de grabado y secretos de madrugada."),
    ("espejo", "Espejo Ciego", "Reflejos y máscaras: lo que ves y lo que no."),
    ("insomnio", "Insomnio & Cartas", "Velas que no se apagan y partidas hasta el alba."),
    ("subconsciente", "Subconsciente", "Tarot moderno y cartas que flotan."),
]


def _catalog():
    items = {
        "avatar-clasico": {"slot": "avatar", "name": "Clásico", "price": 0, "collection": "Básicos"},
        "atuendo-ninguno": {"slot": "outfit", "name": "Sin atuendo", "price": 0, "collection": "Básicos"},
        "fieltro-pendulo": {"slot": "theme", "name": "Corte Real (verde)", "price": 0, "collection": "Básicos"},
        "dorso-reyes": {"slot": "card_back", "name": "Reyes", "price": 0, "collection": "Básicos"},
    }
    for key, name, blurb in _NOCTURNA:
        items[f"avatar-{key}"] = {"slot": "avatar", "name": name, "price": 5_000, "collection": "Nocturna", "blurb": blurb}
        items[f"atuendo-{key}"] = {"slot": "outfit", "name": name, "price": 10_000, "collection": "Nocturna", "blurb": blurb}
        items[f"fieltro-{key}"] = {"slot": "theme", "name": name, "price": 20_000, "collection": "Nocturna", "blurb": blurb}
    for key, name, price in (("kuro", "Kuro", 15_000), ("faro", "Faro Negro", 25_000),
                             ("tregua", "Tregua", 35_000), ("vertice", "Vértice", 50_000)):
        items[f"dorso-{key}"] = {"slot": "card_back", "name": name, "price": price, "collection": "Sellos premium"}
    return items


CATALOG = _catalog()

# Paquetes de fichas: se muestran, pero solo se pueden comprar con los pagos activados (payments.py).
PACKS = {
    "bolsa": {"name": "Bolsa", "chips": 10_000, "amount_cents": 99, "currency": "eur"},
    "cofre": {"name": "Cofre", "chips": 55_000, "amount_cents": 499, "currency": "eur"},
    "arca": {"name": "Arca", "chips": 120_000, "amount_cents": 999, "currency": "eur"},
    "tesoro": {"name": "Tesoro real", "chips": 260_000, "amount_cents": 1999, "currency": "eur"},
}

def _n(n):
    return f"{n:,}".replace(",", ".")  # 10.000: solo el número, nunca las comas del texto


FREE_CHIPS_RULES = [
    f"Al crear tu cuenta o entrar como invitado recibes {_n(ledger.WELCOME_BONUS)} fichas.",
    f"Cada día (UTC) puedes recoger un bono de {_n(ledger.DAILY_BONUS)} fichas virtuales.",
    f"Si te quedas con menos de {_n(ledger.RESCUE_BELOW)} fichas, puedes pedir un rescate de "
    f"{_n(ledger.RESCUE_BONUS)} fichas una vez al día.",
    "Las fichas son virtuales: no tienen valor, no se canjean por dinero ni se transfieren a otros usuarios.",
]


class StoreError(ValueError):
    pass


def owned(conn, user_id):
    return {r[0] for r in conn.execute("SELECT item_id FROM inventory WHERE user_id = ?", (user_id,))} | {
        i for i, item in CATALOG.items() if item["price"] == 0}


def equipped(conn, user_id):
    chosen = dict(DEFAULTS)
    chosen.update({r["slot"]: r["item_id"] for r in conn.execute(
        "SELECT slot, item_id FROM equipped WHERE user_id = ?", (user_id,))})
    return chosen


def buy_cosmetic(conn, user_id, item_id):
    """Compra con fichas dentro de una transacción. Comprar dos veces lo mismo no cobra dos veces."""
    item = CATALOG.get(item_id)
    if item is None:
        raise StoreError("Ese artículo no existe")
    if item["price"] == 0 or item_id in owned(conn, user_id):
        return False
    # la clave es el artículo: un mismo cosmético solo se puede cobrar una vez por cuenta
    charged = ledger.post(conn, user_id, -item["price"], "cosmetic", ref=item_id, idem_key=f"cosmetic:{item_id}")
    conn.execute("INSERT OR IGNORE INTO inventory (user_id, item_id) VALUES (?, ?)", (user_id, item_id))
    return charged


def equip(conn, user_id, slot, item_id):
    if slot not in SLOTS:
        raise StoreError("Ese hueco no existe")
    if item_id is None:
        conn.execute("DELETE FROM equipped WHERE user_id = ? AND slot = ?", (user_id, slot))
        return
    item = CATALOG.get(item_id)
    if item is None or item["slot"] != slot:
        raise StoreError("Ese artículo no va en ese hueco")
    if item_id not in owned(conn, user_id):
        raise StoreError("Todavía no tienes ese artículo")
    conn.execute("INSERT OR REPLACE INTO equipped (user_id, slot, item_id) VALUES (?, ?, ?)", (user_id, slot, item_id))


def store_view(conn, user_id, payments_enabled):
    mine, chosen = owned(conn, user_id), equipped(conn, user_id)
    return {
        "balance": ledger.balance(conn, user_id),
        "free_chips": {**ledger.free_chips_status(conn, user_id), "rules": FREE_CHIPS_RULES},
        "slots": SLOTS,
        "items": [{"id": i, **item, "owned": i in mine, "equipped": chosen[item["slot"]] == i}
                  for i, item in CATALOG.items()],
        "equipped": chosen,
        "packs": [{"id": k, **v} for k, v in PACKS.items()],
        "payments_enabled": payments_enabled,
        "payments_note": None if payments_enabled else
        "La compra de fichas con dinero está desactivada hasta revisar los requisitos de cada mercado y tienda.",
    }
