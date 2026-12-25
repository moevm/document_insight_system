import hashlib
import json
import os
import re
from datetime import datetime, timezone
from functools import lru_cache
from types import SimpleNamespace

import fitz
from bson import ObjectId
from flask import Blueprint, Flask, abort, g, jsonify, request
from gridfs import GridFSBucket
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from pymongo import MongoClient, ReturnDocument
from pymongo.errors import DuplicateKeyError

from review_module.access_policy import can_review_check
from review_module.anchors import locate_fragments
from review_module.rules import proposal_rows, review_fingerprint, validate_note
from review_module.version_anchors import capture_anchor, locate_anchor
from review_module.workflow import apply_thread, thread_key

reviews = Blueprint('reviews', __name__)
client = MongoClient(os.environ.get('MONGO_URL', 'mongodb://mongodb:27017'), serverSelectionTimeoutMS=3000)
db = client[os.environ.get('MONGO_DB', 'dis-db')]
fs = GridFSBucket(db)
notes = db['review_notes']
assignments = db['review_assignments']


@lru_cache(maxsize=1)
def ensure_indexes():
    notes.create_index([('check_id', 1), ('version', 1), ('id', 1)], unique=True)
    notes.create_index([('check_id', 1), ('version', 1)])
    assignments.create_index('check_id', unique=True)
    assignments.create_index('reviewers')
    db.review_publications.create_index([('check_id', 1), ('version', 1), ('author', 1)], unique=True)


def is_reviewer(check_id):
    return can_review_check(db, g.user, db.checks.find_one({'_id': check_id}))


def can_read_review(check):
    return bool(
        g.principal.is_authenticated and (g.principal.username == check.get('user') or is_reviewer(check['_id']))
    )


def load_check(check_id, write=False):
    if not ObjectId.is_valid(check_id):
        abort(404)
    check = db.checks.find_one({'_id': ObjectId(check_id)})
    if not check:
        abort(404)
    if not can_read_review(check) or (write and not is_reviewer(check['_id'])):
        abort(403)
    if write and (not check.get('is_ended', True) or check.get('is_failed')):
        abort(409, 'Дождитесь успешного завершения автоматической проверки.')
    ensure_indexes()
    return check


@lru_cache(maxsize=32)
def parse_pdf(pdf_id, incarnation):
    content = fs.open_download_stream(ObjectId(pdf_id)).read()
    version = hashlib.sha256(content + incarnation.encode()).hexdigest()
    imported = []
    with fitz.open(stream=content, filetype='pdf') as document:
        count = len(document)
        for page in document:
            for annotation in page.annots() or []:
                text = annotation.info.get('content', '').strip()
                if not text or len(imported) >= 500:
                    continue
                # PDF.js displays page coordinates after crop/rotation as well.
                rect = annotation.rect * page.rotation_matrix
                rect = rect & page.rect
                if rect.is_empty:
                    continue
                imported.append(
                    dict(
                        id=f'pdf-{page.number + 1}-{annotation.xref}',
                        type_id='pdf:annotation',
                        title='Комментарий из PDF',
                        message=text[:6000],
                        comment=text[:6000],
                        page=page.number + 1,
                        pages=[page.number + 1],
                        rect=[
                            rect.x0 / page.rect.width,
                            rect.y0 / page.rect.height,
                            rect.x1 / page.rect.width,
                            rect.y1 / page.rect.height,
                        ],
                        source='pdf',
                        status='suggested',
                        severity=2,
                        revision=0,
                        author=None,
                        updated_at=None,
                    )
                )
    return version, count, imported


def pdf_context(check):
    value = check.get('conv_pdf_fs_id')
    if not value or not ObjectId.is_valid(str(value)):
        abort(409, 'PDF еще не готов.')
    info = db.fs.files.find_one({'_id': ObjectId(value)}, {'uploadDate': 1, 'length': 1})
    if not info:
        abort(409, 'PDF еще не готов.')
    incarnation = f"{info.get('uploadDate')}:{info.get('length')}"
    try:
        return parse_pdf(str(value), incarnation)
    except (RuntimeError, ValueError) as error:
        abort(409, f'Не удалось открыть PDF: {error}')


def serialize(row):
    result = {}
    for key, value in row.items():
        if key in ('_id', 'check_id', 'version', 'history'):
            continue
        if isinstance(value, datetime):
            if value.tzinfo is None:
                value = value.replace(tzinfo=timezone.utc)
            value = value.isoformat()
        result[key] = value
    return result


