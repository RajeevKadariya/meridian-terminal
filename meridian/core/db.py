"""SQLite storage (WAL). Local-first: no account, no cloud, no telemetry."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from .models import iso

SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS http_cache (
    key TEXT PRIMARY KEY,
    provider TEXT NOT NULL,
    url TEXT NOT NULL,
    body TEXT NOT NULL,
    content_type TEXT,
    status INTEGER NOT NULL,
    fetched_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    etag TEXT,
    last_modified TEXT
);
CREATE INDEX IF NOT EXISTS idx_cache_provider ON http_cache(provider);
CREATE INDEX IF NOT EXISTS idx_cache_expires ON http_cache(expires_at);

CREATE TABLE IF NOT EXISTS provider_health (
    provider TEXT PRIMARY KEY,
    last_ok TEXT,
    last_error TEXT,
    last_error_at TEXT,
    success_count INTEGER NOT NULL DEFAULT 0,
    error_count INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS watchlists (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS watchlist_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    watchlist_id INTEGER NOT NULL REFERENCES watchlists(id) ON DELETE CASCADE,
    symbol TEXT NOT NULL,
    note TEXT,
    added_at TEXT NOT NULL,
    UNIQUE(watchlist_id, symbol)
);

CREATE TABLE IF NOT EXISTS portfolios (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    currency TEXT NOT NULL DEFAULT 'USD',
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS transactions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    portfolio_id INTEGER NOT NULL REFERENCES portfolios(id) ON DELETE CASCADE,
    symbol TEXT NOT NULL,
    side TEXT NOT NULL CHECK (side IN ('BUY', 'SELL', 'DIVIDEND')),
    quantity REAL NOT NULL,
    price REAL NOT NULL,
    fees REAL NOT NULL DEFAULT 0,
    trade_date TEXT NOT NULL,
    note TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_tx_portfolio ON transactions(portfolio_id);

CREATE TABLE IF NOT EXISTS alerts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    symbol TEXT NOT NULL,
    kind TEXT NOT NULL,
    threshold REAL NOT NULL,
    direction TEXT NOT NULL DEFAULT 'above',
    active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    triggered_at TEXT,
    last_value REAL,
    note TEXT
);

CREATE TABLE IF NOT EXISTS screens (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    criteria TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


class Database:
    def __init__(self, path: Path):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.initialize()

    def initialize(self) -> None:
        with self.connect() as conn:
            conn.executescript(SCHEMA)

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.path, timeout=30)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> int:
        with self.connect() as conn:
            cur = conn.execute(sql, params)
            return int(cur.lastrowid or 0)

    def query(self, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(sql, params).fetchall()
            return [dict(r) for r in rows]

    def query_one(self, sql: str, params: tuple[Any, ...] = ()) -> dict[str, Any] | None:
        rows = self.query(sql, params)
        return rows[0] if rows else None

    # ---- provider health -------------------------------------------------
    def record_success(self, provider: str) -> None:
        now = iso()
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO provider_health(provider, last_ok, success_count, error_count)
                VALUES(?, ?, 1, 0)
                ON CONFLICT(provider) DO UPDATE SET
                    last_ok=excluded.last_ok,
                    success_count=provider_health.success_count + 1
                """,
                (provider, now),
            )

    def record_error(self, provider: str, message: str) -> None:
        now = iso()
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO provider_health(provider, last_error, last_error_at, success_count, error_count)
                VALUES(?, ?, ?, 0, 1)
                ON CONFLICT(provider) DO UPDATE SET
                    last_error=excluded.last_error,
                    last_error_at=excluded.last_error_at,
                    error_count=provider_health.error_count + 1
                """,
                (provider, message[:500], now),
            )

    def provider_health(self) -> list[dict[str, Any]]:
        return self.query("SELECT * FROM provider_health ORDER BY provider")

    # ---- watchlists ------------------------------------------------------
    def list_watchlists(self) -> list[dict[str, Any]]:
        lists = self.query("SELECT * FROM watchlists ORDER BY name")
        for wl in lists:
            wl["items"] = self.query(
                "SELECT symbol, note, added_at FROM watchlist_items WHERE watchlist_id=? ORDER BY added_at",
                (wl["id"],),
            )
        return lists

    def create_watchlist(self, name: str) -> dict[str, Any]:
        wid = self.execute(
            "INSERT INTO watchlists(name, created_at) VALUES(?, ?)", (name, iso())
        )
        row = self.query_one("SELECT * FROM watchlists WHERE id=?", (wid,))
        assert row is not None
        row["items"] = []
        return row

    def delete_watchlist(self, wid: int) -> bool:
        with self.connect() as conn:
            cur = conn.execute("DELETE FROM watchlists WHERE id=?", (wid,))
            return cur.rowcount > 0

    def add_watchlist_item(self, wid: int, symbol: str, note: str | None = None) -> None:
        self.execute(
            "INSERT OR IGNORE INTO watchlist_items(watchlist_id, symbol, note, added_at) VALUES(?,?,?,?)",
            (wid, symbol.upper(), note, iso()),
        )

    def remove_watchlist_item(self, wid: int, symbol: str) -> bool:
        with self.connect() as conn:
            cur = conn.execute(
                "DELETE FROM watchlist_items WHERE watchlist_id=? AND symbol=?",
                (wid, symbol.upper()),
            )
            return cur.rowcount > 0

    # ---- portfolios ------------------------------------------------------
    def list_portfolios(self) -> list[dict[str, Any]]:
        return self.query("SELECT * FROM portfolios ORDER BY name")

    def create_portfolio(self, name: str, currency: str = "USD") -> dict[str, Any]:
        pid = self.execute(
            "INSERT INTO portfolios(name, currency, created_at) VALUES(?,?,?)",
            (name, currency.upper(), iso()),
        )
        row = self.query_one("SELECT * FROM portfolios WHERE id=?", (pid,))
        assert row is not None
        return row

    def delete_portfolio(self, pid: int) -> bool:
        with self.connect() as conn:
            cur = conn.execute("DELETE FROM portfolios WHERE id=?", (pid,))
            return cur.rowcount > 0

    def add_transaction(self, pid: int, payload: dict[str, Any]) -> dict[str, Any]:
        tid = self.execute(
            """
            INSERT INTO transactions(portfolio_id, symbol, side, quantity, price, fees, trade_date, note, created_at)
            VALUES(?,?,?,?,?,?,?,?,?)
            """,
            (
                pid,
                payload["symbol"].upper(),
                payload["side"].upper(),
                float(payload["quantity"]),
                float(payload["price"]),
                float(payload.get("fees", 0) or 0),
                payload["trade_date"],
                payload.get("note"),
                iso(),
            ),
        )
        row = self.query_one("SELECT * FROM transactions WHERE id=?", (tid,))
        assert row is not None
        return row

    def list_transactions(self, pid: int) -> list[dict[str, Any]]:
        return self.query(
            "SELECT * FROM transactions WHERE portfolio_id=? ORDER BY trade_date, id", (pid,)
        )

    def delete_transaction(self, tid: int) -> bool:
        with self.connect() as conn:
            cur = conn.execute("DELETE FROM transactions WHERE id=?", (tid,))
            return cur.rowcount > 0

    # ---- alerts ----------------------------------------------------------
    def list_alerts(self) -> list[dict[str, Any]]:
        return self.query("SELECT * FROM alerts ORDER BY created_at DESC")

    def create_alert(self, payload: dict[str, Any]) -> dict[str, Any]:
        aid = self.execute(
            """
            INSERT INTO alerts(symbol, kind, threshold, direction, active, created_at, note)
            VALUES(?,?,?,?,?,?,?)
            """,
            (
                payload["symbol"].upper(),
                payload["kind"],
                float(payload["threshold"]),
                payload.get("direction", "above"),
                1 if payload.get("active", True) else 0,
                iso(),
                payload.get("note"),
            ),
        )
        row = self.query_one("SELECT * FROM alerts WHERE id=?", (aid,))
        assert row is not None
        return row

    def update_alert(self, aid: int, payload: dict[str, Any]) -> dict[str, Any] | None:
        fields = []
        params: list[Any] = []
        for key in ("threshold", "direction", "active", "note", "triggered_at", "last_value"):
            if key in payload:
                fields.append(f"{key}=?")
                params.append(payload[key])
        if fields:
            params.append(aid)
            self.execute(f"UPDATE alerts SET {', '.join(fields)} WHERE id=?", tuple(params))
        return self.query_one("SELECT * FROM alerts WHERE id=?", (aid,))

    def delete_alert(self, aid: int) -> bool:
        with self.connect() as conn:
            cur = conn.execute("DELETE FROM alerts WHERE id=?", (aid,))
            return cur.rowcount > 0

    # ---- saved screens ---------------------------------------------------
    def list_screens(self) -> list[dict[str, Any]]:
        return self.query("SELECT * FROM screens ORDER BY name")

    def save_screen(self, name: str, criteria: str) -> dict[str, Any]:
        self.execute(
            """
            INSERT INTO screens(name, criteria, created_at) VALUES(?,?,?)
            ON CONFLICT(name) DO UPDATE SET criteria=excluded.criteria
            """,
            (name, criteria, iso()),
        )
        row = self.query_one("SELECT * FROM screens WHERE name=?", (name,))
        assert row is not None
        return row

    def delete_screen(self, sid: int) -> bool:
        with self.connect() as conn:
            cur = conn.execute("DELETE FROM screens WHERE id=?", (sid,))
            return cur.rowcount > 0

    # ---- settings --------------------------------------------------------
    def get_setting(self, key: str, default: str | None = None) -> str | None:
        row = self.query_one("SELECT value FROM settings WHERE key=?", (key,))
        return row["value"] if row else default

    def set_setting(self, key: str, value: str) -> None:
        self.execute(
            "INSERT INTO settings(key, value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, value),
        )
