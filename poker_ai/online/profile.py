"""Perfil del jugador: nombre visible, avatar de personaje, estadísticas reales y nivel.

Todo sale de la base de datos (hand_players, table_sessions, sitgo_entries, users); nada se inventa.
El nivel crece con las fichas ganadas en manos cash terminadas (la parte neta que se lleva cada mano, botes
divididos incluidos) y nunca baja: perder o gastar fichas no resta. Las fichas de Sit & Go son de torneo y no cuentan.
"""
import re

# Avatares de personaje (static/sala/avatares/<id>.webp, recortados sin fondo)
AVATARS = ("rey", "reina", "caballero", "mago", "bufon", "mercader", "tabernero", "verdugo", "dragon")

NAME_RE = re.compile(r"^[\wÀ-ÿ][\wÀ-ÿ .'-]{1,18}[\wÀ-ÿ.]$")


class ProfileError(Exception):
    pass


def level_floor(level):
    """Fichas ganadas acumuladas que hacen falta para llegar a un nivel (nivel 1 = 0)."""
    if level <= 1:
        return 0
    if level == 2:
        return 10_000
    if level <= 40:
        return 20_000 + (level - 3) * 100_000
    if level <= 100:
        return level_floor(40) + (level - 40) * 1_000_000
    return level_floor(100) + (level - 100) * 1_000_000_000


def level_for(won):
    """Nivel alcanzado con `won` fichas ganadas en total, y el tramo hasta el siguiente."""
    won = max(0, int(won or 0))
    if won < 10_000:
        level = 1
    elif won < 20_000:
        level = 2
    elif won < level_floor(40):
        level = 3 + (won - 20_000) // 100_000
    elif won < level_floor(100):
        level = 40 + (won - level_floor(40)) // 1_000_000
    else:
        level = 100 + (won - level_floor(100)) // 1_000_000_000
    return {"level": level, "won": won, "floor": level_floor(level), "next": level_floor(level + 1)}


def lifetime_won(conn, user_id):
    """Fichas ganadas en manos cash: suma de lo que se llevó en cada mano con saldo a favor (una fila por mano)."""
    return conn.execute(
        "SELECT COALESCE(SUM(hp.net), 0) FROM hand_players hp JOIN hands h ON h.id = hp.hand_id"
        " WHERE hp.user_id = ? AND hp.net > 0 AND h.mode = 'cash'", (user_id,)).fetchone()[0]


def level_of(conn, user_id):
    return level_for(lifetime_won(conn, user_id))["level"]


def stats(conn, user_id):
    row = conn.execute(
        "SELECT COUNT(*) AS played, SUM(hp.net < 0) AS lost, MAX(CASE WHEN h.mode = 'cash' THEN hp.net END) AS best"
        " FROM hand_players hp JOIN hands h ON h.id = hp.hand_id WHERE hp.user_id = ?", (user_id,)).fetchone()
    tables = conn.execute(
        "SELECT (SELECT COUNT(*) FROM table_sessions WHERE user_id = ?)"
        " + (SELECT COUNT(*) FROM sitgo_entries WHERE user_id = ? AND status IN ('playing', 'finished'))",
        (user_id, user_id)).fetchone()[0]
    # manos ganadas en el enfrentamiento final, por jugada (se apunta desde que existe la columna won_rank)
    ranks = [{"rank": r[0], "count": r[1]} for r in conn.execute(
        "SELECT won_rank, COUNT(*) FROM hand_players WHERE user_id = ? AND won_rank IS NOT NULL GROUP BY won_rank",
        (user_id,))]
    return {"hands_played": row["played"], "hands_lost": row["lost"] or 0, "tables_played": tables,
            "biggest_win": row["best"] if row["best"] and row["best"] > 0 else None, "hands_won_by_rank": ranks}


def get(conn, user_id):
    u = conn.execute("SELECT id, display_name, avatar, is_guest, created_at FROM users WHERE id = ?",
                     (user_id,)).fetchone()
    return {"display_name": u["display_name"], "avatar": u["avatar"], "is_guest": bool(u["is_guest"]),
            "registered_at": u["created_at"], "stats": stats(conn, user_id), "level": level_for(lifetime_won(conn, user_id)),
            "avatars": list(AVATARS)}


def update(conn, user_id, display_name=None, avatar=None, clear_avatar=False):
    from .tables import BOT_NAMES  # aquí: tables usa este módulo
    if display_name is not None:
        name = " ".join(display_name.split())
        if not NAME_RE.match(name):
            raise ProfileError("El nombre debe tener de 3 a 20 letras, números, espacios, puntos o guiones")
        low = name.lower()
        # nadie puede hacerse pasar por un bot de la sala ni por el crupier
        if low.startswith(("bot", "ia ", "ia_", "ai_")) or low in {n.lower() for n in BOT_NAMES} | {"crupier", "dealer"}:
            raise ProfileError("Ese nombre está reservado")
        conn.execute("UPDATE users SET display_name = ? WHERE id = ?", (name, user_id))
    if clear_avatar:
        conn.execute("UPDATE users SET avatar = NULL WHERE id = ?", (user_id,))
    elif avatar is not None:
        if avatar not in AVATARS:
            raise ProfileError("Ese avatar no existe")
        conn.execute("UPDATE users SET avatar = ? WHERE id = ?", (avatar, user_id))