def bundle(check, reviewer):
    version, page_count, imported = pdf_context(check)
    inherit_comments(check, version)
    proposed = proposal_rows(check, version + review_fingerprint(check), page_count) + imported
    located = locate_proposals(
        str(check['conv_pdf_fs_id']),
        version,
        tuple(
            (row['id'], row['message'], tuple(row['pages']), row.get('anchor_quote', ''))
            for row in proposed
            if row['source'] == 'auto'
        ),
    )
    for row in proposed:
        if row['id'] in located:
            row.update(located[row['id']])
            if row.get('page') and row['page'] not in row['pages']:
                row['pages'] = [row['page'], *row['pages']]
    saved = [serialize(n) for n in notes.find({'check_id': check['_id'], 'version': version})]
    automatic = [dict(row, read_only=True) for row in proposed]
    published = [row for row in saved if row.get('source') == 'manual' and not row.get('draft_only')]
    published.extend(
        dict(row, source='manual', read_only=True)
        for row in saved
        if row.get('source') == 'auto'
        and row.get('author')
        and row.get('status') in ('confirmed', 'resolved')
        and row.get('comment')
        and row['comment'] not in (row.get('summary'), row.get('message'))
    )
    published_revisions = {}
    for publication in db.review_publications.find({'check_id': check['_id'], 'version': version}):
        published.extend(dict(row, draft_only=False) for row in publication.get('notes', []))
        if reviewer and publication.get('author') == g.principal.username:
            published_revisions.update(publication.get('note_revisions', {}))
    if reviewer:
        manual = [row for row in saved if row.get('source') == 'manual' and row.get('author') == g.principal.username]
        seen = {row['id'] for row in manual}
        manual.extend(row for row in published if row['id'] not in seen)
        for row in manual:
            row['read_only'] = row.get('read_only', False) or row.get('author') != g.principal.username
            if not row['read_only']:
                row.setdefault('draft_only', False)
                if published_revisions:
                    row['draft_only'] = published_revisions.get(row['id']) != row.get('revision')
    else:
        manual = [row for row in published if row.get('status') in ('confirmed', 'resolved')]
    unique = {row['id']: row for row in manual}
    threads = {
        item['_id']: item
        for item in db.review_threads.find({'_id': {'$in': [thread_key(check, key) for key in unique]}})
    }
    unique = {key: apply_thread(row, threads.get(thread_key(check, key)), check) for key, row in unique.items()}
    automatic = [dict(row, id=row['id'] + '-result') if row['id'] in unique else row for row in automatic]
    rows = automatic + list(unique.values())
    rows.sort(key=lambda row: (row.get('page') or 10**6, row['id']))
    return version, page_count, rows


@lru_cache(maxsize=16)
def locate_proposals(pdf_id, version, items):
    if not items:
        return {}
    content = fs.open_download_stream(ObjectId(pdf_id)).read()
    with fitz.open(stream=content, filetype='pdf') as document:
        return locate_fragments(
            document,
            [
                dict(id=key, message=message, pages=list(pages), source='auto', anchor_quote=quote)
                for key, message, pages, quote in items
            ],
            include_candidates=True,
        )


@reviews.route('/api/<check_id>')
def read(check_id):
    check = load_check(check_id)
    reviewer = is_reviewer(check['_id'])
    version, page_count, rows = bundle(check, reviewer)
    return jsonify(
        version=version,
        page_count=page_count,
        rows=rows,
        can_review=reviewer,
        can_respond=check.get('user') == g.principal.username,
        workflow_writable=is_current_work(check),
        can_assign=bool(g.principal.is_admin),
        reviewers=(assignments.find_one({'check_id': check['_id']}) or {}).get('reviewers', []),
        publication_pending=any(row.get('draft_only') for row in rows if row.get('source') == 'manual')
        if reviewer
        else False,
        outdated_count=notes.count_documents({'check_id': check['_id'], 'version': {'$ne': version}}),
    )


def is_current_work(check):
    head = db.work_heads.find_one({'_id': check.get('work_id') or str(check['_id'])})
    return not head or head.get('head') == str(check['_id'])


