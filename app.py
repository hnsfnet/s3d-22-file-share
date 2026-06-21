import os
import uuid
import secrets
import time
import sqlite3
import threading
from datetime import datetime, timedelta
from urllib.parse import quote

from flask import (
    Flask, request, jsonify, render_template, send_file, url_for, make_response
)

from config import (
    UPLOAD_FOLDER, MAX_FILE_SIZE, MAX_CONTENT_LENGTH,
    SHARE_CODE_LENGTH, SHARE_CODE_CHARS,
    EXPIRY_OPTIONS, DEFAULT_EXPIRY, CLEANUP_INTERVAL,
)
import db

app = Flask(__name__)
app.config['MAX_CONTENT_LENGTH'] = MAX_CONTENT_LENGTH
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER

os.makedirs(UPLOAD_FOLDER, exist_ok=True)
db.init_db()

TIME_FMT = '%Y-%m-%d %H:%M:%S'


def format_size(n):
    size = float(n)
    for unit in ['B', 'KB', 'MB', 'GB']:
        if size < 1024:
            return '%.1f %s' % (size, unit)
        size /= 1024
    return '%.1f TB' % size


def content_disposition_filename(filename):
    safe = quote(filename, safe='')
    return "attachment; filename=\"%s\"; filename*=UTF-8''%s" % (safe, safe)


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


def parse_expiry(key):
    if key not in EXPIRY_OPTIONS:
        key = DEFAULT_EXPIRY
    return EXPIRY_OPTIONS[key]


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


def is_download_limit_reached(row):
    max_dl = row['max_downloads'] or 0
    if max_dl == 0:
        return False
    return row['download_count'] >= max_dl


@app.route('/')
def index():
    return render_template('upload.html')


@app.route('/api/upload', methods=['POST'])
def upload():
    if 'file' not in request.files:
        return jsonify(success=False, error='未选择文件'), 400
    file = request.files['file']
    if not file or file.filename == '':
        return jsonify(success=False, error='未选择文件'), 400

    original = os.path.basename(file.filename) or 'file'

    if file.content_length and file.content_length > MAX_FILE_SIZE:
        return jsonify(success=False, error='文件超过 100MB 限制'), 413

    expiry_key = (request.form.get('expiry') or DEFAULT_EXPIRY).strip()
    expiry_seconds = parse_expiry(expiry_key)
    max_downloads = parse_max_downloads(request.form.get('max_downloads'))

    code = generate_share_code()
    storage_name = code + '_' + uuid.uuid4().hex
    storage_path = os.path.join(UPLOAD_FOLDER, storage_name)

    file.save(storage_path)
    actual_size = os.path.getsize(storage_path)

    if actual_size == 0:
        try:
            os.remove(storage_path)
        except OSError:
            pass
        return jsonify(success=False, error='文件不能为空'), 400

    if actual_size > MAX_FILE_SIZE:
        try:
            os.remove(storage_path)
        except OSError:
            pass
        return jsonify(
            success=False,
            error='文件超过 100MB 限制（%s）' % format_size(actual_size),
        ), 413

    now = datetime.now()
    expires = now + timedelta(seconds=expiry_seconds)
    conn = db.get_db()
    try:
        retries = 5
        for attempt in range(retries):
            try:
                conn.execute(
                    'INSERT INTO files '
                    '(original_name, storage_name, size, share_code, upload_time, '
                    'expires_at, expiry_key, max_downloads, download_count) '
                    'VALUES (?,?,?,?,?,?,?,?,0)',
                    (original, storage_name, actual_size, code,
                     now.strftime(TIME_FMT), expires.strftime(TIME_FMT),
                     expiry_key, max_downloads),
                )
                conn.commit()
                break
            except sqlite3.IntegrityError:
                if attempt < retries - 1:
                    code = generate_share_code()
                    old_path = storage_path
                    storage_name = code + '_' + uuid.uuid4().hex
                    storage_path = os.path.join(UPLOAD_FOLDER, storage_name)
                    try:
                        os.rename(old_path, storage_path)
                    except OSError:
                        return jsonify(
                            success=False, error='服务器繁忙，请重试'
                        ), 500
                else:
                    raise
    finally:
        conn.close()

    link = url_for('download_page', code=code, _external=True)
    return jsonify(
        success=True, code=code, link=link,
        filename=original, size=actual_size,
        expires_at=expires.strftime(TIME_FMT),
        max_downloads=None if max_downloads == 0 else max_downloads,
        expiry=expiry_key,
    )


@app.route('/download')
def download_page():
    return render_template('download.html', code=request.args.get('code', ''))


@app.route('/api/file/<code>')
def file_info(code):
    row = lookup_file(code)
    if not row:
        return jsonify(success=False, error='分享码不存在或文件已过期'), 404
    if is_expired(row):
        return jsonify(success=False, error='文件已过期'), 404
    max_dl = row['max_downloads'] or 0
    dl_count = row['download_count'] or 0
    remaining = None if max_dl == 0 else max(0, max_dl - dl_count)
    return jsonify(
        success=True,
        code=row['share_code'],
        filename=row['original_name'],
        size=row['size'],
        upload_time=row['upload_time'],
        expires_at=row['expires_at'],
        max_downloads=None if max_dl == 0 else max_dl,
        download_count=dl_count,
        remaining=remaining,
    )


@app.route('/d/<code>')
def download_file(code):
    row = lookup_file(code)
    if not row:
        return render_template('error.html', type='not_found'), 404
    if is_expired(row):
        return render_template('error.html', type='expired'), 404
    if is_download_limit_reached(row):
        return render_template('error.html', type='download_limit'), 404
    storage_path = os.path.join(UPLOAD_FOLDER, row['storage_name'])
    if not os.path.exists(storage_path):
        return render_template('error.html', type='not_found'), 404

    conn = db.get_db()
    try:
        cur = conn.execute(
            'UPDATE files SET download_count = download_count + 1 '
            'WHERE id = ? AND '
            '(max_downloads = 0 OR download_count < max_downloads)',
            (row['id'],),
        )
        conn.commit()
        if cur.rowcount == 0:
            return render_template('error.html', type='download_limit'), 404
    finally:
        conn.close()

    resp = make_response(send_file(
        storage_path,
        as_attachment=False,
    ))
    resp.headers['Content-Disposition'] = content_disposition_filename(
        row['original_name']
    )
    return resp


def cleanup_expired_files():
    conn = db.get_db()
    try:
        now_str = datetime.now().strftime(TIME_FMT)
        rows = conn.execute(
            'SELECT id, storage_name FROM files WHERE expires_at < ?',
            (now_str,),
        ).fetchall()
        for r in rows:
            path = os.path.join(UPLOAD_FOLDER, r['storage_name'])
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


threading.Thread(target=cleanup_loop, daemon=True).start()


@app.errorhandler(413)
def too_large(e):
    return jsonify(success=False, error='文件超过 100MB 限制'), 413


@app.errorhandler(404)
def not_found(e):
    if request.path.startswith('/api/'):
        return jsonify(success=False, error='分享码不存在或文件已过期'), 404
    return render_template('error.html', type='not_found'), 404


if __name__ == '__main__':
    app.run(host='127.0.0.1', port=5000, debug=False)
