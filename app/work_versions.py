from bson import ObjectId
from flask import abort
from pymongo import ReturnDocument

from app.db.methods.client import get_db


def owned_parent(identifier, username):
    if not ObjectId.is_valid(identifier):
        abort(404)
    parent = get_db().checks.find_one({'_id': ObjectId(identifier), 'user': username})
    if not parent:
        abort(403, 'Исправленную версию может загрузить только автор работы.')
    if not parent.get('is_ended'):
        abort(409, 'Дождитесь завершения обработки предыдущей версии.')
    return parent


def reserve_version(parent, identifier, username):
    db = get_db()
    if parent is None:
        root = str(identifier)
        db.work_heads.insert_one({'_id': root, 'owner': username, 'head': root, 'number': 1})
        return dict(work_id=root, previous_check_id=None, submission_number=1)
    root = parent.get('work_id') or str(parent['_id'])
    db.work_heads.update_one(
        {'_id': root},
        {'$setOnInsert': {'owner': username, 'head': str(parent['_id']), 'number': parent.get('submission_number', 1)}},
        upsert=True,
    )
    head = db.work_heads.find_one_and_update(
        {'_id': root, 'owner': username, 'head': str(parent['_id'])},
        {'$set': {'head': str(identifier)}, '$inc': {'number': 1}},
        return_document=ReturnDocument.AFTER,
    )
    if not head:
        abort(409, 'У работы уже есть новая версия. Откройте последнюю версию и повторите загрузку.')
    return dict(work_id=root, previous_check_id=str(parent['_id']), submission_number=head['number'])


def versions_for(check):
    db = get_db()
    root = check.get('work_id') or str(check['_id'])
    query = {'user': check['user'], '$or': [{'work_id': root}, {'_id': ObjectId(root)}]}
    return list(
        db.checks.find(query, {'filename': 1, 'submission_number': 1, 'is_ended': 1}).sort(
            [('submission_number', 1), ('_id', 1)]
        )
    )