@reviews.route('/api/<check_id>/notes/<note_id>/workflow', methods=['POST'])
def workflow_action(check_id, note_id):
    check = load_check(check_id)
    if not is_current_work(check) or not check.get('is_ended') or check.get('is_failed'):
        abort(409, 'Откройте последнюю успешно обработанную версию работы.')
    data = request.get_json(silent=True)
    version, _, public = bundle(check, False)
    if not isinstance(data, dict) or data.get('version') != version:
        abort(409, 'PDF изменился. Обновите страницу.')
    row = next((item for item in public if item['id'] == note_id and item['source'] == 'manual'), None)
    if not row:
        abort(404, 'Замечание не опубликовано или недоступно.')
    action = data.get('action')
    if action == 'submit':
        if check.get('user') != g.principal.username:
            abort(403)
        if row['workflow_state'] == 'accepted':
            abort(409, 'Исправление уже принято преподавателем.')
    elif action in ('accept', 'return'):
        if not is_reviewer(check['_id']) or row.get('author') != g.principal.username:
            abort(403)
    else:
        abort(400, 'Неизвестное действие.')
    comment = data.get('comment', '')
    if not isinstance(comment, str) or len(comment) > 4000:
        abort(400, 'Ответ должен содержать не более 4000 символов.')
    key = thread_key(check, note_id)
    thread = db.review_threads.find_one({'_id': key})
    expected = (thread or {}).get('revision', 0)
    if type(data.get('revision')) is not int or data['revision'] != expected:
        abort(409, 'Замечание уже изменено. Обновите список.')
    now = datetime.now(timezone.utc)
    event = dict(
        action=action,
        author=g.principal.username,
        comment=comment.strip(),
        check_id=str(check['_id']),
        number=check.get('submission_number', 1),
        at=now,
    )
    values = dict(state={'submit': 'review', 'accept': 'accepted', 'return': 'todo'}[action], updated_at=now)
    if action == 'submit':
        try:
            placement = validate_note(
                dict(comment='Исправление', page=data.get('page'), rect=data.get('rect')), pdf_context(check)[1]
            )
        except ValueError as error:
            abort(400, str(error))
        if bool(placement['page']) != bool(placement['rect']):
            abort(400, 'Выделите область исправления на PDF или отправьте ответ без привязки.')
        with fitz.open(
            stream=fs.open_download_stream(ObjectId(check['conv_pdf_fs_id'])).read(), filetype='pdf'
        ) as document:
            anchor = capture_anchor(document, placement['page'], placement['rect'])
        values['response'] = dict(event, page=placement['page'], rect=placement['rect'], text_anchor=anchor)
        event.update(page=placement['page'])
    if thread:
        saved = db.review_threads.update_one(
            {'_id': key, 'revision': expected}, {'$set': values, '$inc': {'revision': 1}, '$push': {'events': event}}
        )
        if not saved.modified_count:
            abort(409, 'Замечание изменено в другой вкладке. Обновите список.')
    else:
        try:
            db.review_threads.insert_one(
                dict(
                    _id=key,
                    work_id=check.get('work_id') or str(check['_id']),
                    note_id=note_id,
                    author=row['author'],
                    revision=1,
                    events=[event],
                    **values,
                )
            )
        except DuplicateKeyError:
            abort(409, 'Замечание изменено в другой вкладке. Обновите список.')
    return jsonify(saved=True)


