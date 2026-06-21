import share_utils
import file_service
import models
from flask import (
    Blueprint, request, jsonify, render_template, send_file, make_response
)


download_bp = Blueprint('download', __name__)


@download_bp.route('/download')
def download_page():
    return render_template('download.html', code=request.args.get('code', ''))


@download_bp.route('/api/file/<code>')
def file_info(code):
    row = models.lookup_file(code)
    if not row:
        return jsonify(success=False, error='分享码不存在或文件已过期'), 404
    if models.is_expired(row):
        return jsonify(success=False, error='文件已过期'), 410
    if models.is_download_limit_reached(row):
        return jsonify(success=False, error='下载次数已用完'), 410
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


@download_bp.route('/d/<code>')
def download_file(code):
    row = models.lookup_file(code)
    if not row:
        return render_template('error.html', type='not_found'), 404
    if models.is_expired(row):
        return render_template('error.html', type='expired'), 410
    if models.is_download_limit_reached(row):
        return render_template('error.html', type='download_limit'), 410
    storage_path = file_service.get_storage_path(row['storage_name'])
    if not file_service.storage_exists(row['storage_name']):
        return render_template('error.html', type='not_found'), 404

    if not models.increment_download_count(row['id']):
        return render_template('error.html', type='download_limit'), 410

    resp = make_response(send_file(
        storage_path,
        as_attachment=False,
    ))
    resp.headers['Content-Disposition'] = share_utils.content_disposition_filename(
        row['original_name']
    )
    return resp
