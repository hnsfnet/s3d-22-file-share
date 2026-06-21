import os

from flask import Blueprint, request, jsonify, url_for, render_template

from config import EXPIRY_OPTIONS, DEFAULT_EXPIRY, TIME_FMT
import share_utils
from file_service import (
    validate_file_size, save_uploaded_file, rename_storage_file,
    parse_expiry, parse_max_downloads, compute_expiry,
)
from models import insert_file


upload_bp = Blueprint('upload', __name__)


@upload_bp.route('/')
def index():
    return render_template('upload.html')


@upload_bp.route('/api/upload', methods=['POST'])
def upload():
    if 'file' not in request.files:
        return jsonify(success=False, error='未选择文件'), 400
    file = request.files['file']
    if not file or file.filename == '':
        return jsonify(success=False, error='未选择文件'), 400

    original = os.path.basename(file.filename) or 'file'

    ok, err = validate_file_size(file)
    if not ok:
        return jsonify(success=False, error=err), 413

    expiry_key_input = (request.form.get('expiry') or DEFAULT_EXPIRY).strip()
    expiry_seconds, expiry_key = parse_expiry(expiry_key_input, EXPIRY_OPTIONS, DEFAULT_EXPIRY)
    max_downloads = parse_max_downloads(request.form.get('max_downloads'))

    code = share_utils.generate_share_code()
    save_result, err = save_uploaded_file(file, code)
    if err:
        return jsonify(success=False, error=err), 400 if '空' in err else 413

    storage_name, storage_path, actual_size = save_result

    now, expires = compute_expiry(expiry_seconds)
    now_str = now.strftime(TIME_FMT)
    expires_str = expires.strftime(TIME_FMT)

    retries = 5
    for attempt in range(retries):
        params = (original, storage_name, actual_size, code,
                  now_str, expires_str, expiry_key, max_downloads)
        ok, err = insert_file(params)
        if ok:
            break
        if attempt < retries - 1:
            code = share_utils.generate_share_code()
            new_storage_name, new_path = rename_storage_file(storage_path, code)
            if not new_storage_name:
                return jsonify(
                    success=False, error='服务器繁忙，请重试'
                ), 500
            storage_name = new_storage_name
            storage_path = new_path
        else:
            return jsonify(success=False, error='服务器繁忙，请重试'), 500

    link = url_for('download.download_page', code=code, _external=True)
    return jsonify(
        success=True, code=code, link=link,
        filename=original, size=actual_size,
        expires_at=expires_str,
        max_downloads=None if max_downloads == 0 else max_downloads,
        expiry=expiry_key,
    )
