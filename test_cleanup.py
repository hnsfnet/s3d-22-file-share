import os
import sys
import sqlite3
import tempfile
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
'''

SHARED_MEM_URI = 'file:cleanup_test_mem?mode=memory&cache=shared'


def _factory():
    conn = sqlite3.connect(SHARED_MEM_URI, uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def _insert(conn, storage_name, expires_at_str):
    now = datetime.now()
    code = 'C' + str(int(now.timestamp() * 1000 + conn.total_changes))
    conn.execute(
        'INSERT INTO files '
        '(original_name, storage_name, size, share_code, upload_time, '
        'expires_at, expiry_key, max_downloads, download_count) '
        'VALUES (?,?,?,?,?,?,?,?,0)',
        (storage_name + '.txt', storage_name, 100, code,
         now.strftime(TIME_FMT), expires_at_str, '7d', 0),
    )
    conn.commit()
    return code


class TestCleanup(unittest.TestCase):

    def setUp(self):
        self.conn = _factory()
        self.conn.executescript(CREATE_TABLE_SQL)
        self.db_patch = mock.patch('db.get_db', _factory)
        self.db_patch.start()

        self.tmpdir = tempfile.mkdtemp(prefix='cleanup_test_')
        self.folder_patch = mock.patch(
            'config.UPLOAD_FOLDER', self.tmpdir,
        )
        self.folder_patch.start()
        import file_service
        self._orig_get = file_service.get_storage_path
        file_service.get_storage_path = lambda name: os.path.join(self.tmpdir, name)
        self.file_service = file_service

        self.removed_paths = []
        self._orig_exists = os.path.exists

        def fake_exists(path):
            if os.path.dirname(os.path.normpath(path)) == os.path.normpath(self.tmpdir):
                return True
            return self._orig_exists(path)

        self.patches = []
        self.patches.append(mock.patch('os.remove', side_effect=self._fake_remove))
        self.patches.append(mock.patch('os.path.exists', side_effect=fake_exists))
        for p in self.patches:
            p.start()

    def _fake_remove(self, path):
        self.removed_paths.append(os.path.normpath(path))

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        import file_service as fs
        fs.get_storage_path = self._orig_get
        self.folder_patch.stop()
        self.db_patch.stop()
        self.conn.execute('DROP TABLE IF EXISTS files')
        self.conn.commit()
        self.conn.close()
        import shutil
        shutil.rmtree(self.tmpdir, ignore_errors=True)

    def _setup_mixed(self):
        now = datetime.now()
        expired_1 = 'expired_1_stg'
        expired_2 = 'expired_2_stg'
        active_1 = 'active_1_stg'
        active_2 = 'active_2_stg'
        past = (now - timedelta(days=1)).strftime(TIME_FMT)
        future = (now + timedelta(days=7)).strftime(TIME_FMT)
        _insert(self.conn, expired_1, past)
        _insert(self.conn, expired_2, past)
        _insert(self.conn, active_1, future)
        _insert(self.conn, active_2, future)
        return expired_1, expired_2, active_1, active_2

    def test_cleanup_only_removes_expired_records(self):
        e1, e2, a1, a2 = self._setup_mixed()
        initial = self.conn.execute('SELECT COUNT(*) AS c FROM files').fetchone()['c']
        self.assertEqual(initial, 4)

        self.file_service.cleanup_expired_files()

        remaining = self.conn.execute(
            'SELECT storage_name FROM files ORDER BY storage_name'
        ).fetchall()
        remaining_names = sorted(r['storage_name'] for r in remaining)
        self.assertEqual(remaining_names, sorted([a1, a2]))

    def test_cleanup_attempts_to_delete_only_expired_disk_files(self):
        e1, e2, a1, a2 = self._setup_mixed()

        self.file_service.cleanup_expired_files()

        removed = sorted(self.removed_paths)
        expected = sorted([
            os.path.normpath(os.path.join(self.tmpdir, e1)),
            os.path.normpath(os.path.join(self.tmpdir, e2)),
        ])
        self.assertEqual(removed, expected)

    def test_cleanup_missing_disk_file_does_not_crash(self):
        now = datetime.now()
        past = (now - timedelta(days=1)).strftime(TIME_FMT)
        _insert(self.conn, 'ghost_file_stg', past)

        self.file_service.cleanup_expired_files()

        remaining = self.conn.execute('SELECT COUNT(*) AS c FROM files').fetchone()['c']
        self.assertEqual(remaining, 0)

    def test_cleanup_when_nothing_expired(self):
        now = datetime.now()
        future = (now + timedelta(days=1)).strftime(TIME_FMT)
        _insert(self.conn, 'keep_1', future)
        _insert(self.conn, 'keep_2', future)

        self.file_service.cleanup_expired_files()

        remaining = self.conn.execute('SELECT COUNT(*) AS c FROM files').fetchone()['c']
        self.assertEqual(remaining, 2)
        self.assertEqual(self.removed_paths, [])

    def test_cleanup_when_all_expired(self):
        now = datetime.now()
        past = (now - timedelta(minutes=1)).strftime(TIME_FMT)
        for i in range(3):
            _insert(self.conn, 'allgone_%d' % i, past)

        self.file_service.cleanup_expired_files()

        remaining = self.conn.execute('SELECT COUNT(*) AS c FROM files').fetchone()['c']
        self.assertEqual(remaining, 0)
        self.assertEqual(len(self.removed_paths), 3)

    def test_cleanup_nothing_in_db(self):
        self.file_service.cleanup_expired_files()
        remaining = self.conn.execute('SELECT COUNT(*) AS c FROM files').fetchone()['c']
        self.assertEqual(remaining, 0)
        self.assertEqual(self.removed_paths, [])


if __name__ == '__main__':
    unittest.main()
