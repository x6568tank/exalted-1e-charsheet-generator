"""Hosted account activity."""
from contextlib import closing
from pathlib import Path
from time import time_ns

from . import db


def open_character(path: Path, character_id: str) -> None:
    with closing(db.connect(path)) as conn, conn:
        conn.execute("""INSERT INTO character_activity(character_id, opened) VALUES (?, ?)
                        ON CONFLICT DO UPDATE SET opened=excluded.opened""", (character_id, time_ns()))


def toggle_pin(path: Path, user_id: int, character_id: str) -> bool:
    with closing(db.connect(path)) as conn, conn:
        row = conn.execute("""INSERT INTO character_activity(character_id, pinned)
                              SELECT id, 1 FROM characters WHERE owner_id=? AND id=?
                              ON CONFLICT DO UPDATE SET pinned=1-pinned RETURNING pinned""",
                           (user_id, character_id)).fetchone()
        return bool(row and row[0])


def home(path: Path, user_id: int) -> tuple[set[str], list[str], dict[str, int]]:
    with closing(db.connect(path)) as conn:
        rows = conn.execute("""SELECT character_id, opened, pinned FROM character_activity
                               JOIN characters ON characters.id=character_id
                               WHERE owner_id=? ORDER BY opened DESC""", (user_id,)).fetchall()
        played = conn.execute("""SELECT table_id, seen FROM campaign_activity WHERE user_id=?
                                 ORDER BY opened DESC""", (user_id,))
        return ({key for key, _, pin in rows if pin}, [key for key, opened, _ in rows if opened],
                dict(played))


def open_campaign(path: Path, user_id: int, table_id: str) -> tuple[str | None, str, int]:
    with closing(db.connect(path)) as conn, conn:
        return conn.execute("""INSERT INTO campaign_activity(user_id, table_id, opened)
                               VALUES (?, ?, ?) ON CONFLICT DO UPDATE SET opened=excluded.opened
                               RETURNING open_as, tab, seen""", (user_id, table_id, time_ns())).fetchone()


def remember(path: Path, user_id: int, table_id: str, *, tab: str | None = None,
             open_as: str | None = None, seen: int = 0) -> None:
    with closing(db.connect(path)) as conn, conn:
        conn.execute("""UPDATE campaign_activity SET tab=coalesce(?,tab),
                        open_as=coalesce(?,open_as), seen=max(seen,?)
                        WHERE user_id=? AND table_id=?""", (tab, open_as, seen, user_id, table_id))
