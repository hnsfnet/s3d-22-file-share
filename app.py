from flask import Flask

from config import MAX_CONTENT_LENGTH, UPLOAD_FOLDER
import db
from routes import register_blueprints
from file_service import start_cleanup_thread


def create_app():
    app = Flask(__name__)
    app.config['MAX_CONTENT_LENGTH'] = MAX_CONTENT_LENGTH
    app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER

    db.init_db()
    register_blueprints(app)
    start_cleanup_thread()

    return app


app = create_app()


if __name__ == '__main__':
    app.run(host='127.0.0.1', port=5000, debug=False)
