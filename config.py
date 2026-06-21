import os

BASE_DIR = os.path.abspath(os.path.dirname(__file__))

UPLOAD_FOLDER = os.path.join(BASE_DIR, 'uploads')
DB_PATH = os.path.join(BASE_DIR, 'share.db')

MAX_FILE_SIZE = 100 * 1024 * 1024
MAX_CONTENT_LENGTH = MAX_FILE_SIZE + 2 * 1024 * 1024

EXPIRY_DAYS = 7
SHARE_CODE_LENGTH = 8
SHARE_CODE_CHARS = 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789'

EXPIRY_OPTIONS = {
    '1h': 3600,
    '1d': 86400,
    '7d': 604800,
    '30d': 2592000,
}
DEFAULT_EXPIRY = '7d'

CLEANUP_INTERVAL = 1800

TIME_FMT = '%Y-%m-%d %H:%M:%S'
