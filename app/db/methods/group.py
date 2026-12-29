import hashlib

from bson import ObjectId

from app.access_policy import can_read_check, can_review_check
from app.db.methods.client import get_db, get_fs
from app.db.types.TeacherComment import TeacherComment

WORK_NAMES = {'LR': 'Лабораторная работа', 'VKR': 'ВКР', 'COURSE': 'Курсовая работа'}


def visible_groups(user):
    if user.is_admin:
        query = {}
    elif user.role == 'teacher':
        query = {'teachers': user.username}
    else:
        query = {'_id': user.group_id} if user.group_id else {'_id': None}
    return list(get_db().groups.find(query).sort('_id', 1))


def group_rows(group_id, user):
    db = get_db()
    members = list(db.users.find({'group_id': group_id}, {'username': 1, 'name': 1}))
    by_name = {member['username']: member for member in members}
    checks = list(db.checks.find({'user': {'$in': list(by_name)}}).sort('_id', -1))
    latest = {}
    for item in checks:
        latest.setdefault(item.get('work_id') or str(item['_id']), item)
    checks = list(latest.values())
    allowed = {check['_id']: check for check in checks if can_read_check(db, user.pack(), check)}
    pdf_ids = [
        ObjectId(str(c['conv_pdf_fs_id']))
        for c in allowed.values()
        if ObjectId.is_valid(str(c.get('conv_pdf_fs_id', '')))
    ]
    files = {str(info['_id']): info for info in db.fs.files.find({'_id': {'$in': pdf_ids}})}
    publications, versions = {}, {}
    comments = {check_id: {} for check_id in allowed}

    def current(record):
        check = allowed.get(record['check_id'])
        info = files.get(str(check.get('conv_pdf_fs_id'))) if check else None
        if not info:
            return False
        incarnation = f"{info.get('uploadDate')}:{info.get('length')}"
        if record.get('pdf_id'):
            return record['pdf_id'] == str(info['_id']) and record.get('pdf_incarnation') == incarnation
        if check['_id'] not in versions:
            content = get_fs().open_download_stream(info['_id']).read()
            versions[check['_id']] = hashlib.sha256(content + incarnation.encode()).hexdigest()
        return versions[check['_id']] == record.get('version')

    for publication in db.review_publications.find({'check_id': {'$in': list(allowed)}}):
        if current(publication):
            publications[(publication['check_id'], publication['author'])] = publication
            for note in publication.get('notes', []):
                comments[publication['check_id']][note['id']] = dict(note, draft_only=False)
    for note in db.review_notes.find({'check_id': {'$in': list(allowed)}}):
        if not current(note):
            continue
        own_draft = note.get('author') == user.username and can_review_check(db, user.pack(), allowed[note['check_id']])
        legacy = (
            not note.get('draft_only')
            and note.get('status') in ('confirmed', 'resolved')
            and (
                note.get('source') == 'manual'
                or (
                    note.get('source') == 'auto'
                    and note.get('author')
                    and note.get('comment')
                    and note['comment'] not in (note.get('summary'), note.get('message'))
                )
            )
        )
        if own_draft or legacy:
            publication = publications.get((note['check_id'], note.get('author')), {})
            note['draft_only'] = own_draft and publication.get('note_revisions', {}).get(note['id']) != note.get(
                'revision'
            )
            comments[note['check_id']][note['id']] = note
    result = []
    for check in checks:
        private = check['_id'] not in allowed
        row = dict(
            student=by_name[check['user']].get('name') or check['user'],
            filename=check['filename']
            + (f" · версия {check.get('submission_number', 1)}" if check.get('submission_number', 1) > 1 else ''),
            work_type=WORK_NAMES.get(check.get('file_type', {}).get('report_type'), 'Документ'),
            state='Ошибка обработки'
            if check.get('is_failed')
            else 'Проверена'
            if check.get('is_ended')
            else 'Обрабатывается',
            url=f'/results/{check["_id"]}' if not private else None,
            private=private,
            comments=[],
        )
        if not private:
            for note in comments[check['_id']].values():
                if note.get('status') == 'dismissed':
                    continue
                entity = TeacherComment(
                    note['id'],
                    str(check['_id']),
                    note.get('version', ''),
                    note.get('author') or '',
                    note.get('comment') or note['title'],
                    note.get('page') or 1,
                )
                row['comments'].append(
                    dict(
                        text=entity.comment,
                        url=(f'/results/{check["_id"]}#review={note["id"]}' if not note.get('page') else entity.link),
                        draft=bool(note.get('draft_only')),
                    )
                )
        result.append(row)
    submitted = {check['user'] for check in checks}
    for member in members:
        if member['username'] not in submitted:
            result.append(
                dict(
                    student=member.get('name') or member['username'],
                    state='Работа не загружена',
                    filename='—',
                    work_type='—',
                    url=None,
                    comments=[],
                    private=False,
                )
            )
    return result