def inherit_comments(check, version):
    parent_id = check.get('previous_check_id')
    if not parent_id or not check.get('is_ended') or check.get('is_failed'):
        return
    marker = str(check['_id']) + ':' + version
    if db.review_transfers.find_one({'_id': marker}):
        return
    active = getattr(g, 'transfer_active', set())
    if marker in active or len(active) >= 100:
        abort(409, 'Некорректная цепочка версий.')
    g.transfer_active = active | {marker}
    try:
        parent = None
        visited = set()
        while parent_id:
            if parent_id in visited or not ObjectId.is_valid(parent_id):
                abort(409)
            visited.add(parent_id)
            parent = db.checks.find_one({'_id': ObjectId(parent_id)})
            if (
                not parent
                or parent['user'] != check['user']
                or (parent.get('work_id') or str(parent['_id'])) != check.get('work_id')
            ):
                abort(409, 'Предыдущая версия не относится к этой работе.')
            if not parent.get('is_failed'):
                break
            parent_id = parent.get('previous_check_id')
        if not parent or parent.get('is_failed'):
            db.review_transfers.update_one({'_id': marker}, {'$setOnInsert': {'count': 0}}, upsert=True)
            return
        parent_version, _, public = bundle(parent, False)
        info = db.fs.files.find_one({'_id': ObjectId(check['conv_pdf_fs_id'])})
        now = datetime.now(timezone.utc)
        count = 0
        with fitz.open(
            stream=fs.open_download_stream(ObjectId(parent['conv_pdf_fs_id'])).read(), filetype='pdf'
        ) as old_pdf:
            with fitz.open(
                stream=fs.open_download_stream(ObjectId(check['conv_pdf_fs_id'])).read(), filetype='pdf'
            ) as new_pdf:
                for row in public:
                    transferable = row.get('status') in ('confirmed', 'deferred') or (
                        row.get('workflow_state') == 'accepted' and row.get('workflow_revision', 0) > 0
                    )
                    if row.get('source') != 'manual' or not transferable:
                        continue
                    anchor = row.get('text_anchor') or capture_anchor(old_pdf, row.get('page'), row.get('rect'))
                    placement = locate_anchor(new_pdf, anchor)
                    origin_id = row.get('origin_check_id') or str(parent['_id'])
                    origin_page = row.get('origin_page') or row.get('page')
                    origin_number = row.get('origin_number') or parent.get('submission_number', 1)
                    origin_url = row.get('origin_url') or f'/results/{origin_id}#review={row["id"]}' + (
                        f'&page={origin_page}' if origin_page else ''
                    )
                    identity = dict(check_id=check['_id'], version=version, id=row['id'])
                    inherited = {
                        k: v
                        for k, v in row.items()
                        if k
                        not in (
                            'thread_id',
                            'workflow_state',
                            'workflow_revision',
                            'thread_events',
                            'student_response',
                            'source_location',
                            'original_url',
                        )
                    }
                    inherited.update(identity)
                    inherited.update(placement)
                    inherited.update(
                        pages=[placement['page']] if placement['page'] else [],
                        text_anchor=anchor,
                        origin_check_id=origin_id,
                        origin_page=origin_page,
                        origin_number=origin_number,
                        origin_url=origin_url,
                        previous_check_id=str(parent['_id']),
                        previous_pdf_version=parent_version,
                        revision=1,
                        updated_at=now,
                        draft_only=False,
                        history=[],
                        pdf_id=str(info['_id']),
                        pdf_incarnation=f"{info.get('uploadDate')}:{info.get('length')}",
                    )
                    inherited.pop('read_only', None)
                    notes.update_one(identity, {'$setOnInsert': inherited}, upsert=True)
                    count += 1
        db.review_transfers.update_one(
            {'_id': marker}, {'$setOnInsert': {'count': count, 'completed_at': now}}, upsert=True
        )
    finally:
        g.transfer_active = active


