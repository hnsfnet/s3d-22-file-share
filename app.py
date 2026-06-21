import os
import uuid
import secrets
from datetime import datetime, timedelta

from flask import (
    Flask, request, jsonify, render_template, send_file, url_for
)

from config import (
    UPLOAD_FOLDER, MAX_FILE_SIZE, MAX_CONTENT_LENGTH,
    EXPIRY_DAYS, SHARE_CODE_LENGTH, SHARE_CODE_CHARS,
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

    code = generate_share_code()
    storage_name = code + '_' + uuid.uuid4().hex
    storage_path = os.path.join(UPLOAD_FOLDER, storage_name)

    file.save(storage_path)
    actual_size = os.path.getsize(storage_path)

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
    expires = now + timedelta(days=EXPIRY_DAYS)
    conn = db.get_db()
    try:
        conn.execute(
            'INSERT INTO files '
            '(original_name, storage_name, size, share_code, upload_time, expires_at) '
            'VALUES (?,?,?,?,?,?)',
            (original, storage_name, actual_size, code,
             now.strftime(TIME_FMT), expires.strftime(TIME_FMT)),
        )
        conn.commit()
    finally:
        conn.close()

    link = url_for('download_page', code=code, _external=True)
    return jsonify(
        success=True, code=code, link=link,
        filename=original, size=actual_size,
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
    return jsonify(
        success=True,
        code=row['share_code'],
        filename=row['original_name'],
        size=row['size'],
        upload_time=row['upload_time'],
        expires_at=row['expires_at'],
    )


@app.route('/d/<code>')
def download_file(code):
    row = lookup_file(code)
    if not row:
        return render_template('error.html', type='not_found'), 404
    if is_expired(row):
        return render_template('error.html', type='expired'), 404
    storage_path = os.path.join(UPLOAD_FOLDER, row['storage_name'])
    if not os.path.exists(storage_path):
        return render_template('error.html', type='not_found'), 404
    return send_file(
        storage_path,
        as_attachment=True,
        download_name=row['original_name'],
    )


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
