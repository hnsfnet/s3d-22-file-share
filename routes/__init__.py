from flask import Blueprint, request, jsonify, render_template

from routes.upload_bp import upload_bp
from routes.download_bp import download_bp


def register_blueprints(app):
    app.register_blueprint(upload_bp)
    app.register_blueprint(download_bp)

    @app.errorhandler(413)
    def too_large(e):
        return jsonify(success=False, error='文件超过 100MB 限制'), 413

    @app.errorhandler(404)
    def not_found(e):
        if request.path.startswith('/api/'):
            return jsonify(success=False, error='分享码不存在或文件已过期'), 404
        return render_template('error.html', type='not_found'), 404