def save_comment(check, data, note_id=None):
    version, count, _ = pdf_context(check)
    if not isinstance(data, dict) or data.get('version') != version:
        abort(409, 'PDF изменился. Обновите страницу.')
    try:
        validated = validate_note(data, count)
    except ValueError as error:
        abort(400, str(error))
    if validated['page'] is None and not (
        note_id
        and notes.find_one(
            dict(check_id=check['_id'], version=version, id=note_id, source='manual', origin_check_id={'$exists': True})
        )
    ):
        abort(400, 'Укажите страницу PDF.')
    with fitz.open(
        stream=fs.open_download_stream(ObjectId(check['conv_pdf_fs_id'])).read(), filetype='pdf'
    ) as document:
        anchor = capture_anchor(document, validated['page'], validated['rect'])
    now = datetime.now(timezone.utc)
    pdf_info = db.fs.files.find_one({'_id': ObjectId(check['conv_pdf_fs_id'])})
    pdf_metadata = dict(
        pdf_id=str(pdf_info['_id']), pdf_incarnation=f"{pdf_info.get('uploadDate')}:{pdf_info.get('length')}"
    )
    if note_id is None:
        client_id = data.get('client_id', '')
        if client_id and (not isinstance(client_id, str) or not re.fullmatch(r'[a-zA-Z0-9-]{10,80}', client_id)):
            abort(400, 'Некорректный идентификатор черновика.')
        key = (
            hashlib.sha256((g.principal.username + ':' + client_id).encode()).hexdigest()[:24]
            if client_id
            else str(ObjectId())
        )
        note_id = 'note-' + key
        identity = dict(check_id=check['_id'], version=version, id=note_id)
        row = dict(
            validated,
            **identity,
            source='manual',
            message='',
            type_id='manual:content',
            pages=[validated['page']],
            author=g.principal.username,
            revision=1,
            updated_at=now,
            draft_only=True,
            history=[],
            text_anchor=anchor,
            **pdf_metadata,
        )
        try:
            notes.insert_one(row)
        except DuplicateKeyError:
            existing = notes.find_one(identity)
            if (
                not existing
                or existing.get('author') != g.principal.username
                or any(existing.get(key) != value for key, value in validated.items())
            ):
                abort(409, 'Черновик уже изменён. Обновите страницу.')
            return existing
        return row
    if not isinstance(note_id, str):
        abort(400, 'Некорректный идентификатор комментария.')
    if not note_id.startswith('note-'):
        abort(400, 'Автопроверка доступна для просмотра и не требует подтверждения.')
    identity = dict(check_id=check['_id'], version=version, id=note_id)
    existing = notes.find_one(identity)
    if not existing:
        abort(404)
    if existing.get('source') != 'manual' or existing.get('author') != g.principal.username:
        abort(403)
    revision = data.get('revision')
    if type(revision) is not int or revision != existing.get('revision'):
        abort(409, 'Комментарий уже изменён. Обновите список.')
    if not existing.get('draft_only'):
        # Preserve an already visible legacy comment before the first draft edit.
        publication_identity = dict(check_id=check['_id'], version=version, author=g.principal.username)
        legacy_rows = list(notes.find(dict(publication_identity, source='manual', draft_only={'$ne': True})))
        snapshots = [
            dict(serialize(item), draft_only=False)
            for item in legacy_rows
            if item.get('status') in ('confirmed', 'resolved')
        ]
        db.review_publications.update_one(
            publication_identity,
            {
                '$setOnInsert': dict(
                    notes=snapshots,
                    note_revisions={item['id']: item['revision'] for item in legacy_rows},
                    digest='legacy',
                    revision=0,
                    published_at=now,
                    history=[],
                    **pdf_metadata,
                )
            },
            upsert=True,
        )
    previous = {k: v for k, v in existing.items() if k not in ('_id', 'history', 'check_id', 'version')}
    values = dict(
        validated,
        text_anchor=anchor or existing.get('text_anchor'),
        pages=[validated['page']],
        revision=revision + 1,
        updated_at=now,
        draft_only=True,
    )
    if validated['page'] and validated['rect']:
        values['transfer_state'] = 'matched'
    row = notes.find_one_and_update(
        dict(identity, revision=revision),
        {'$set': values, '$push': {'history': {'$each': [previous], '$slice': -100}}},
        return_document=ReturnDocument.AFTER,
    )
    if row is None:
        abort(409, 'Комментарий изменён в другой вкладке. Обновите список.')
    return row


