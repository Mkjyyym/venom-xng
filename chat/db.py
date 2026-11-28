"""SQLite persistence for Venom chat: users, sessions, codes, rooms, messages."""
import hashlib
import os
import secrets
import sqlite3
import threading
import time

from . import config

_local = threading.local()
_init_lock = threading.Lock()
_initialized = False

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT NOT NULL UNIQUE COLLATE NOCASE,
    username TEXT NOT NULL,
    pass_hash TEXT NOT NULL,
    verified INTEGER NOT NULL DEFAULT 0,
    color TEXT NOT NULL DEFAULT '#d10a10',
    created_at REAL NOT NULL,
    last_seen REAL NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS auth_codes (
    email TEXT NOT NULL COLLATE NOCASE,
    code_hash TEXT NOT NULL,
    purpose TEXT NOT NULL,           -- register | otp
    payload TEXT NOT NULL DEFAULT '',-- json for register (username/password)
    attempts INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL,
    expires_at REAL NOT NULL,
    PRIMARY KEY (email, purpose)
);
CREATE TABLE IF NOT EXISTS sessions (
    token TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL,
    created_at REAL NOT NULL,
    expires_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS rooms (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    is_private INTEGER NOT NULL DEFAULT 0,
    invite_code TEXT UNIQUE,
    owner_id INTEGER NOT NULL,
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS room_members (
    room_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    joined_at REAL NOT NULL,
    PRIMARY KEY (room_id, user_id)
);
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    room_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    username TEXT NOT NULL,
    color TEXT NOT NULL,
    body TEXT NOT NULL,
    deleted INTEGER NOT NULL DEFAULT 0,
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_messages_room ON messages (room_id, id);
CREATE INDEX IF NOT EXISTS idx_sessions_user ON sessions (user_id);
"""


def _connect() -> sqlite3.Connection:
    conn = getattr(_local, "conn", None)
    if conn is None:
        os.makedirs(config.DATA_DIR, exist_ok=True)
        conn = sqlite3.connect(config.DB_PATH, timeout=30)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        conn.execute("PRAGMA busy_timeout=30000")
        conn.execute("PRAGMA foreign_keys=ON")
        _local.conn = conn
    return conn


def init() -> None:
    global _initialized
    with _init_lock:
        if _initialized:
            return
        conn = _connect()
        conn.executescript(SCHEMA)
        conn.commit()
        _initialized = True


def get_secret_key() -> str:
    """SECRET_KEY from env, or a stable random key persisted in the DB."""
    if config.SECRET_KEY:
        return config.SECRET_KEY
    conn = _connect()
    row = conn.execute("SELECT value FROM meta WHERE key='secret_key'").fetchone()
    if row:
        return row["value"]
    key = secrets.token_hex(32)
    conn.execute(
        "INSERT INTO meta (key, value) VALUES ('secret_key', ?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (key,),
    )
    conn.commit()
    return key


# ---------------------------------------------------------------- helpers

def _hash_code(code: str) -> str:
    salted = f"venom-code::{get_secret_key()}::{code}"
    return hashlib.sha256(salted.encode()).hexdigest()


def _hash_password(password: str) -> str:
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 200_000)
    return f"pbkdf2${salt}${digest.hex()}"


def check_password(password: str, stored: str) -> bool:
    try:
        _, salt, expected = stored.split("$")
        digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 200_000)
        return secrets.compare_digest(digest.hex(), expected)
    except (ValueError, TypeError):
        return False


def avatar_color() -> str:
    palette = ["#d10a10", "#c62828", "#8e24aa", "#5e35b1", "#3949ab",
               "#00838f", "#2e7d32", "#ef6c00", "#6d4c41", "#546e7a"]
    return secrets.choice(palette)


# ---------------------------------------------------------------- users

def create_user(email: str, username: str, pass_hash: str) -> int:
    conn = _connect()
    cur = conn.execute(
        "INSERT INTO users (email, username, pass_hash, verified, color, created_at, last_seen) "
        "VALUES (?, ?, ?, 1, ?, ?, ?)",
        (email.strip(), username.strip(), pass_hash, avatar_color(), time.time(), time.time()),
    )
    conn.commit()
    return cur.lastrowid


def get_user_by_email(email: str):
    return _connect().execute(
        "SELECT * FROM users WHERE email = ? COLLATE NOCASE", (email.strip(),)
    ).fetchone()


def get_user(user_id: int):
    return _connect().execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()


def touch_user(user_id: int) -> None:
    conn = _connect()
    conn.execute("UPDATE users SET last_seen = ? WHERE id = ?", (time.time(), user_id))
    conn.commit()


# ---------------------------------------------------------------- codes

def store_code(email: str, purpose: str, payload: str = "") -> str:
    conn = _connect()
    code = f"{secrets.randbelow(1_000_000):06d}"
    now = time.time()
    conn.execute(
        "INSERT INTO auth_codes (email, code_hash, purpose, payload, attempts, created_at, expires_at) "
        "VALUES (?, ?, ?, ?, 0, ?, ?) "
        "ON CONFLICT(email, purpose) DO UPDATE SET code_hash=excluded.code_hash, "
        "payload=excluded.payload, attempts=0, created_at=excluded.created_at, "
        "expires_at=excluded.expires_at",
        (email.strip(), _hash_code(code), purpose, payload, now,
         now + config.CODE_TTL_MINUTES * 60),
    )
    conn.commit()
    return code


def code_cooldown_remaining(email: str, purpose: str) -> int:
    row = _connect().execute(
        "SELECT created_at FROM auth_codes WHERE email = ? COLLATE NOCASE AND purpose = ?",
        (email.strip(), purpose),
    ).fetchone()
    if not row:
        return 0
    remaining = config.CODE_RESEND_COOLDOWN_SECONDS - (time.time() - row["created_at"])
    return max(0, int(remaining))


def pending_payload(email: str, purpose: str) -> str:
    row = _connect().execute(
        "SELECT payload FROM auth_codes WHERE email = ? COLLATE NOCASE AND purpose = ?",
        (email.strip(), purpose),
    ).fetchone()
    return row["payload"] if row else ""


def verify_code(email: str, purpose: str, code: str):
    """Returns (ok, payload, error). error: expired|invalid|locked|none."""
    conn = _connect()
    row = conn.execute(
        "SELECT * FROM auth_codes WHERE email = ? COLLATE NOCASE AND purpose = ?",
        (email.strip(), purpose),
    ).fetchone()
    if not row:
        return False, "", "invalid"
    now = time.time()
    if now > row["expires_at"]:
        return False, "", "expired"
    if row["attempts"] >= config.CODE_MAX_ATTEMPTS:
        return False, "", "locked"
    if not secrets.compare_digest(row["code_hash"], _hash_code(code.strip())):
        conn.execute(
            "UPDATE auth_codes SET attempts = attempts + 1 WHERE email = ? COLLATE NOCASE AND purpose = ?",
            (email.strip(), purpose),
        )
        conn.commit()
        return False, "", "invalid"
    conn.execute("DELETE FROM auth_codes WHERE email = ? COLLATE NOCASE AND purpose = ?",
                 (email.strip(), purpose))
    conn.commit()
    return True, row["payload"], "none"


# ---------------------------------------------------------------- sessions

def create_session(user_id: int) -> str:
    conn = _connect()
    token = secrets.token_urlsafe(32)
    now = time.time()
    conn.execute(
        "INSERT INTO sessions (token, user_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
        (token, user_id, now, now + config.SESSION_TTL_DAYS * 86400),
    )
    conn.commit()
    return token


def get_session(token: str):
    if not token:
        return None
    row = _connect().execute("SELECT * FROM sessions WHERE token = ?", (token,)).fetchone()
    if not row or row["expires_at"] < time.time():
        return None
    return row


def delete_session(token: str) -> None:
    conn = _connect()
    conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
    conn.commit()


# ---------------------------------------------------------------- rooms

def create_room(name: str, owner_id: int, is_private: bool) -> dict:
    conn = _connect()
    invite = secrets.token_urlsafe(6) if is_private else None  # ~8 chars
    cur = conn.execute(
        "INSERT INTO rooms (name, is_private, invite_code, owner_id, created_at) "
        "VALUES (?, ?, ?, ?, ?)",
        (name.strip(), 1 if is_private else 0, invite, owner_id, time.time()),
    )
    room_id = cur.lastrowid
    conn.execute(
        "INSERT INTO room_members (room_id, user_id, joined_at) VALUES (?, ?, ?)",
        (room_id, owner_id, time.time()),
    )
    conn.commit()
    return get_room(room_id)


def get_room(room_id: int):
    return _connect().execute("SELECT * FROM rooms WHERE id = ?", (room_id,)).fetchone()


def get_room_by_invite(code: str):
    return _connect().execute(
        "SELECT * FROM rooms WHERE invite_code = ?", (code.strip(),)
    ).fetchone()


def list_rooms(user_id: int):
    conn = _connect()
    public = conn.execute(
        "SELECT r.*, (SELECT COUNT(*) FROM room_members m WHERE m.room_id = r.id) AS members_count, "
        "0 AS is_member FROM rooms r WHERE r.is_private = 0 ORDER BY members_count DESC, r.id DESC LIMIT 100"
    ).fetchall()
    mine = conn.execute(
        "SELECT r.*, (SELECT COUNT(*) FROM room_members m2 WHERE m2.room_id = r.id) AS members_count, "
        "1 AS is_member FROM rooms r JOIN room_members m ON m.room_id = r.id "
        "WHERE m.user_id = ? ORDER BY r.id DESC LIMIT 200",
        (user_id,),
    ).fetchall()
    return mine, public


def room_members_count(room_id: int) -> int:
    return _connect().execute(
        "SELECT COUNT(*) AS c FROM room_members WHERE room_id = ?", (room_id,)
    ).fetchone()["c"]


def is_member(room_id: int, user_id: int) -> bool:
    return _connect().execute(
        "SELECT 1 FROM room_members WHERE room_id = ? AND user_id = ?",
        (room_id, user_id),
    ).fetchone() is not None


def join_room(room_id: int, user_id: int) -> None:
    conn = _connect()
    conn.execute(
        "INSERT OR IGNORE INTO room_members (room_id, user_id, joined_at) VALUES (?, ?, ?)",
        (room_id, user_id, time.time()),
    )
    conn.commit()


def leave_room(room_id: int, user_id: int) -> None:
    conn = _connect()
    conn.execute(
        "DELETE FROM room_members WHERE room_id = ? AND user_id = ?", (room_id, user_id)
    )
    conn.commit()


def delete_room(room_id: int) -> None:
    conn = _connect()
    conn.execute("DELETE FROM messages WHERE room_id = ?", (room_id,))
    conn.execute("DELETE FROM room_members WHERE room_id = ?", (room_id,))
    conn.execute("DELETE FROM rooms WHERE id = ?", (room_id,))
    conn.commit()


def room_members(room_id: int):
    return _connect().execute(
        "SELECT u.id, u.username, u.color, u.last_seen, rm.joined_at FROM room_members rm "
        "JOIN users u ON u.id = rm.user_id WHERE rm.room_id = ? ORDER BY u.username COLLATE NOCASE",
        (room_id,),
    ).fetchall()


def regenerate_invite(room_id: int) -> str:
    conn = _connect()
    code = secrets.token_urlsafe(6)
    conn.execute("UPDATE rooms SET invite_code = ? WHERE id = ?", (code, room_id))
    conn.commit()
    return code


# ---------------------------------------------------------------- messages

def add_message(room_id: int, user, body: str) -> dict:
    conn = _connect()
    now = time.time()
    cur = conn.execute(
        "INSERT INTO messages (room_id, user_id, username, color, body, deleted, created_at) "
        "VALUES (?, ?, ?, ?, ?, 0, ?)",
        (room_id, user["id"], user["username"], user["color"], body, now),
    )
    conn.commit()
    return {
        "id": cur.lastrowid,
        "room_id": room_id,
        "user_id": user["id"],
        "username": user["username"],
        "color": user["color"],
        "body": body,
        "deleted": 0,
        "created_at": now,
    }


def list_messages(room_id: int, before_id: int = 0, limit: int = 60):
    limit = max(1, min(limit, 100))
    conn = _connect()
    if before_id:
        return conn.execute(
            "SELECT * FROM messages WHERE room_id = ? AND id < ? ORDER BY id DESC LIMIT ?",
            (room_id, before_id, limit),
        ).fetchall()
    return conn.execute(
        "SELECT * FROM messages WHERE room_id = ? ORDER BY id DESC LIMIT ?",
        (room_id, limit),
    ).fetchall()


def messages_since(room_id: int, since_id: int):
    return _connect().execute(
        "SELECT * FROM messages WHERE room_id = ? AND id > ? ORDER BY id ASC LIMIT 200",
        (room_id, since_id),
    ).fetchall()


def get_message(msg_id: int):
    return _connect().execute("SELECT * FROM messages WHERE id = ?", (msg_id,)).fetchone()


def delete_message(msg_id: int) -> None:
    conn = _connect()
    conn.execute("UPDATE messages SET deleted = 1, body = '' WHERE id = ?", (msg_id,))
    conn.commit()
