"""SQLite veritabanı: kullanıcılar, oturumlar, giriş kodları, olaylar (istatistik) ve panel ayarları.

Her iş parçacığı kendi bağlantısını kullanır; WAL kipi eşzamanlı okuma/yazmayı güvenli kılar.
"""
from contextlib import contextmanager
import json
import os
import sqlite3
import threading
import time

from . import ayarlar

_local = threading.local()
_init_lock = threading.Lock()
_db_file = ayarlar.DB_FILE


def _chmod_quiet(path, mode):
    try:
        if os.path.exists(path):
            os.chmod(path, mode)
    except OSError:
        pass


def _secure_db_files(db_path):
    parent = os.path.dirname(os.path.abspath(db_path))
    if parent == os.path.abspath(ayarlar.DATA_DIR):
        _chmod_quiet(parent, 0o700)
    for suffix in ("", "-wal", "-shm"):
        _chmod_quiet(db_path + suffix, 0o600)

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY,
  email TEXT NOT NULL UNIQUE,          -- admin hesabı için kullanıcı adı ("admin")
  name TEXT NOT NULL DEFAULT '',
  pw_hash TEXT,                        -- yalnızca admin hesabında
  google_sub TEXT UNIQUE,
  role TEXT NOT NULL DEFAULT 'user' CHECK (role IN ('user', 'admin')),
  must_change INTEGER NOT NULL DEFAULT 0,
  disabled INTEGER NOT NULL DEFAULT 0,
  created REAL NOT NULL,
  last_login REAL
);
CREATE TABLE IF NOT EXISTS sessions (
  token_hash TEXT PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  created REAL NOT NULL,
  expires REAL NOT NULL,
  ip TEXT, ua TEXT
);
CREATE TABLE IF NOT EXISTS login_codes (
  email TEXT PRIMARY KEY,
  code_hash TEXT NOT NULL,
  expires REAL NOT NULL,
  attempts INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS events (
  id INTEGER PRIMARY KEY,
  ts REAL NOT NULL,
  kind TEXT NOT NULL,
  user_id INTEGER,
  data TEXT NOT NULL DEFAULT '{}'
);
CREATE INDEX IF NOT EXISTS events_kind_ts ON events(kind, ts);
CREATE TABLE IF NOT EXISTS settings (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL
);
"""


def use_file(path):
    """Testler için farklı bir veritabanı dosyası kullan."""
    global _db_file
    _db_file = path
    _local.__dict__.clear()


def conn():
    c = getattr(_local, "conn", None)
    if c is None or getattr(_local, "file", None) != _db_file:
        os.makedirs(os.path.dirname(_db_file), exist_ok=True)
        c = sqlite3.connect(_db_file, timeout=15)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("PRAGMA foreign_keys=ON")
        _secure_db_files(_db_file)
        _local.conn, _local.file = c, _db_file
    return c


@contextmanager
def transaction():
    """Atomik IMMEDIATE işlem: eşzamanlı yazma yarışlarını (ör. OTP deneme sayacı) önler."""
    c = conn()
    c.execute("BEGIN IMMEDIATE")
    try:
        yield c
        c.commit()
    except BaseException:
        c.rollback()
        raise


def q(sql, args=()):
    return conn().execute(sql, args).fetchall()


def q1(sql, args=()):
    return conn().execute(sql, args).fetchone()


def ex(sql, args=()):
    c = conn()
    with c:
        return c.execute(sql, args).lastrowid


def init():
    from . import guvenlik
    with _init_lock:
        c = conn()
        c.executescript(SCHEMA)
        _secure_db_files(_db_file)
        if not q1("SELECT 1 FROM users WHERE role='admin'"):
            # İlk kurulum: admin / admin. İlk girişte şifre değiştirmek zorunludur.
            ex("INSERT INTO users(email, name, pw_hash, role, must_change, created) VALUES (?,?,?,?,?,?)",
               ("admin", "Yönetici", guvenlik.hash_password("admin"), "admin", 1, time.time()))
        ex("DELETE FROM sessions WHERE expires < ?", (time.time(),))
        ex("DELETE FROM login_codes WHERE expires < ?", (time.time(),))


# ---------------------------------------------------------------- Ayarlar
_settings_cache = {}
_settings_lock = threading.Lock()


def setting(key, default=None):
    with _settings_lock:
        if (_db_file, key) in _settings_cache:
            return _settings_cache[(_db_file, key)]
    row = q1("SELECT value FROM settings WHERE key=?", (key,))
    val = json.loads(row["value"]) if row else default
    with _settings_lock:
        _settings_cache[(_db_file, key)] = val
    return val


def set_setting(key, value):
    ex("INSERT INTO settings(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
       (key, json.dumps(value, ensure_ascii=False)))
    with _settings_lock:
        _settings_cache[(_db_file, key)] = value


# ---------------------------------------------------------------- Olaylar
def log_event(kind, user_id=None, **data):
    try:
        ex("INSERT INTO events(ts, kind, user_id, data) VALUES (?,?,?,?)",
           (time.time(), kind, user_id, json.dumps(data, ensure_ascii=False)))
    except sqlite3.Error as e:  # istatistik kaydı başarısız olsa da cevap verilmeye devam edilir
        print("  ! Olay kaydedilemedi:", e)
