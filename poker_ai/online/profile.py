"""Perfil del jugador: nombre visible, avatar de personaje, estadísticas reales y nivel.

Todo sale de la base de datos (hand_players, table_sessions, sitgo_entries, users); nada se inventa.
El nivel se guarda en users (level y level_progress = fichas ganadas dentro del nivel actual). Sube con lo que se
lleva de más en cada mano cash terminada (res.net: sin contar lo que puso él mismo; botes divididos incluidos) y nunca
baja: perder, gastar o comprar fichas no lo toca. Las fichas de Sit & Go son de torneo y no cuentan.
"""
import re

# Avatares de personaje (static/sala/avatares/<id>.webp, recortados sin fondo)
AVATARS = ("rey", "reina", "caballero", "mago", "bufon", "mercader", "tabernero", "verdugo", "dragon")

NAME_RE = re.compile(r"^[\wÀ-ÿ][\wÀ-ÿ .'-]{1,18}[\wÀ-ÿ.]$")


class ProfileError(Exception):
    pass


# rangos por nivel (el primero cuyo nivel mínimo se alcanza): llegar a 10, 40, 70 y 100 asciende al siguiente
RANKS = ((100, "lord"), (70, "conde"), (40, "caballero"), (10, "escudero"), (1, "paje"))
PAJE_COSTS = (100_000, 110_000, 120_000, 130_000, 140_000, 150_000, 160_000, 180_000, 200_000)  # 1→2 … 9→10


def level_cost(level):
    """Fichas que hay que ganar dentro de `level` para subir al siguiente."""
    if level < 10:
        return PAJE_COSTS[max(level, 1) - 1]
    if level < 40:
        return 230_000 + (level - 10) * 30_000         # Escudero: 10→11 son 230.000 y cada nivel +30.000
    if level < 70:
        return level_cost(39) + (level - 39) * 40_000  # Caballero: +40.000 por nivel
    return level_cost(69) + (level - 69) * 50_000      # Conde y Lord (sin tope de nivel): +50.000 por nivel


def rank_of(level):
    return next(name for floor, name in RANKS if level >= floor)


def advance(level, progress):
    """Sube los niveles completos que pague `progress`; lo que sobra queda como progreso del nuevo nivel."""
    level, progress = max(1, int(level)), max(0, int(progress))
    while progress >= level_cost(level):
        progress -= level_cost(level)
        level += 1
    return level, progress


def level_info(conn, user_id):
    row = conn.execute("SELECT level, level_progress FROM users WHERE id = ?", (user_id,)).fetchone()
    level, progress = advance(row["level"], row["level_progress"])
    return {"level": level, "rank": rank_of(level), "progress": progress, "cost": level_cost(level)}


def level_of(conn, user_id):
    return level_info(conn, user_id)["level"]


def add_winnings(conn, user_id, chips):
    """Suma lo ganado en una mano cash (en la misma transacción que la mano) y devuelve el nivel resultante."""
    if chips > 0:
        row = conn.execute("SELECT level, level_progress FROM users WHERE id = ?", (user_id,)).fetchone()
        level, progress = advance(row["level"], row["level_progress"] + chips)
        conn.execute("UPDATE users SET level = ?, level_progress = ? WHERE id = ?", (level, progress, user_id))
    return level_of(conn, user_id)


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
            "registered_at": u["created_at"], "stats": stats(conn, user_id), "level": level_info(conn, user_id),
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
