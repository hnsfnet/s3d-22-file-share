import secrets
from urllib.parse import quote

from config import SHARE_CODE_LENGTH, SHARE_CODE_CHARS
import db


def generate_share_code():
    while True:
        code = ''.join(
            secrets.choice(SHARE_CODE_CHARS) for _ in range(SHARE_CODE_LENGTH)
        )
        conn = db.get_db()
        try:
            exists = conn.execute(
                'SELECT 1 FROM files WHERE LOWER(share_code) = LOWER(?)',
                (code,),
            ).fetchone()
        finally:
            conn.close()
        if not exists:
            return code


def content_disposition_filename(filename):
    safe = quote(filename, safe='')
    return "attachment; filename=\"%s\"; filename*=UTF-8''%s" % (safe, safe)


def format_size(n):
    size = float(n)
    for unit in ['B', 'KB', 'MB', 'GB']:
        if size < 1024:
            return '%.1f %s' % (size, unit)
        size /= 1024
    return '%.1f TB' % size
