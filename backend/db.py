# -*- coding: utf-8 -*-
from __future__ import annotations
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

DATA = Path(os.environ.get("WAXCOMB_DATA") or "/data")
DB_PATH = DATA / "waxcomb.sqlite3"

SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  username TEXT UNIQUE NOT NULL,
  password TEXT NOT NULL,
  role TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS hive_registry(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  hive_no TEXT NOT NULL, yard TEXT NOT NULL, frames REAL NOT NULL,
  status TEXT NOT NULL, note TEXT, actor TEXT, created_at TEXT, updated_at TEXT
);
CREATE TABLE IF NOT EXISTS harvest_shift(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  shift_no TEXT NOT NULL, hive_no TEXT NOT NULL, target_baum REAL NOT NULL,
  status TEXT NOT NULL, note TEXT, actor TEXT, created_at TEXT, updated_at TEXT
);
CREATE TABLE IF NOT EXISTS comb_sample(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  sample_no TEXT NOT NULL, shift_no TEXT NOT NULL, cells_pct REAL NOT NULL,
  status TEXT NOT NULL, note TEXT, actor TEXT, created_at TEXT, updated_at TEXT
);
CREATE TABLE IF NOT EXISTS extract_batch(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  extract_no TEXT NOT NULL, shift_no TEXT NOT NULL, kg REAL NOT NULL, gap_hours REAL NOT NULL,
  status TEXT NOT NULL, note TEXT, actor TEXT, created_at TEXT, updated_at TEXT
);
CREATE TABLE IF NOT EXISTS moisture_refract(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  refract_no TEXT NOT NULL, shift_no TEXT NOT NULL, brix REAL NOT NULL,
  status TEXT NOT NULL, note TEXT, actor TEXT, created_at TEXT, updated_at TEXT
);
CREATE TABLE IF NOT EXISTS adulteration_screen(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  screen_no TEXT NOT NULL, shift_no TEXT NOT NULL, flag TEXT NOT NULL,
  status TEXT NOT NULL, note TEXT, actor TEXT, created_at TEXT, updated_at TEXT
);
CREATE TABLE IF NOT EXISTS fill_batch(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  fill_no TEXT NOT NULL, shift_no TEXT NOT NULL, liters REAL NOT NULL,
  status TEXT NOT NULL, note TEXT, actor TEXT, created_at TEXT, updated_at TEXT
);
CREATE TABLE IF NOT EXISTS label_seal(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  label_no TEXT NOT NULL, fill_no TEXT NOT NULL, batch_code TEXT NOT NULL,
  status TEXT NOT NULL, note TEXT, actor TEXT, created_at TEXT, updated_at TEXT,
  block_code TEXT, block_reason TEXT, blocked_at TEXT, sealed_at TEXT, draft_imprint TEXT
);
CREATE TABLE IF NOT EXISTS label_seal_ledger(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ledger_no TEXT UNIQUE NOT NULL,
  label_id INTEGER NOT NULL, label_no TEXT NOT NULL, fill_no TEXT NOT NULL, shift_no TEXT,
  track TEXT NOT NULL DEFAULT 'formal',
  action TEXT NOT NULL, from_status TEXT, to_status TEXT,
  block_code TEXT, actor TEXT, session TEXT, detail TEXT, created_at TEXT
);
CREATE TABLE IF NOT EXISTS label_seal_shadow(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  shadow_no TEXT UNIQUE NOT NULL,
  label_id INTEGER, label_no TEXT, fill_no TEXT, shift_no TEXT,
  draft_imprint TEXT, letter_no TEXT,
  session TEXT, actor TEXT,
  attempt_status TEXT, block_code TEXT, reason TEXT,
  track TEXT NOT NULL DEFAULT 'shadow', note TEXT, created_at TEXT
);
CREATE TABLE IF NOT EXISTS label_seal_contention(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  contend_no TEXT UNIQUE NOT NULL,
  label_id INTEGER, label_no TEXT, fill_no TEXT,
  winner_session TEXT, winner_actor TEXT,
  loser_session TEXT, loser_actor TEXT,
  winner_code TEXT, loser_code TEXT, detail TEXT, created_at TEXT
);
CREATE TABLE IF NOT EXISTS audit_log(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  table_name TEXT, row_id INTEGER, action TEXT, detail TEXT, actor TEXT, created_at TEXT
);
"""

# LB-景洪-03：同窗（同一灌装批）只允许一条正式已封存轨；
# 条件更新 + 该部分唯一索引共同保证并发抢封绝不叠双份。
SEAL_SINGLE_TRACK_INDEX = (
    "CREATE UNIQUE INDEX IF NOT EXISTS ux_label_seal_one_formal_per_fill "
    "ON label_seal(fill_no) WHERE status='已封存'"
)

# 旧库平滑补列（列已存在时跳过）。
LABEL_SEAL_EXTRA_COLUMNS = [
    ("block_code", "TEXT"),
    ("block_reason", "TEXT"),
    ("blocked_at", "TEXT"),
    ("sealed_at", "TEXT"),
    ("draft_imprint", "TEXT"),
]


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def connect() -> sqlite3.Connection:
    DATA.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=8.0)
    conn.row_factory = sqlite3.Row
    # 双会话并发抢封时让 SQLite 等写锁，而不是立刻 database is locked
    conn.execute("PRAGMA busy_timeout=8000")
    return conn


def ensure_db() -> None:
    DATA.mkdir(parents=True, exist_ok=True)
    with connect() as conn:
        conn.executescript(SCHEMA)
        existing = {r["name"] for r in conn.execute("PRAGMA table_info(label_seal)").fetchall()}
        for col, decl in LABEL_SEAL_EXTRA_COLUMNS:
            if col not in existing:
                conn.execute(f"ALTER TABLE label_seal ADD COLUMN {col} {decl}")
        try:
            conn.execute(SEAL_SINGLE_TRACK_INDEX)
        except sqlite3.IntegrityError:
            # 历史脏数据已存在同 fill 双已封存时，索引建不成；
            # 服务层原子裁决仍保证新写入单轨，待脏数据清理后索引可补建。
            pass
        conn.commit()


def audit(table: str, row_id: int, action: str, detail: str, actor: str) -> None:
    with connect() as conn:
        conn.execute(
            "INSERT INTO audit_log(table_name, row_id, action, detail, actor, created_at) VALUES (?,?,?,?,?,?)",
            (table, row_id, action, detail, actor, now_iso()),
        )
        conn.commit()
