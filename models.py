import sqlite3
from datetime import datetime

from config import TIME_FMT
import db


def lookup_file(code):
    conn = db.get_db()
    try:
        return conn.execute(
            'SELECT * FROM files WHERE LOWER(share_code) = LOWER(?)', (code,)
        ).fetchone()
    finally:
        conn.close()


def is_expired(row):
    return datetime.now() > datetime.strptime(row['expires_at'], TIME_FMT)


def is_download_limit_reached(row):
    max_dl = row['max_downloads'] or 0
    if max_dl == 0:
        return False
    return row['download_count'] >= max_dl


def increment_download_count(file_id):
    conn = db.get_db()
    try:
        cur = conn.execute(
            'UPDATE files SET download_count = download_count + 1 '
            'WHERE id = ? AND '
            '(max_downloads = 0 OR download_count < max_downloads)',
            (file_id,),
        )
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def insert_file(params, retries=5):
    conn = db.get_db()
    try:
        conn.execute(
            'INSERT INTO files '
            '(original_name, storage_name, size, share_code, upload_time, '
            'expires_at, expiry_key, max_downloads, download_count) '
            'VALUES (?,?,?,?,?,?,?,?,0)',
            params,
        )
        conn.commit()
        return True, None
    except sqlite3.IntegrityError as e:
        return False, str(e)
    finally:
        conn.close()
