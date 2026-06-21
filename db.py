import os
import sqlite3

from config import DB_PATH


def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    os.makedirs(os.path.dirname(DB_PATH) or '.', exist_ok=True)
    conn = get_db()
    conn.executescript('''
        CREATE TABLE IF NOT EXISTS files (
            id            INTEGER PRIMARY KEY AUTOINCREMENT,
            original_name TEXT    NOT NULL,
            storage_name  TEXT    NOT NULL,
            size          INTEGER NOT NULL,
            share_code    TEXT    NOT NULL UNIQUE,
            upload_time   TEXT    NOT NULL,
            expires_at    TEXT    NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_share_code ON files(share_code);
    ''')
    conn.commit()
    conn.close()
