import csv
import hashlib
import importlib.util
import io
import json
import os
import sys
import time
import uuid
import zipfile
from pathlib import Path

import fitz
import requests
from bson import ObjectId
from docx import Document

from app.db.methods.client import get_client, get_db
from app.db.types.User import User

assert os.environ.get('REVIEW_TEST_ISOLATED') == '1'
db = get_db()
BASE = 'http://127.0.0.1:8080'
PASSWORD = 'version-test-only'
for name, role in [('vt-student', 'student'), ('vt-peer', 'student'), ('vt-teacher', 'teacher')]:
    user = User(dict(username=name, name=name, password_hash=hashlib.md5(PASSWORD.encode()).hexdigest(), role=role))
    db.users.replace_one({'username': name}, user.pack(), upsert=True)
db.groups.replace_one({'_id': 'VersionTest'}, {'_id': 'VersionTest', 'teachers': ['vt-teacher']}, upsert=True)
db.users.update_one({'username': 'vt-student'}, {'$set': {'group_id': 'VersionTest'}})


def login(name, password=PASSWORD):
    s = requests.Session()
    r = s.post(
        BASE + '/login/', json=dict(username=name, password_hash=hashlib.md5(password.encode()).hexdigest()), timeout=15
    )
    assert r.text == name, r.text
    return s


student = login('vt-student')
peer = login('vt-peer')
teacher = login('vt-teacher')
admin = login('admin', os.environ['ADMIN_PASSWORD'])


def ok(r, status=200):
    assert r.status_code == status, (r.status_code, r.text[:400])
    return r


quote = 'Unique scientific statement that needs a teacher explanation.'
removed = 'This paragraph will disappear completely.'


def document(second=False):
    d = Document()
    if second:
        d.add_paragraph('New title page')
        d.add_page_break()
    d.add_paragraph(quote)
    if not second:
        d.add_paragraph(removed)
    f = io.BytesIO()
    d.save(f)
    return f.getvalue()


def upload(parent=None, session=student, name='Original report.docx', second=False, status=200):
    data = dict(file_type='report', report_type='LR')
    if parent:
        data['previous_check_id'] = parent
    r = session.post(
        BASE + '/upload/',
        data=data,
        files={
            'file': (name, document(second), 'application/vnd.openxmlformats-officedocument.wordprocessingml.document')
        },
        timeout=30,
    )
    ok(r, status)
    if status != 200:
        return
    identifier = r.json()['check_id']
    end = time.monotonic() + 180
    while time.monotonic() < end:
        row = db.checks.find_one({'_id': ObjectId(identifier)})
        if row.get('is_ended'):
            break
        time.sleep(1)
    assert row.get('is_ended') and not row.get('is_failed'), identifier
    return identifier


root = upload()
rootcheck = db.checks.find_one({'_id': ObjectId(root)})
api = BASE + '/reviews/api/' + root
bundle = ok(teacher.get(api, timeout=30)).json()
headers = {'X-Review-CSRF': bundle['csrf']}
pdf = ok(student.get(BASE + '/get_pdf/' + str(rootcheck['conv_pdf_fs_id']))).content
special = 'Обоснуйте, "такой" вывод.\nСопоставьте результаты.'
created = {}
with fitz.open(stream=pdf, filetype='pdf') as doc:
    for key, text, state, fragment in [
        ('open', special, 'confirmed', quote),
        ('missing', 'Уточните удалённый абзац', 'confirmed', removed),
        ('closed', 'Исправленный комментарий', 'resolved', quote),
    ]:
        rect = doc[0].search_for(fragment)[0]
        size = doc[0].rect
        payload = dict(
            version=bundle['version'],
            client_id=str(uuid.uuid4()),
            comment=text,
            title=key,
            status=state,
            page=1,
            rect=[rect.x0 / size.width, rect.y0 / size.height, rect.x1 / size.width, rect.y1 / size.height],
        )
        created[key] = ok(teacher.post(api + '/notes', json=payload, headers=headers), 201).json()['row']
ok(teacher.post(api + '/leave', json=dict(version=bundle['version'], publish=True), headers=headers))
private = dict(payload, client_id=str(uuid.uuid4()), comment='PRIVATE DRAFT MUST NEVER BE EXPORTED')
ok(teacher.post(api + '/notes', json=private, headers=headers), 201)
edited = dict(
    payload, comment='PRIVATE EDIT OF PUBLISHED COMMENT', revision=created['open']['revision'], status='confirmed'
)
ok(teacher.patch(api + '/notes/' + created['open']['id'], json=edited, headers=headers))


