from bson import ObjectId

from app.db.db_main import get_checks_collection
from app.db.methods.client import get_db

collection = get_db()['corpus_documents']
collection.create_index('check_id')
checks_collection = get_checks_collection()
ALGORITHMS = {'shingle', 'super_shingle'}


def _object_id(value):
    return value if isinstance(value, ObjectId) else ObjectId(value)


def get_document(document_id):
    document_id = _object_id(document_id)
    return collection.find_one({'_id': document_id})


def save(document_id, normalized_text, check_id=None):
    document_id = _object_id(document_id)
    fields = {'normalized_text': normalized_text}
    update = {
        '$set': fields,
        '$setOnInsert': {'indexed': []},
    }
    if check_id is not None:
        fields['check_id'] = _object_id(check_id)
    else:
        update['$unset'] = {'check_id': ''}
    collection.update_one({'_id': document_id}, update, upsert=True)
    return document_id


def clear_indexed(document_id):
    document_id = _object_id(document_id)
    collection.update_one({'_id': document_id}, {'$set': {'indexed': []}})


def is_indexed(document_id, algorithm):
    document_id = _object_id(document_id)
    if algorithm not in ALGORITHMS:
        raise ValueError(f'Неподдерживаемый алгоритм: {algorithm}')
    return collection.count_documents({'_id': document_id, 'indexed': algorithm}, limit=1) == 1


def mark_indexed(document_id, algorithm):
    document_id = _object_id(document_id)
    if algorithm not in ALGORITHMS:
        raise ValueError(f'Неподдерживаемый алгоритм: {algorithm}')
    result = collection.update_one({'_id': document_id}, {'$addToSet': {'indexed': algorithm}})
    if result.matched_count != 1:
        raise LookupError(f'Corpus document {document_id} does not exist')


def delete_document(document_id):
    document_id = _object_id(document_id)
    return collection.delete_one({'_id': document_id})


def get_documents(document_ids):
    document_ids = [_object_id(document_id) for document_id in document_ids]
    if not document_ids:
        return {}
    documents = collection.find({'_id': {'$in': document_ids}})
    return {document['_id']: document for document in documents}


def get_filenames_by_check_ids(check_ids):
    check_ids = {_object_id(check_id) for check_id in check_ids if check_id is not None}
    if not check_ids:
        return {}
    return {
        check['_id']: check.get('filename', str(check['_id']))
        for check in checks_collection.find({'_id': {'$in': list(check_ids)}}, {'filename': 1})
    }
