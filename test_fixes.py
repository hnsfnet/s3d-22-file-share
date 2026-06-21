import os, sys, io
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tempfile
from app import app

client = app.test_client()

def check(name, condition):
    status = 'PASS' if condition else 'FAIL'
    print('  [%s] %s' % (status, name))
    if not condition:
        sys.exit(1)

print('=== 1. Empty file upload test ===')
r = client.post('/api/upload',
    data={'file': (io.BytesIO(b''), 'empty.txt')},
    content_type='multipart/form-data')
d = r.get_json()
print('  status:', r.status_code)
print('  error:', d.get('error'))
check('status 400', r.status_code == 400)
check('error message correct', d['error'] == 'File cannot be empty' or d['error'] == '文件不能为空')

print()
print('=== 2. Chinese filename download test ===')
cn_name = '2024年度报告.pdf'
content = b'%PDF-1.4 test content here'
r = client.post('/api/upload',
    data={'file': (io.BytesIO(content), cn_name)},
    content_type='multipart/form-data')
d = r.get_json()
assert d['success']
code = d['code']
print('  upload success, code:', code, 'filename:', d['filename'])

r = client.get('/d/' + code)
cd = r.headers.get('Content-Disposition', '')
print('  download status:', r.status_code)
print('  Content-Disposition:', cd)
check('status 200', r.status_code == 200)
check('has filename in header', 'filename=' in cd)
check('content matches', r.data == content)

print()
print('=== 3. Share code collision retry test ===')
import db

fname = 'unique_test.txt'
fdata = b'test-content-unique'

code = 'ABCDEFGH'
conn = db.get_db()
try:
    conn.execute(
        'INSERT INTO files '
        '(original_name, storage_name, size, share_code, upload_time, '
        'expires_at, expiry_key, max_downloads, download_count) '
        "VALUES (?,?,?,?,?,?,?,?,0)",
        (fname, 'pre_existing_test_file', 10, code,
         '2026-01-01 00:00:00', '2099-01-01 00:00:00', '7d', 0),
    )
    conn.commit()
finally:
    conn.close()
print('  pre-occupied code:', code)

import app as app_module
original_gen = app_module.generate_share_code
call_count = 0
def mock_generate():
    global call_count
    call_count += 1
    if call_count == 1:
        return code
    return original_gen()
app_module.generate_share_code = mock_generate

r = client.post('/api/upload',
    data={'file': (io.BytesIO(fdata), fname)},
    content_type='multipart/form-data')
d = r.get_json()
print('  upload result:', r.status_code, 'success:', d.get('success'), 'code:', d.get('code'))
check('upload success', d['success'])
check('different code returned', d['code'] != code)
check('retried at least twice', call_count >= 2)

app_module.generate_share_code = original_gen

print()
print('=== 4. 20 files all unique codes ===')
codes = set()
for i in range(20):
    r = client.post('/api/upload',
        data={'file': (io.BytesIO(('file-%d' % i).encode()), 'file%d.txt' % i)},
        content_type='multipart/form-data')
    d = r.get_json()
    assert d['success']
    c = d['code']
    assert c not in codes, 'Duplicate code: %s' % c
    codes.add(c)
check('all 20 codes unique', len(codes) == 20)

print()
print('=== ALL TESTS PASSED ===')