def csv_rows(session):
    r = ok(session.get(BASE + '/get_csv/', timeout=30))
    assert r.content.startswith(b'\xef\xbb\xbf')
    return list(csv.DictReader(io.StringIO(r.content.decode('utf-8-sig'))))


rows = csv_rows(teacher)
own = next(r for r in rows if r['_id'] == root)
cell = own['Комментария проверяющего']
assert special in cell and 'Исправлено' in cell and '/results/' + root in cell
assert 'PRIVATE' not in cell
ok(student.get(BASE + '/get_csv/'), 403)
ok(peer.get(BASE + '/get_csv/'), 403)
upload(root, session=peer, status=403)
new = upload(root, name='A completely renamed corrected file.docx', second=True)
newcheck = db.checks.find_one({'_id': ObjectId(new)})
assert newcheck['work_id'] == root and newcheck['previous_check_id'] == root and newcheck['submission_number'] == 2
newbundle = ok(student.get(BASE + '/reviews/api/' + new, timeout=30)).json()
manual = {r['id']: r for r in newbundle['rows'] if r.get('source') == 'manual'}
assert set(manual) == {created['open']['id'], created['missing']['id']}, manual
assert manual[created['open']['id']]['page'] == 2 and manual[created['open']['id']]['rect']
assert manual[created['open']['id']]['comment'] == special
assert manual[created['missing']['id']]['page'] is None and manual[created['missing']['id']]['status'] == 'confirmed'
assert manual[created['missing']['id']]['origin_check_id'] == root
count = db.review_notes.count_documents({'check_id': ObjectId(new)})
for _ in range(3):
    ok(student.get(BASE + '/reviews/api/' + new, timeout=30))
assert count == db.review_notes.count_documents({'check_id': ObjectId(new)})
assert len(ok(student.get(BASE + '/reviews/api/' + root)).json()['rows']) >= 3
ok(peer.get(BASE + '/reviews/api/' + new), 403)
upload(root, status=409, name='Stale submission.docx')
standalone = upload(name='Independent work.docx', second=True)
assert not [
    r
    for r in ok(student.get(BASE + '/reviews/api/' + standalone, timeout=30)).json()['rows']
    if r.get('source') == 'manual'
]
newcsv = next(r for r in csv_rows(teacher) if r['_id'] == new)['Комментария проверяющего']
assert special in newcsv and 'место в новой версии не найдено' in newcsv and 'PRIVATE' not in newcsv
archive = ok(teacher.get(BASE + '/get_zip/', timeout=30)).content
with zipfile.ZipFile(io.BytesIO(archive)) as z:
    text = z.read('Статистика.csv').decode('utf-8-sig')
    assert 'Комментария проверяющего' in text and 'PRIVATE' not in text
assert ok(admin.get(BASE + '/groups/', allow_redirects=False), 302).headers['Location'].endswith('/check_list/')
assert 'Группы и работы' not in ok(teacher.get(BASE + '/check_list/')).text
page = ok(student.get(BASE + '/results/' + new)).text
assert 'Загрузить исправленную версию' in page and root in page
print(
    'PASS: CSV/ZIP encoding and private drafts; renamed DOCX, moved/deleted fragments, history, access and retries',
    flush=True,
)
Path('/tmp/version-csv-proof.json').write_text(json.dumps(dict(root=root, new=new, manual=created['open']['id'])))
Path('/tmp/review-verification.json').write_text(json.dumps(dict(check_id=root, manual_id=created['open']['id'])))

workflow_api = BASE + '/reviews/api/' + new


def workflow_bundle(session):
    return ok(session.get(workflow_api, timeout=30)).json()


def act(session, action, revision, comment='', status=200, **extra):
    data = workflow_bundle(session)
    return ok(
        session.post(
            workflow_api + '/notes/' + created['missing']['id'] + '/workflow',
            headers={'X-Review-CSRF': data['csrf']},
            json=dict(version=data['version'], revision=revision, action=action, comment=comment, **extra),
            timeout=30,
        ),
        status,
    )


def task(session=student):
    return next(r for r in workflow_bundle(session)['rows'] if r['id'] == created['missing']['id'])