def publish_comments(check, version):
    identity = dict(check_id=check['_id'], version=version, author=g.principal.username)
    own = list(notes.find(dict(identity, source='manual')))
    snapshots = [
        dict(serialize(row), draft_only=False) for row in own if row.get('status') in ('confirmed', 'resolved')
    ]
    revisions = {row['id']: row['revision'] for row in own}
    digest = hashlib.sha256(
        json.dumps({'notes': snapshots, 'revisions': revisions}, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()
    pdf_info = db.fs.files.find_one({'_id': ObjectId(check['conv_pdf_fs_id'])})
    for _ in range(3):
        previous = db.review_publications.find_one(identity)
        if previous and previous.get('digest') == digest:
            return len(snapshots)
        now = datetime.now(timezone.utc)
        values = dict(
            notes=snapshots,
            pdf_id=str(check['conv_pdf_fs_id']),
            pdf_incarnation=f"{pdf_info.get('uploadDate')}:{pdf_info.get('length')}",
            note_revisions=revisions,
            digest=digest,
            published_at=now,
            revision=(previous or {}).get('revision', 0) + 1,
        )
        if previous:
            event = dict(
                revision=previous['revision'],
                published_at=previous['published_at'],
                notes=[{'id': row['id'], 'revision': row['revision']} for row in previous.get('notes', [])],
            )
            result = db.review_publications.update_one(
                dict(identity, revision=previous['revision']), {'$set': values, '$push': {'history': event}}
            )
            if result.modified_count:
                return len(snapshots)
        else:
            try:
                db.review_publications.insert_one(dict(identity, **values, history=[]))
                return len(snapshots)
            except DuplicateKeyError:
                pass
    abort(409, 'Публикация изменена в другой вкладке. Повторите попытку.')


@reviews.route('/api/<check_id>/notes', methods=['POST'])
def create(check_id):
    check = load_check(check_id, write=True)
    row = save_comment(check, request.get_json(silent=True))
    return jsonify(row=serialize(row)), 201


@reviews.route('/api/<check_id>/notes/<note_id>', methods=['PATCH'])
def update(check_id, note_id):
    check = load_check(check_id, write=True)
    row = save_comment(check, request.get_json(silent=True), note_id)
    return jsonify(row=serialize(row))


@reviews.route('/api/<check_id>/leave', methods=['POST'])
def leave(check_id):
    check = load_check(check_id, write=True)
    data = request.get_json(silent=True)
    version, _, _ = pdf_context(check)
    if not isinstance(data, dict) or data.get('version') != version or type(data.get('publish')) is not bool:
        abort(409, 'Обновите страницу перед сохранением или публикацией.')
    pending = data.get('pending')
    if pending:
        if not isinstance(pending, dict):
            abort(400)
        save_comment(check, dict(pending, version=version), pending.get('id'))
    published = publish_comments(check, version) if data['publish'] else None
    return jsonify(saved=True, published=published)


@reviews.route('/api/<check_id>/notes/<note_id>/history', methods=['GET'])
def comment_history(check_id, note_id):
    check = load_check(check_id, write=True)
    version, _, _ = pdf_context(check)
    row = notes.find_one(dict(check_id=check['_id'], version=version, id=note_id, author=g.principal.username))
    if not row:
        abort(404)
    return jsonify(history=[serialize(item) for item in row.get('history', [])])


@reviews.route('/api/<check_id>/reviewers', methods=['PUT'])
def assign(check_id):
    check = load_check(check_id)
    if not g.principal.is_admin:
        abort(403)
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify(error='Ожидается объект JSON.'), 400
    names = data.get('reviewers')
    if not isinstance(names, list) or len(names) > 10 or any(not isinstance(n, str) or not n.strip() for n in names):
        return jsonify(error='Укажите до 10 логинов преподавателей.'), 400
    names = list(dict.fromkeys(n.strip() for n in names))
    if db.users.count_documents({'username': {'$in': names}}) != len(names):
        return jsonify(error='Один из пользователей не найден. Сначала создайте его учетную запись.'), 400
    assignments.update_one({'check_id': check['_id']}, {'$set': {'reviewers': names}}, upsert=True)
    return jsonify(reviewers=names)


@reviews.errorhandler(400)
@reviews.errorhandler(403)
@reviews.errorhandler(404)
@reviews.errorhandler(409)
def review_error(error):
    return jsonify(error=error.description), error.code


@reviews.route('/internal/access/<check_id>')
def access(check_id):
    if not ObjectId.is_valid(check_id):
        abort(404)
    return jsonify(can_review=is_reviewer(ObjectId(check_id)))


def create_app():
    app = Flask(__name__)
    app.config['MAX_CONTENT_LENGTH'] = 65536
    key = os.environ.get('REVIEW_SERVICE_KEY', '')
    if len(key) < 32:
        raise RuntimeError('REVIEW_SERVICE_KEY must contain at least 32 characters')
    signer = URLSafeTimedSerializer(key, salt='dis-review-principal-v1')

    @app.before_request
    def authenticate():
        if request.path == '/healthz':
            return None
        authorization = request.headers.get('Authorization', '')
        if not authorization.startswith('Bearer '):
            abort(401)
        try:
            claims = signer.loads(authorization[7:], max_age=30)
        except (BadSignature, SignatureExpired):
            abort(401)
        if not isinstance(claims, dict) or claims.get('aud') != 'review' or not isinstance(claims.get('username'), str):
            abort(401)
        user = db.users.find_one(
            {'username': claims['username']}, {'username': 1, 'is_admin': 1, 'role': 1, 'group_id': 1}
        )
        if not user:
            abort(401)
        g.user = user
        g.principal = SimpleNamespace(
            username=user['username'], is_admin=bool(user.get('is_admin')), is_authenticated=True
        )

    @app.route('/healthz')
    def health():
        try:
            client.admin.command('ping')
        except Exception:
            return jsonify(status='unavailable'), 503
        return jsonify(status='ok', module='review')

    app.register_blueprint(reviews)
    return app
