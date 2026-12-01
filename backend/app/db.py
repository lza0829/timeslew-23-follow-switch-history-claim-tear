from __future__ import annotations
import sqlite3
from contextlib import contextmanager
from app.config import DB_PATH


def connect() -> sqlite3.Connection:
    # isolation_level=None -> 我们自己显式 BEGIN IMMEDIATE，保证「改跟随 + 回刷」
    # 与「写戳」这类写路径在 SQLite 上真正串行，不会出现读旧规则写新戳的半截态。
    conn = sqlite3.connect(DB_PATH, check_same_thread=False, timeout=30, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=30000")
    return conn


@contextmanager
def db():
    conn = connect()
    try:
        conn.execute("BEGIN IMMEDIATE")
    except sqlite3.OperationalError:
        # 已是事务中（理论上不会发生；executescript 会隐式提交）。
        pass
    try:
        yield conn
        if conn.in_transaction:
            conn.execute("COMMIT")
    except BaseException:
        try:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
        except sqlite3.Error:
            pass
        raise
    finally:
        conn.close()


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {r["name"] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}


def _ensure_columns(conn: sqlite3.Connection, table: str, columns: dict[str, str]) -> None:
    existing = _columns(conn, table)
    for name, ddl in columns.items():
        if name not in existing:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {ddl}")


def init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS devices (
          id INTEGER PRIMARY KEY,
          name TEXT NOT NULL,
          local_ms INTEGER NOT NULL,
          drift_ppm INTEGER NOT NULL DEFAULT 0,
          sync_state TEXT NOT NULL DEFAULT '空闲',
          note TEXT
        );
        CREATE TABLE IF NOT EXISTS sources (
          id INTEGER PRIMARY KEY,
          name TEXT NOT NULL,
          reachable INTEGER NOT NULL DEFAULT 1,
          offset_ms INTEGER NOT NULL DEFAULT 0,
          weight INTEGER NOT NULL DEFAULT 1
        );
        CREATE TABLE IF NOT EXISTS sync_tickets (
          id INTEGER PRIMARY KEY,
          device_id INTEGER NOT NULL,
          source_id INTEGER NOT NULL,
          mode TEXT NOT NULL,
          status TEXT NOT NULL DEFAULT '在途',
          target_ms INTEGER NOT NULL,
          locked_offset_ms INTEGER,
          opened_at TEXT NOT NULL,
          closed_at TEXT,
          detail TEXT,
          FOREIGN KEY(device_id) REFERENCES devices(id),
          FOREIGN KEY(source_id) REFERENCES sources(id)
        );
        CREATE TABLE IF NOT EXISTS step_runs (
          id INTEGER PRIMARY KEY,
          ticket_id INTEGER NOT NULL,
          before_ms INTEGER NOT NULL,
          after_ms INTEGER NOT NULL,
          at TEXT NOT NULL,
          result TEXT NOT NULL,
          FOREIGN KEY(ticket_id) REFERENCES sync_tickets(id)
        );
        CREATE TABLE IF NOT EXISTS slew_runs (
          id INTEGER PRIMARY KEY,
          ticket_id INTEGER NOT NULL,
          rate_ppm INTEGER NOT NULL,
          remain_ms INTEGER NOT NULL,
          at TEXT NOT NULL,
          result TEXT NOT NULL,
          FOREIGN KEY(ticket_id) REFERENCES sync_tickets(id)
        );
        CREATE TABLE IF NOT EXISTS write_stamps (
          id INTEGER PRIMARY KEY,
          device_id INTEGER NOT NULL,
          ticket_id INTEGER,
          stamp_ms INTEGER NOT NULL,
          follow TEXT NOT NULL,
          at TEXT NOT NULL,
          payload TEXT,
          original_stamp_ms INTEGER,
          old_clock_ms INTEGER,
          new_clock_ms INTEGER,
          rewritten_at TEXT,
          rewrite_count INTEGER NOT NULL DEFAULT 0,
          FOREIGN KEY(device_id) REFERENCES devices(id),
          FOREIGN KEY(ticket_id) REFERENCES sync_tickets(id)
        );
        CREATE TABLE IF NOT EXISTS drift_rows (
          id INTEGER PRIMARY KEY,
          device_id INTEGER NOT NULL,
          ticket_id INTEGER,
          status TEXT NOT NULL DEFAULT '待核',
          gap_ms INTEGER NOT NULL,
          at TEXT NOT NULL,
          note TEXT,
          FOREIGN KEY(device_id) REFERENCES devices(id)
        );
        CREATE TABLE IF NOT EXISTS align_bucket (
          id INTEGER PRIMARY KEY,
          kind TEXT NOT NULL,
          ref_id INTEGER NOT NULL,
          projection TEXT NOT NULL,
          at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS clock_rules (
          id INTEGER PRIMARY KEY CHECK (id = 1),
          default_mode TEXT NOT NULL DEFAULT '缓变',
          step_threshold_ms INTEGER NOT NULL DEFAULT 5000,
          slew_rate_ppm INTEGER NOT NULL DEFAULT 200,
          stamp_follow TEXT NOT NULL DEFAULT '跟新钟',
          stamp_history TEXT NOT NULL DEFAULT '只向后'
        );
        CREATE TABLE IF NOT EXISTS follow_switches (
          id INTEGER PRIMARY KEY,
          old_follow TEXT NOT NULL,
          new_follow TEXT NOT NULL,
          policy TEXT NOT NULL,
          started_at TEXT NOT NULL,
          snapshot TEXT NOT NULL DEFAULT '[]',
          rewritten_ids TEXT NOT NULL DEFAULT '[]',
          in_flight_ticket_ids TEXT NOT NULL DEFAULT '[]'
        );
        """
    )
    # 兼容已存在的旧库：CREATE TABLE IF NOT EXISTS 不会补列。
    _ensure_columns(
        conn,
        "clock_rules",
        {"stamp_history": "TEXT NOT NULL DEFAULT '只向后'"},
    )
    _ensure_columns(
        conn,
        "write_stamps",
        {
            "original_stamp_ms": "INTEGER",
            "old_clock_ms": "INTEGER",
            "new_clock_ms": "INTEGER",
            "rewritten_at": "TEXT",
            "rewrite_count": "INTEGER NOT NULL DEFAULT 0",
        },
    )
    # 旧行补齐快照：原始值至少等于当前落库值，避免读侧出现 NULL。
    conn.execute("UPDATE write_stamps SET original_stamp_ms = stamp_ms WHERE original_stamp_ms IS NULL")
    conn.execute("UPDATE write_stamps SET old_clock_ms = stamp_ms WHERE old_clock_ms IS NULL")
