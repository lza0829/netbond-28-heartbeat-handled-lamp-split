from __future__ import annotations
import sqlite3
from contextlib import contextmanager
from app.config import DB_PATH


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, check_same_thread=False, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA busy_timeout=30000")
    return conn


@contextmanager
def db():
    conn = connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {r["name"] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}


def _ensure_columns(conn: sqlite3.Connection) -> None:
    """旧库向前兼容：缺列则补列（不重建表、不动存量行）。"""
    if "online_lamps" in {r["name"] for r in conn.execute("PRAGMA table_info(online_lamps)").fetchall()}:
        if "lamp_seq" not in _columns(conn, "online_lamps"):
            conn.execute("ALTER TABLE online_lamps ADD COLUMN lamp_seq INTEGER NOT NULL DEFAULT 0")
    if "join_rules" not in {r["name"] for r in conn.execute("PRAGMA table_info(join_rules)").fetchall()}:
        return
    cols = _columns(conn, "join_rules")
    if "hb_sec" not in cols:
        conn.execute("ALTER TABLE join_rules ADD COLUMN hb_sec INTEGER NOT NULL DEFAULT 30")
    if "hb_timeout_arm" not in cols:
        conn.execute("ALTER TABLE join_rules ADD COLUMN hb_timeout_arm TEXT NOT NULL DEFAULT '自动熄'")


def init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS devices (
          id INTEGER PRIMARY KEY,
          name TEXT NOT NULL,
          serial TEXT NOT NULL UNIQUE,
          join_state TEXT NOT NULL DEFAULT '待入网',
          note TEXT
        );
        CREATE TABLE IF NOT EXISTS join_sessions (
          id INTEGER PRIMARY KEY,
          device_id INTEGER NOT NULL,
          status TEXT NOT NULL DEFAULT '开闸中',
          window_sec INTEGER NOT NULL DEFAULT 120,
          opened_at TEXT NOT NULL,
          closed_at TEXT,
          detail TEXT,
          FOREIGN KEY(device_id) REFERENCES devices(id)
        );
        CREATE TABLE IF NOT EXISTS credentials (
          id INTEGER PRIMARY KEY,
          device_id INTEGER NOT NULL,
          session_id INTEGER,
          ssid TEXT NOT NULL,
          token_ver INTEGER NOT NULL DEFAULT 1,
          status TEXT NOT NULL DEFAULT '有效',
          issued_at TEXT NOT NULL,
          revoked_at TEXT,
          FOREIGN KEY(device_id) REFERENCES devices(id),
          FOREIGN KEY(session_id) REFERENCES join_sessions(id)
        );
        CREATE TABLE IF NOT EXISTS handshake_steps (
          id INTEGER PRIMARY KEY,
          session_id INTEGER NOT NULL,
          step_no INTEGER NOT NULL,
          result TEXT NOT NULL,
          at TEXT NOT NULL,
          detail TEXT,
          FOREIGN KEY(session_id) REFERENCES join_sessions(id)
        );
        CREATE TABLE IF NOT EXISTS rollback_marks (
          id INTEGER PRIMARY KEY,
          session_id INTEGER NOT NULL,
          kind TEXT NOT NULL,
          at TEXT NOT NULL,
          note TEXT,
          FOREIGN KEY(session_id) REFERENCES join_sessions(id)
        );
        CREATE TABLE IF NOT EXISTS online_lamps (
          id INTEGER PRIMARY KEY,
          device_id INTEGER NOT NULL UNIQUE,
          lamp TEXT NOT NULL DEFAULT '熄',
          updated_at TEXT NOT NULL,
          lamp_seq INTEGER NOT NULL DEFAULT 0,
          FOREIGN KEY(device_id) REFERENCES devices(id)
        );
        CREATE TABLE IF NOT EXISTS rotate_jobs (
          id INTEGER PRIMARY KEY,
          device_id INTEGER NOT NULL,
          old_cred_id INTEGER,
          new_cred_id INTEGER,
          status TEXT NOT NULL DEFAULT '在途',
          at TEXT NOT NULL,
          detail TEXT,
          FOREIGN KEY(device_id) REFERENCES devices(id)
        );
        CREATE TABLE IF NOT EXISTS verify_proj (
          id INTEGER PRIMARY KEY,
          kind TEXT NOT NULL,
          ref_id INTEGER NOT NULL,
          projection TEXT NOT NULL,
          at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS join_rules (
          id INTEGER PRIMARY KEY CHECK (id = 1),
          window_sec INTEGER NOT NULL DEFAULT 120,
          contend TEXT NOT NULL DEFAULT '互斥拒开',
          rollback_default TEXT NOT NULL DEFAULT '收回凭证',
          rotate_policy TEXT NOT NULL DEFAULT '旧证即废',
          hb_sec INTEGER NOT NULL DEFAULT 30,
          hb_timeout_arm TEXT NOT NULL DEFAULT '自动熄'
        );
        CREATE TABLE IF NOT EXISTS heartbeat_state (
          device_id INTEGER PRIMARY KEY,
          last_seen_at TEXT NOT NULL,
          hb_status TEXT NOT NULL DEFAULT '正常',
          verdict TEXT NOT NULL DEFAULT '正常在线',
          timeout_arm TEXT,
          timeout_at TEXT,
          confirmed_at TEXT,
          updated_at TEXT NOT NULL,
          FOREIGN KEY(device_id) REFERENCES devices(id)
        );
        CREATE TABLE IF NOT EXISTS hb_watermarks (
          id INTEGER PRIMARY KEY,
          device_id INTEGER NOT NULL,
          snapshot TEXT NOT NULL,
          at TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS hb_events (
          id INTEGER PRIMARY KEY,
          device_id INTEGER NOT NULL,
          arm TEXT NOT NULL,
          outcome TEXT NOT NULL,
          conflict TEXT,
          lamp_before TEXT,
          lamp_after TEXT,
          join_before TEXT,
          join_after TEXT,
          lamp_still_on INTEGER NOT NULL DEFAULT 0,
          join_still_joined INTEGER NOT NULL DEFAULT 0,
          still_normal_online INTEGER NOT NULL DEFAULT 0,
          hb_status_after TEXT,
          verdict_after TEXT,
          watermark_id INTEGER,
          at TEXT NOT NULL
        );
        """
    )
    _ensure_columns(conn)
