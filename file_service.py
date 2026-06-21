import os
import uuid
import time
import threading
from datetime import datetime, timedelta

from config import UPLOAD_FOLDER, MAX_FILE_SIZE, CLEANUP_INTERVAL, TIME_FMT
import db
from share_utils import format_size


os.makedirs(UPLOAD_FOLDER, exist_ok=True)


def validate_file_size(file_storage):
    if file_storage.content_length and file_storage.content_length > MAX_FILE_SIZE:
        return False, '文件超过 100MB 限制'
    return True, None


def save_uploaded_file(file_storage, code):
    storage_name = code + '_' + uuid.uuid4().hex
    storage_path = os.path.join(UPLOAD_FOLDER, storage_name)
    file_storage.save(storage_path)
    actual_size = os.path.getsize(storage_path)

    if actual_size == 0:
        try:
            os.remove(storage_path)
        except OSError:
            pass
        return None, '文件不能为空'

    if actual_size > MAX_FILE_SIZE:
        try:
            os.remove(storage_path)
        except OSError:
            pass
        return None, '文件超过 100MB 限制（%s）' % format_size(actual_size)

    return (storage_name, storage_path, actual_size), None


def rename_storage_file(old_path, new_code):
    new_storage_name = new_code + '_' + uuid.uuid4().hex
    new_path = os.path.join(UPLOAD_FOLDER, new_storage_name)
    try:
        os.rename(old_path, new_path)
        return new_storage_name, new_path
    except OSError:
        return None, None


def get_storage_path(storage_name):
    return os.path.join(UPLOAD_FOLDER, storage_name)


def storage_exists(storage_name):
    return os.path.exists(get_storage_path(storage_name))


def cleanup_expired_files():
    conn = db.get_db()
    try:
        now_str = datetime.now().strftime(TIME_FMT)
        rows = conn.execute(
            'SELECT id, storage_name FROM files WHERE expires_at < ?',
            (now_str,),
        ).fetchall()
        for r in rows:
            path = get_storage_path(r['storage_name'])
            try:
                if os.path.exists(path):
                    os.remove(path)
            except OSError:
                pass
        if rows:
            conn.execute(
                'DELETE FROM files WHERE expires_at < ?', (now_str,)
            )
            conn.commit()
    finally:
        conn.close()


def cleanup_loop():
    while True:
        try:
            cleanup_expired_files()
        except Exception:
            pass
        time.sleep(CLEANUP_INTERVAL)


def start_cleanup_thread():
    threading.Thread(target=cleanup_loop, daemon=True).start()


def parse_expiry(key, expiry_options, default_expiry):
    if key not in expiry_options:
        key = default_expiry
    return expiry_options[key], key


def parse_max_downloads(value):
    if value is None:
        return 0
    value = str(value).strip()
    if value == '' or value == '0':
        return 0
    try:
        n = int(value)
    except (TypeError, ValueError):
        return 0
    return n if n > 0 else 0


def compute_expiry(expiry_seconds):
    now = datetime.now()
    return now, now + timedelta(seconds=expiry_seconds)
