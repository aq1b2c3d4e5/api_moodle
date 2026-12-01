import sqlite3
from datetime import datetime, timezone

from .config import get_settings

SCHEMA = """
CREATE TABLE IF NOT EXISTS macros (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  nombre TEXT NOT NULL UNIQUE,
  descripcion TEXT DEFAULT '',
  filtro_json TEXT NOT NULL,
  creado TEXT NOT NULL, actualizado TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS previews (
  id TEXT PRIMARY KEY,
  accion TEXT NOT NULL, params_json TEXT NOT NULL,
  items_json TEXT NOT NULL,
  creado TEXT NOT NULL, expira TEXT NOT NULL, usado INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS jobs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  preview_id TEXT, accion TEXT NOT NULL, params_json TEXT NOT NULL,
  estado TEXT NOT NULL,
  total INTEGER, ok INTEGER DEFAULT 0, errores INTEGER DEFAULT 0, omitidos INTEGER DEFAULT 0,
  revierte_job_id INTEGER,
  creado TEXT NOT NULL, terminado TEXT);
CREATE TABLE IF NOT EXISTS job_log (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  job_id INTEGER NOT NULL, courseid INTEGER NOT NULL, curso_nombre TEXT,
  estado TEXT NOT NULL,
  mensaje TEXT, antes_json TEXT, despues_json TEXT, ts TEXT NOT NULL);
"""


def ahora() -> str:
    return datetime.now(timezone.utc).isoformat()


def connect() -> sqlite3.Connection:
    con = sqlite3.connect(get_settings().db_file, check_same_thread=False, timeout=30)
    con.row_factory = sqlite3.Row
    return con


def init_db() -> None:
    con = connect()
    try:
        con.executescript(SCHEMA)
        cols = {r[1] for r in con.execute("PRAGMA table_info(previews)")}
        for col, tipo in (("estado", "TEXT DEFAULT 'listo'"), ("total", "INTEGER DEFAULT 0"),
                          ("hechos", "INTEGER DEFAULT 0"), ("error", "TEXT")):
            if col not in cols:
                con.execute(f"ALTER TABLE previews ADD COLUMN {col} {tipo}")
        con.commit()
    finally:
        con.close()


def get_db():
    """Dependencia FastAPI: una conexión por request."""
    con = connect()
    try:
        yield con
    finally:
        con.close()
