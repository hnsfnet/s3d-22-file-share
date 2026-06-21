import os, sys, io
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

db_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'share.db')
uploads_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'uploads')

if os.path.exists(db_path): os.remove(db_path)
if os.path.exists(uploads_path):
    for f in os.listdir(uploads_path):
        p = os.path.join(uploads_path, f)
        if os.path.isfile(p): os.remove(p)

from app import app
import app as app_module
import db

client = app.test_client()

passed = 0
failed = 0

def check(name, cond, detail=''):
    global passed, failed
    if cond:
        passed += 1
        print('  [PASS] %s' % name)
    else:
        failed += 1
        print('  [FAIL] %s %s' % (name, detail))

print('=== 1. Empty file rejected ===')
r = client.post('/api/upload',
    data={'file': (io.BytesIO(b''), 'empty.txt')},
    content_type='multipart/form-data')
d = r.get_json()
check('status 400', r.status_code == 400, 'got %d' % r.status_code)
check('success=False', d.get('success') == False)
check('error present', 'error' in d and d['error'] != '')

print()
print('=== 2. Share code collision retry ===')
code = 'COLLIDE'
conn = db.get_db()
try:
    conn.execute(
        'INSERT INTO files '
        '(original_name, storage_name, size, share_code, upload_time, '
        'expires_at, expiry_key, max_downloads, download_count) '
        "VALUES (?,?,?,?,?,?,?,?,0)",
        ('pre_exist.txt', 'pre_storage_file', 10, code,
         '2026-01-01 00:00:00', '2099-01-01 00:00:00', '7d', 0),
    )
    conn.commit()
    print('  pre-occupied code: ' + code)
finally:
    conn.close()

original_gen = app_module.generate_share_code
call_count = [0]
def mock_generate():
    call_count[0] += 1
    return code if call_count[0] == 1 else original_gen()
app_module.generate_share_code = mock_generate

r = client.post('/api/upload',
    data={'file': (io.BytesIO(b'hello world content'), 'newfile.txt')},
    content_type='multipart/form-data')
d = r.get_json()
print('  upload result: status=%d success=%s code=%s' % (
    r.status_code, d.get('success'), d.get('code')))
check('upload success', r.status_code == 200 and d.get('success'), 'status=%d body=%s' % (r.status_code, d))
check('new code != COLLIDE', d.get('code') and d['code'].upper() != code, 'code=%s' % d.get('code'))
check('generate called >1 times', call_count[0] > 1, 'calls=%d' % call_count[0])

app_module.generate_share_code = original_gen

print()
print('=== 3. Chinese filename download ===')
r = client.post('/api/upload',
    data={'file': (io.BytesIO(b'pdf content test'), '2024年度报告.pdf')},
    content_type='multipart/form-data')
d = r.get_json()
code_cn = d['code'] if d.get('success') else None
print('  uploaded, code:', code_cn)
check('upload cn success', d.get('success'))

if code_cn:
    r2 = client.get('/d/' + code_cn)
    cd = r2.headers.get('Content-Disposition', '')
    print('  Content-Disposition:', cd)
    check('has filename*=UTF-8', "filename*=UTF-8''" in cd)
    check('has 2024 encoded', '%E5%B9%B4%E5%BA%A6' in cd or '年度' in cd)
    check('content correct', r2.data == b'pdf content test')

print()
print('=== Results: %d passed, %d failed ===' % (passed, failed))
sys.exit(0 if failed == 0 else 1)