assert task()['workflow_state'] == 'todo' and task()['page'] is None
act(student, 'accept', 0, status=403)
act(student, 'submit', 0, 'Раздел удалён; готов показать замену')
assert task()['workflow_state'] == 'review' and task()['page'] is None
act(student, 'submit', 0, status=409)
act(teacher, 'return', 1, 'Нужно добавить описание нового алгоритма')
assert task()['workflow_state'] == 'todo' and task()['thread_events'][-1]['action'] == 'return'
act(student, 'submit', 2, status=400, page=999, rect=[0, 0, 1, 1])
with fitz.open(
    stream=ok(student.get(BASE + '/get_pdf/' + str(newcheck['conv_pdf_fs_id']))).content, filetype='pdf'
) as replacement:
    box = replacement[0].search_for('New title page')[0]
    size = replacement[0].rect
    region = [box.x0 / size.width, box.y0 / size.height, box.x1 / size.width, box.y1 / size.height]
act(student, 'submit', 2, 'Добавил новый раздел вместо удалённого', page=1, rect=region)
assert task()['page'] == 1 and task()['comment'] == 'Уточните удалённый абзац'
assert task()['student_response']['comment'] == 'Добавил новый раздел вместо удалённого'
act(teacher, 'accept', 3)
assert task()['workflow_state'] == 'accepted' and task()['status'] == 'resolved'
cell = next(r for r in csv_rows(teacher) if r['_id'] == new)['Комментария проверяющего']
assert 'Принято преподавателем' in cell and 'Добавил новый раздел вместо удалённого' in cell
third = upload(new, name='Third renamed revision.docx', second=True)
third_bundle = ok(student.get(BASE + '/reviews/api/' + third, timeout=30)).json()
accepted = next(r for r in third_bundle['rows'] if r['id'] == created['missing']['id'])
assert accepted['workflow_state'] == 'accepted' and len(accepted['thread_events']) == 4
third_teacher = ok(teacher.get(BASE + '/reviews/api/' + third)).json()
ok(
    teacher.post(
        BASE + '/reviews/api/' + third + '/notes/' + created['missing']['id'] + '/workflow',
        headers={'X-Review-CSRF': third_teacher['csrf']},
        json=dict(
            version=third_teacher['version'], revision=4, action='return', comment='Проверим последнюю версию ещё раз'
        ),
    )
)
Path('/tmp/workflow-proof.json').write_text(json.dumps(dict(check_id=third, note_id=created['missing']['id'])))
act(student, 'submit', 4, status=409)
ok(peer.get(BASE + '/reviews/api/' + third), 403)
print(
    'PASS: stable review thread; deleted section and selected replacement; student response, return and acceptance; '
    'CAS, permissions, CSV and accepted history across renamed revisions',
    flush=True,
)

spec = importlib.util.spec_from_file_location('history_reset', '/usr/src/project/scripts/reset_work_history.py')
reset = importlib.util.module_from_spec(spec)
spec.loader.exec_module(reset)
reset_db = get_client()['review-reset-test-' + uuid.uuid4().hex]
assert reset_db.name != db.name and reset_db.name.startswith('review-reset-test-')
reset.get_db = lambda: reset_db
original_argv = sys.argv
try:
    file_id = ObjectId()
    reset_db.users.insert_one(dict(username='preserved', role='teacher', password_hash='test', files=[file_id]))
    reset_db.criteria_pack.insert_one(dict(name='Preserve config'))
    reset_db.checks.insert_one(dict(_id=file_id, is_ended=True))
    reset_db.files.insert_one(dict(_id=file_id, name='test.docx'))
    reset_db['fs.files'].insert_one(dict(_id=file_id, length=3))
    reset_db['fs.chunks'].insert_one(dict(files_id=file_id, n=0, data=b'abc'))
    reset_db.review_threads.insert_one(dict(_id='work:note', state='review'))
    reset_db.create_collection('logs', capped=True, size=4096)
    reset_db.logs.insert_one(dict(message='Old check log'))
    backup = '/tmp/history-reset-' + uuid.uuid4().hex + '.zip'
    for mode in ([], ['--apply'], ['--restore']):
        sys.argv = ['reset', '--backup', backup, *mode]
        reset.main()
        if mode == ['--apply']:
            assert reset_db.checks.count_documents({}) == 0 and reset_db.users.find_one()['files'] == []
    assert reset_db.checks.count_documents({}) == 1 and reset_db.users.find_one()['files'] == [file_id]
    assert reset_db.logs.count_documents({}) == 1 and reset_db.logs.options()['capped']
finally:
    sys.argv = original_argv
    get_client().drop_database(reset_db.name)
print(
    'PASS: real MongoDB backup, checksum validation, history reset and restoration; '
    'users/config and capped logs preserved',
    flush=True,
)
