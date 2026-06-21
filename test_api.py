import os
import sys
import io
import sqlite3
import tempfile
import shutil
import unittest
from datetime import datetime, timedelta
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from config import TIME_FMT


CREATE_TABLE_SQL = '''
    CREATE TABLE IF NOT EXISTS files (
        id             INTEGER PRIMARY KEY AUTOINCREMENT,
        original_name  TEXT    NOT NULL,
        storage_name   TEXT    NOT NULL,
        size           INTEGER NOT NULL,
        share_code     TEXT    NOT NULL UNIQUE,
        upload_time    TEXT    NOT NULL,
        expires_at     TEXT    NOT NULL,
        expiry_key     TEXT    NOT NULL DEFAULT '7d',
        max_downloads  INTEGER NOT NULL DEFAULT 0,
        download_count INTEGER NOT NULL DEFAULT 0
    );
'''

SHARED_MEM_UPLOAD = 'file:api_up3_test_mem?mode=memory&cache=shared'
SHARED_MEM_DOWNLOAD = 'file:api_dl3_test_mem?mode=memory&cache=shared'


def _connect(uri):
    conn = sqlite3.connect(uri, uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def _db_factory(uri):
    def factory():
        return _connect(uri)
    return factory


def _seed_db(uri):
    conn = _connect(uri)
    conn.executescript(CREATE_TABLE_SQL)
    conn.commit()
    conn.close()


def _insert_raw(uri, storage_name, code, expires_at_str,
                max_downloads=0, download_count=0, size=100,
                original_name='file.txt', expiry_key='7d'):
    now = datetime.now()
    conn = _connect(uri)
    conn.execute(
        'INSERT INTO files '
        '(original_name, storage_name, size, share_code, upload_time, '
        'expires_at, expiry_key, max_downloads, download_count) '
        'VALUES (?,?,?,?,?,?,?,?,?)',
        (original_name, storage_name, size, code,
         now.strftime(TIME_FMT), expires_at_str, expiry_key,
         max_downloads, download_count),
    )
    conn.commit()
    conn.close()


def _make_app(tmpdir, db_uri):
    os.makedirs(tmpdir, exist_ok=True)
    factory = _db_factory(db_uri)
    keepalive = _connect(db_uri)
    keepalive.executescript(CREATE_TABLE_SQL)
    keepalive.commit()
    patches = [
        mock.patch('config.UPLOAD_FOLDER', tmpdir),
        mock.patch('file_service.UPLOAD_FOLDER', tmpdir),
        mock.patch('file_service.get_storage_path',
                   lambda name: os.path.join(tmpdir, name)),
        mock.patch('file_service.storage_exists',
                   lambda name: os.path.exists(os.path.join(tmpdir, name))),
        mock.patch('db.get_db', factory),
        mock.patch('db.init_db', lambda: None),
        mock.patch('file_service.start_cleanup_thread', lambda: None),
    ]
    for p in patches:
        p.start()
    from app import create_app
    app = create_app()
    app.config['TESTING'] = True
    return app, factory, patches, keepalive


class TestUploadAPI(unittest.TestCase):

    DB_URI = SHARED_MEM_UPLOAD

    @classmethod
    def setUpClass(cls):
        cls.tmpdir = tempfile.mkdtemp(prefix='api_upload3_test_')
        cls.app, cls._factory, cls._patches, cls._keepalive = _make_app(cls.tmpdir, cls.DB_URI)
        cls.client = cls.app.test_client()

    @classmethod
    def tearDownClass(cls):
        for p in reversed(cls._patches):
            p.stop()
        cls._keepalive.close()
        shutil.rmtree(cls.tmpdir, ignore_errors=True)

    def _reset(self):
        conn = _connect(self.DB_URI)
        conn.execute('DROP TABLE IF EXISTS files')
        conn.executescript(CREATE_TABLE_SQL)
        conn.commit()
        conn.close()
        import gc
        gc.collect()
        for name in os.listdir(self.tmpdir):
            p = os.path.join(self.tmpdir, name)
            if os.path.isfile(p):
                try:
                    os.remove(p)
                except OSError:
                    pass

    def setUp(self):
        self._reset()

    def test_upload_success(self):
        r = self.client.post('/api/upload',
            data={'file': (io.BytesIO(b'hello world'), 'doc.txt')},
            content_type='multipart/form-data')
        d = r.get_json()
        self.assertEqual(r.status_code, 200)
        self.assertTrue(d.get('success'))
        self.assertIn('code', d)
        self.assertEqual(d['filename'], 'doc.txt')
        self.assertEqual(d['size'], 11)
        self.assertIn('link', d)
        self.assertEqual(d['max_downloads'], None)

    def test_upload_chinese_filename(self):
        r = self.client.post('/api/upload',
            data={'file': (io.BytesIO(b'content here'), '2024年度报告.pdf')},
            content_type='multipart/form-data')
        d = r.get_json()
        self.assertEqual(r.status_code, 200)
        self.assertTrue(d.get('success'))
        self.assertEqual(d['filename'], '2024年度报告.pdf')

    def test_upload_empty_file_rejected(self):
        r = self.client.post('/api/upload',
            data={'file': (io.BytesIO(b''), 'empty.txt')},
            content_type='multipart/form-data')
        d = r.get_json()
        self.assertEqual(r.status_code, 400)
        self.assertFalse(d.get('success'))
        self.assertIn('error', d)

    def test_upload_no_file_in_request(self):
        r = self.client.post('/api/upload',
            data={}, content_type='multipart/form-data')
        d = r.get_json()
        self.assertEqual(r.status_code, 400)
        self.assertFalse(d.get('success'))

    def test_upload_oversize_file_rejected(self):
        from config import MAX_FILE_SIZE
        chunk = b'x' * (1 << 20)
        n_full = MAX_FILE_SIZE // len(chunk)
        remainder = MAX_FILE_SIZE - n_full * len(chunk) + 1
        data = bytearray()
        data.extend(chunk * n_full)
        data.extend(b'x' * remainder)
        r = self.client.post('/api/upload',
            data={'file': (io.BytesIO(bytes(data)), 'huge.bin')},
            content_type='multipart/form-data')
        self.assertIn(r.status_code, (413, 400))
        try:
            d = r.get_json()
            if d is not None:
                self.assertFalse(d.get('success'))
        except Exception:
            pass

    def test_upload_share_code_collision_retry(self):
        now = datetime.now()
        _insert_raw(
            self.DB_URI,
            storage_name='pre_stg', code='COLLIDE',
            expires_at_str=(now + timedelta(days=7)).strftime(TIME_FMT),
            original_name='pre.txt',
        )
        call_count = [0]
        original_gen = [None]

        import share_utils
        original_gen[0] = share_utils.generate_share_code

        def mock_gen():
            call_count[0] += 1
            if call_count[0] == 1:
                return 'COLLIDE'
            return original_gen[0]()

        with mock.patch('share_utils.generate_share_code', side_effect=mock_gen):
            r = self.client.post('/api/upload',
                data={'file': (io.BytesIO(b'second file content'), 'second.txt')},
                content_type='multipart/form-data')
        d = r.get_json()
        self.assertEqual(r.status_code, 200, 'status=%s body=%s' % (r.status_code, d))
        self.assertTrue(d.get('success'), 'body=%s' % d)
        self.assertNotEqual(d['code'].upper(), 'COLLIDE')
        self.assertGreaterEqual(call_count[0], 2)

    def test_upload_respects_max_downloads_param(self):
        r = self.client.post('/api/upload',
            data={
                'file': (io.BytesIO(b'limited'), 'l.txt'),
                'max_downloads': '3',
            },
            content_type='multipart/form-data')
        d = r.get_json()
        self.assertEqual(r.status_code, 200)
        self.assertTrue(d.get('success'))
        self.assertEqual(d['max_downloads'], 3)

    def test_upload_respects_expiry_param(self):
        r = self.client.post('/api/upload',
            data={
                'file': (io.BytesIO(b'1h expire'), 'q.txt'),
                'expiry': '1h',
            },
            content_type='multipart/form-data')
        d = r.get_json()
        self.assertEqual(r.status_code, 200)
        self.assertTrue(d.get('success'))
        self.assertEqual(d['expiry'], '1h')


class TestDownloadAPI(unittest.TestCase):

    DB_URI = SHARED_MEM_DOWNLOAD

    @classmethod
    def setUpClass(cls):
        cls.tmpdir = tempfile.mkdtemp(prefix='api_dl3_test_')
        cls.app, cls._factory, cls._patches, cls._keepalive = _make_app(cls.tmpdir, cls.DB_URI)
        cls.client = cls.app.test_client()

    @classmethod
    def tearDownClass(cls):
        for p in reversed(cls._patches):
            p.stop()
        cls._keepalive.close()
        shutil.rmtree(cls.tmpdir, ignore_errors=True)

    def _reset(self):
        conn = _connect(self.DB_URI)
        conn.execute('DROP TABLE IF EXISTS files')
        conn.executescript(CREATE_TABLE_SQL)
        conn.commit()
        conn.close()
        import gc
        gc.collect()
        for name in os.listdir(self.tmpdir):
            p = os.path.join(self.tmpdir, name)
            if os.path.isfile(p):
                try:
                    os.remove(p)
                except OSError:
                    pass

    def setUp(self):
        self._reset()

    def _write_disk(self, storage_name, content):
        path = os.path.join(self.tmpdir, storage_name)
        with open(path, 'wb') as f:
            f.write(content)
        return path

    def _seed_active(self, code='ACTIVE11', content=b'content here',
                     storage='stg_active', original='active.txt',
                     max_downloads=0):
        now = datetime.now()
        exp = (now + timedelta(days=7)).strftime(TIME_FMT)
        self._write_disk(storage, content)
        _insert_raw(
            self.DB_URI,
            storage_name=storage,
            code=code,
            expires_at_str=exp,
            size=len(content),
            original_name=original,
            max_downloads=max_downloads,
        )
        return code, content

    def test_download_success(self):
        code, content = self._seed_active(code='DOWNLD01', content=b'secret bytes 42',
                                          original='readme.txt')
        r = self.client.get('/d/' + code)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data, content)
        cd = r.headers.get('Content-Disposition', '')
        self.assertIn("filename*=UTF-8''", cd)
        self.assertIn('readme', cd.lower())

    def test_download_not_found_404(self):
        r = self.client.get('/d/NOPE0000')
        self.assertEqual(r.status_code, 404)

    def test_download_expired_410(self):
        now = datetime.now()
        past = (now - timedelta(days=1)).strftime(TIME_FMT)
        storage = 'stg_expired'
        self._write_disk(storage, b'gone data')
        _insert_raw(
            self.DB_URI,
            storage_name=storage, code='EXPRED01',
            expires_at_str=past, size=9, original_name='exp.txt',
        )
        r = self.client.get('/d/EXPRED01')
        self.assertEqual(r.status_code, 410)

    def test_download_limit_reached_410(self):
        self._seed_active(code='LIMIT001', content=b'locked',
                          storage='stg_limit', max_downloads=2)
        conn = _connect(self.DB_URI)
        conn.execute('UPDATE files SET download_count=2 WHERE share_code=?', ('LIMIT001',))
        conn.commit()
        conn.close()
        r = self.client.get('/d/LIMIT001')
        self.assertEqual(r.status_code, 410)

    def test_download_increments_counter(self):
        self._seed_active(code='COUNT001', content=b'dl me',
                          storage='stg_count', max_downloads=5)
        for i in range(3):
            r = self.client.get('/d/COUNT001')
            self.assertEqual(r.status_code, 200, 'download #%d failed' % (i + 1))
        conn = _connect(self.DB_URI)
        row = conn.execute(
            'SELECT download_count FROM files WHERE share_code=?', ('COUNT001',)
        ).fetchone()
        conn.close()
        self.assertEqual(row['download_count'], 3)

    def test_download_last_allowed_attempt_succeeds_then_410(self):
        self._seed_active(code='LASTOK01', content=b'final dl',
                          storage='stg_lastok', max_downloads=1)
        r1 = self.client.get('/d/LASTOK01')
        self.assertEqual(r1.status_code, 200)
        self.assertEqual(r1.data, b'final dl')
        r2 = self.client.get('/d/LASTOK01')
        self.assertEqual(r2.status_code, 410)

    def test_api_file_info_success(self):
        self._seed_active(code='INFO0001', content=b'x' * 123, original='info.bin')
        r = self.client.get('/api/file/INFO0001')
        d = r.get_json()
        self.assertEqual(r.status_code, 200)
        self.assertTrue(d.get('success'))
        self.assertEqual(d['code'], 'INFO0001')
        self.assertEqual(d['filename'], 'info.bin')
        self.assertEqual(d['size'], 123)
        self.assertIn('expires_at', d)

    def test_api_file_info_not_found_404(self):
        r = self.client.get('/api/file/ZZZZ9999')
        d = r.get_json()
        self.assertEqual(r.status_code, 404)
        self.assertFalse(d.get('success'))

    def test_api_file_info_expired_410(self):
        now = datetime.now()
        past = (now - timedelta(minutes=1)).strftime(TIME_FMT)
        _insert_raw(self.DB_URI, storage_name='stg_e', code='EXPIRED1',
                    expires_at_str=past)
        r = self.client.get('/api/file/EXPIRED1')
        d = r.get_json()
        self.assertEqual(r.status_code, 410)
        self.assertFalse(d.get('success'))

    def test_api_file_info_download_limit_410(self):
        now = datetime.now()
        future = (now + timedelta(days=1)).strftime(TIME_FMT)
        _insert_raw(self.DB_URI, storage_name='stg_dl', code='LIMINFO1',
                    expires_at_str=future, max_downloads=2, download_count=2)
        r = self.client.get('/api/file/LIMINFO1')
        d = r.get_json()
        self.assertEqual(r.status_code, 410)
        self.assertFalse(d.get('success'))


if __name__ == '__main__':
    unittest.main()
