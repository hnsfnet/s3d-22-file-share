import os
import sqlite3

from config import DB_PATH


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def _columns(conn, table):
    return [row['name'] for row in conn.execute('PRAGMA table_info(%s)' % table).fetchall()]


def init_db():
    os.makedirs(os.path.dirname(DB_PATH) or '.', exist_ok=True)
    conn = get_db()
    conn.executescript('''
        CREATE TABLE IF NOT EXISTS files (
            id             INTEGER PRIMARY KEY AUTOINCREMENT,
            original_name  TEXT    NOT NULL,
            storage_name   TEXT    NOT NULL,
            size           INTEGER NOT NULL,
            share_code     TEXT    NOT NULL UNIQUE,
            upload_time    TEXT    NOT NULL,
            expires_at     TEXT    NOT NULL,
            expiry_key     TEXT    NOT NULL DEFAULT '7d',
            max_downloads  INTEGER NOT NULL DEFAULT 0,
            download_count INTEGER NOT NULL DEFAULT 0
        );
        CREATE INDEX IF NOT EXISTS idx_share_code ON files(share_code);
        CREATE INDEX IF NOT EXISTS idx_expires_at ON files(expires_at);
    ''')
    cols = _columns(conn, 'files')
    if 'expiry_key' not in cols:
        conn.execute("ALTER TABLE files ADD COLUMN expiry_key TEXT NOT NULL DEFAULT '7d'")
    if 'max_downloads' not in cols:
        conn.execute('ALTER TABLE files ADD COLUMN max_downloads INTEGER NOT NULL DEFAULT 0')
    if 'download_count' not in cols:
        conn.execute('ALTER TABLE files ADD COLUMN download_count INTEGER NOT NULL DEFAULT 0')
    conn.commit()
    conn.close()
