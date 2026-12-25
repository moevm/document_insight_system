import hashlib

from bson import ObjectId

from app.db.methods.client import get_db, get_fs

COLUMN = 'Комментария проверяющего'


def published_comments(checks, base_url=''):
    checks = list(checks)
    db = get_db()
    by_id = {c['_id']: c for c in checks}
    values = {identifier: {} for identifier in by_id}
    files = {
        str(f['_id']): f
        for f in db.fs.files.find(
            {
                '_id': {
                    '$in': [
                        ObjectId(str(c['conv_pdf_fs_id']))
                        for c in checks
                        if ObjectId.is_valid(str(c.get('conv_pdf_fs_id', '')))
                    ]
                }
            }
        )
    }
    hashes = {}

    def current(row):
        check = by_id.get(row['check_id'])
        info = files.get(str(check.get('conv_pdf_fs_id'))) if check else None
        if not info:
            return False
        incarnation = f"{info.get('uploadDate')}:{info.get('length')}"
        if row.get('pdf_id'):
            return row['pdf_id'] == str(info['_id']) and row.get('pdf_incarnation') == incarnation
        if check['_id'] not in hashes:
            hashes[check['_id']] = hashlib.sha256(
                get_fs().open_download_stream(info['_id']).read() + incarnation.encode()
            ).hexdigest()
        return row.get('version') == hashes[check['_id']]

    publications = set()
    for row in db.review_publications.find({'check_id': {'$in': list(by_id)}}):
        if current(row):
            publications.add((row['check_id'], row['author']))
            for note in row.get('notes', []):
                if note.get('source') == 'manual' and note.get('status') in ('confirmed', 'resolved'):
                    values[row['check_id']][note['id']] = note
    for note in db.review_notes.find(
        {'check_id': {'$in': list(by_id)}, 'draft_only': {'$ne': True}, 'status': {'$in': ['confirmed', 'resolved']}}
    ):
        if (note['check_id'], note.get('author')) in publications or not current(note):
            continue
        if note.get('source') == 'manual' or (
            note.get('source') == 'auto'
            and note.get('author')
            and note.get('comment')
            and note['comment'] not in (note.get('summary'), note.get('message'))
        ):
            values[note['check_id']][note['id']] = note
    result = {}
    thread_collection = getattr(db, 'review_threads', None)
    thread_ids = [
        f"{by_id[identifier].get('work_id') or identifier}:{note_id}"
        for identifier, items in values.items()
        for note_id in items
    ]
    threads = (
        {item['_id']: item for item in thread_collection.find({'_id': {'$in': thread_ids}})}
        if thread_collection is not None
        else {}
    )
    for identifier, notes in values.items():
        lines = []
        for number, note in enumerate(sorted(notes.values(), key=lambda n: (n.get('page') or 10**6, n['id'])), 1):
            thread = threads.get(f"{by_id[identifier].get('work_id') or identifier}:{note['id']}", {})
            response = thread.get('response') or {}
            current_response = response.get('check_id') == str(identifier)
            place = f"стр. {note['page']}" if note.get('page') else 'место в новой версии не найдено'
            state = 'Исправлено; ' if note.get('status') == 'resolved' else ''
            if thread.get('state') == 'accepted':
                state = 'Принято преподавателем; '
            elif thread.get('state') == 'review' and current_response:
                state = 'На проверке; '
            if current_response and response.get('page'):
                place = f"исправление на стр. {response['page']}"
            link = (
                base_url.rstrip('/')
                + f'/results/{identifier}#review={note["id"]}'
                + (
                    f'&page={response["page"]}'
                    if current_response and response.get('page')
                    else f'&page={note["page"]}'
                    if note.get('page')
                    else ''
                )
            )
            lines.append(f"{number}. [{state}{place}] {note.get('comment') or note.get('title', '')}\n{link}")
            if current_response and response.get('comment'):
                lines[-1] += '\nОтвет студента: ' + response['comment']
        result[identifier] = '\n\n'.join(lines)
    return result
