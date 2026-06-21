import os
import sys
import sqlite3
import unittest
from datetime import datetime, timedelta
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from config import TIME_FMT


CREATE_TABLE_SQL = '''
    CREATE TABLE files (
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
    CREATE INDEX idx_share_code ON files(share_code);
    CREATE INDEX idx_expires_at ON files(expires_at);
'''


SHARED_MEM_URI = 'file:models_test_mem?mode=memory&cache=shared'


def _make_memory_conn():
    conn = sqlite3.connect(SHARED_MEM_URI, uri=True)
    conn.row_factory = sqlite3.Row
    conn.executescript(CREATE_TABLE_SQL)
    return conn


def _factory():
    conn = sqlite3.connect(SHARED_MEM_URI, uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def _insert(conn, **kw):
    now = datetime.now()
    row = dict(
        original_name='f.txt',
        storage_name='stg_xxx',
        size=100,
        share_code='CODE' + str(int(now.timestamp() * 1000))[-6:],
        upload_time=now.strftime(TIME_FMT),
        expires_at=(now + timedelta(days=7)).strftime(TIME_FMT),
        expiry_key='7d',
        max_downloads=0,
        download_count=0,
    )
    row.update(kw)
    cols = ','.join(row.keys())
    placeholders = ','.join('?' for _ in row)
    cur = conn.execute(
        'INSERT INTO files (%s) VALUES (%s)' % (cols, placeholders),
        tuple(row.values()),
    )
    conn.commit()
    return cur.lastrowid, row


class TestModels(unittest.TestCase):

    def setUp(self):
        self.conn = _make_memory_conn()
        self.patcher = mock.patch('db.get_db', _factory)
        self.patcher.start()
        import models
        self.models = models

    def tearDown(self):
        self.patcher.stop()
        self.conn.execute('DROP TABLE IF EXISTS files')
        self.conn.commit()
        self.conn.close()

    def test_insert_file_success(self):
        now = datetime.now()
        params = (
            'report.pdf', 'stg_abc', 1024, 'ABCD1234',
            now.strftime(TIME_FMT),
            (now + timedelta(days=7)).strftime(TIME_FMT),
            '7d', 0,
        )
        ok, err = self.models.insert_file(params)
        self.assertTrue(ok)
        self.assertIsNone(err)
        row = self.conn.execute(
            'SELECT * FROM files WHERE share_code=?', ('ABCD1234',)
        ).fetchone()
        self.assertIsNotNone(row)
        self.assertEqual(row['original_name'], 'report.pdf')
        self.assertEqual(row['size'], 1024)

    def test_insert_file_duplicate_share_code_fails(self):
        now = datetime.now()
        params = (
            'a.txt', 'stg_a', 10, 'DUPCODE',
            now.strftime(TIME_FMT),
            (now + timedelta(days=1)).strftime(TIME_FMT),
            '1d', 0,
        )
        ok1, _ = self.models.insert_file(params)
        self.assertTrue(ok1)
        ok2, err = self.models.insert_file(params)
        self.assertFalse(ok2)
        self.assertIsNotNone(err)

    def test_lookup_file_case_insensitive(self):
        _insert(self.conn, share_code='AbCdEf12')
        row_upper = self.models.lookup_file('ABCDEF12')
        self.assertIsNotNone(row_upper)
        row_lower = self.models.lookup_file('abcdef12')
        self.assertIsNotNone(row_lower)
        row_mixed = self.models.lookup_file('AbCdEf12')
        self.assertIsNotNone(row_mixed)

    def test_lookup_file_not_found(self):
        self.assertIsNone(self.models.lookup_file('NOTEXIST'))

    def test_is_expired_true(self):
        fid, row = _insert(
            self.conn,
            expires_at=(datetime.now() - timedelta(days=1)).strftime(TIME_FMT),
        )
        r = self.conn.execute('SELECT * FROM files WHERE id=?', (fid,)).fetchone()
        self.assertTrue(self.models.is_expired(r))

    def test_is_expired_false(self):
        fid, row = _insert(
            self.conn,
            expires_at=(datetime.now() + timedelta(days=1)).strftime(TIME_FMT),
        )
        r = self.conn.execute('SELECT * FROM files WHERE id=?', (fid,)).fetchone()
        self.assertFalse(self.models.is_expired(r))

    def test_download_limit_unlimited_zero(self):
        fid, _ = _insert(self.conn, max_downloads=0, download_count=9999)
        r = self.conn.execute('SELECT * FROM files WHERE id=?', (fid,)).fetchone()
        self.assertFalse(self.models.is_download_limit_reached(r))

    def test_download_limit_reached(self):
        fid, _ = _insert(self.conn, max_downloads=5, download_count=5)
        r = self.conn.execute('SELECT * FROM files WHERE id=?', (fid,)).fetchone()
        self.assertTrue(self.models.is_download_limit_reached(r))

    def test_download_limit_not_reached(self):
        fid, _ = _insert(self.conn, max_downloads=5, download_count=3)
        r = self.conn.execute('SELECT * FROM files WHERE id=?', (fid,)).fetchone()
        self.assertFalse(self.models.is_download_limit_reached(r))

    def test_increment_download_count_success(self):
        fid, _ = _insert(self.conn, max_downloads=5, download_count=0)
        result = self.models.increment_download_count(fid)
        self.assertTrue(result)
        r = self.conn.execute('SELECT download_count FROM files WHERE id=?', (fid,)).fetchone()
        self.assertEqual(r['download_count'], 1)

    def test_increment_download_count_blocks_when_limit_reached(self):
        fid, _ = _insert(self.conn, max_downloads=2, download_count=2)
        result = self.models.increment_download_count(fid)
        self.assertFalse(result)
        r = self.conn.execute('SELECT download_count FROM files WHERE id=?', (fid,)).fetchone()
        self.assertEqual(r['download_count'], 2)

    def test_increment_download_count_unlimited_always_succeeds(self):
        fid, _ = _insert(self.conn, max_downloads=0, download_count=100)
        result = self.models.increment_download_count(fid)
        self.assertTrue(result)
        r = self.conn.execute('SELECT download_count FROM files WHERE id=?', (fid,)).fetchone()
        self.assertEqual(r['download_count'], 101)

    def test_increment_download_count_bad_id_returns_false(self):
        self.assertFalse(self.models.increment_download_count(999999))


if __name__ == '__main__':
    unittest.main()
