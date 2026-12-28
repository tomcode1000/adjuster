"""The agent's working memory: SQLite on the Sprite's own durable disk.

Box holds the owner's record; this holds what the agent needs to wake up and
carry on (which Box files it has handled, which orders it is watching).
"""

from __future__ import annotations

import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

DB_PATH = Path(os.environ.get("ADJUSTER_DB", Path.home() / "adjuster" / "state.db"))

SCHEMA = """
CREATE TABLE IF NOT EXISTS files (
  file_id TEXT PRIMARY KEY, name TEXT, origin TEXT, result TEXT, at TEXT);
CREATE TABLE IF NOT EXISTS orders (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  receipt_file_id TEXT, receipt_name TEXT,
  store TEXT, item TEXT, order_no TEXT, price_paid_cents INTEGER,
  bought TEXT, delivered TEXT, window_end TEXT, url TEXT,
  status TEXT, status_seq INTEGER DEFAULT 1, created_at TEXT, updated_at TEXT);
CREATE TABLE IF NOT EXISTS mail (message_id TEXT PRIMARY KEY, result TEXT, at TEXT);
CREATE TABLE IF NOT EXISTS guests (
  code TEXT PRIMARY KEY, status TEXT, data TEXT, sender TEXT, day TEXT, ip TEXT, created_at TEXT, updated_at TEXT);
CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT, kind TEXT, text TEXT);
CREATE TABLE IF NOT EXISTS checks (
  order_id INTEGER, day TEXT, price_cents INTEGER, source TEXT, result TEXT, at TEXT,
  PRIMARY KEY (order_id, day));
"""

ORDER_FIELDS = ("receipt_file_id", "receipt_name", "store", "item", "order_no", "price_paid_cents",
                "bought", "delivered", "window_end", "url", "status")


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class State:
    def __init__(self, path: Path | str = DB_PATH):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path))
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)

    # files seen in Box (receipts read, and files the agent wrote itself)
    def file_known(self, file_id: str) -> bool:
        return self.db.execute("SELECT 1 FROM files WHERE file_id=?", (file_id,)).fetchone() is not None

    def mark_file(self, file_id: str, name: str, origin: str, result: str) -> None:
        self.db.execute("INSERT OR REPLACE INTO files VALUES (?,?,?,?,?)", (file_id, name, origin, result, now()))
        self.db.commit()

    # forwarded emails
    def mail_known(self, message_id: str) -> bool:
        return self.db.execute("SELECT 1 FROM mail WHERE message_id=?", (message_id,)).fetchone() is not None

    def mark_mail(self, message_id: str, result: str) -> None:
        self.db.execute("INSERT OR REPLACE INTO mail VALUES (?,?,?)", (message_id, result, now()))
        self.db.commit()

    # one price read per order per day: a second wake the same day changes nothing,
    # but a day the page didn't answer (no-price) is tried again on the next wake
    def checked(self, order_id: int, day: str) -> bool:
        return self.db.execute("SELECT 1 FROM checks WHERE order_id=? AND day=? AND result!='no-price'",
                               (order_id, day)).fetchone() is not None

    def add_check(self, order_id: int, day: str, cents: int | None, source: str, result: str) -> None:
        self.db.execute("INSERT OR REPLACE INTO checks VALUES (?,?,?,?,?,?)", (order_id, day, cents, source, result, now()))
        self.db.commit()

    def checks(self, order_id: int) -> list[dict]:
        return [dict(r) for r in self.db.execute("SELECT * FROM checks WHERE order_id=? ORDER BY day", (order_id,))]

    # try-it sessions (guests never touch the owner's orders)
    def add_guest(self, code: str, ip: str = "") -> None:
        self.db.execute("INSERT INTO guests (code,status,data,ip,created_at,updated_at) VALUES (?,?,?,?,?,?)",
                        (code, "waiting", "{}", ip, now(), now()))
        self.db.commit()

    def guest(self, code: str) -> dict | None:
        r = self.db.execute("SELECT * FROM guests WHERE code=?", (code,)).fetchone()
        return dict(r) if r else None

    def save_guest(self, code: str, status: str, data: str) -> None:
        self.db.execute("UPDATE guests SET status=?, data=?, updated_at=? WHERE code=?", (status, data, now(), code))
        self.db.commit()

    def guest_codes(self, status: str) -> list[str]:
        return [r[0] for r in self.db.execute("SELECT code FROM guests WHERE status=?", (status,))]

    def guest_sender(self, code: str, who: str, day: str) -> None:
        self.db.execute("UPDATE guests SET sender=?, day=? WHERE code=?", (who, day, code))
        self.db.commit()

    def guest_mail_today(self, who: str, day: str) -> int:
        return self.db.execute("SELECT count(*) FROM guests WHERE sender=? AND day=?", (who, day)).fetchone()[0]

    def guests_from_ip(self, ip: str, since: str) -> int:
        return self.db.execute("SELECT count(*) FROM guests WHERE ip=? AND created_at>=?", (ip, since)).fetchone()[0]

    # what the agent did on its own, for the activity page
    def log(self, kind: str, text: str) -> None:
        self.db.execute("INSERT INTO events (at,kind,text) VALUES (?,?,?)", (now(), kind, text))
        self.db.commit()

    def events(self, limit: int = 200) -> list[dict]:
        return [dict(r) for r in self.db.execute("SELECT * FROM events ORDER BY id DESC LIMIT ?", (limit,))]

    # orders
    def add_order(self, **f) -> int:
        cols = [k for k in ORDER_FIELDS if k in f]
        cur = self.db.execute(
            f"INSERT INTO orders ({','.join(cols)},created_at,updated_at) VALUES ({','.join('?' * len(cols))},?,?)",
            [f[k] for k in cols] + [now(), now()])
        self.db.commit()
        return cur.lastrowid

    def update_order(self, order_id: int, **f) -> None:
        cols = [k for k in ORDER_FIELDS if k in f]
        self.db.execute(f"UPDATE orders SET {','.join(k + '=?' for k in cols)}, "
                        f"status_seq=status_seq+1, updated_at=? WHERE id=?",
                        [f[k] for k in cols] + [now(), order_id])
        self.db.commit()

    def order(self, order_id: int) -> dict:
        return dict(self.db.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone())

    def find_order(self, store: str, order_no: str) -> dict | None:
        if not (store and order_no):
            return None
        r = self.db.execute("SELECT * FROM orders WHERE store=? AND lower(order_no)=lower(?) "
                            "ORDER BY id DESC LIMIT 1", (store, order_no)).fetchone()
        return dict(r) if r else None

    def orders(self, status: str | None = None) -> list[dict]:
        q, a = "SELECT * FROM orders", ()
        if status:
            q, a = q + " WHERE status=?", (status,)
        return [dict(r) for r in self.db.execute(q + " ORDER BY id", a)]
