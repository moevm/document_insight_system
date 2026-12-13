from bson import ObjectId
from pymongo import UpdateOne

from app.db.db_main import get_shingle_index_collection

collection = get_shingle_index_collection()
collection.create_index('docs')

BATCH = 10_000
ALGORITHMS = {'shingle', 'super_shingle'}


def _batches(items):
    items = list(items)
    for i in range(0, len(items), BATCH):
        yield items[i : i + BATCH]


def _validate_algorithm(algorithm):
    if algorithm not in ALGORITHMS:
        raise ValueError(f'Неподдерживаемый алгоритм: {algorithm}')


def _validate_document_id(document_id):
    if not isinstance(document_id, ObjectId):
        raise ValueError('document_id должен быть BSON ObjectId')
    return document_id


def _storage_hash(shingle_hash, algorithm):
    return shingle_hash if algorithm == 'shingle' else f'{algorithm}:{shingle_hash}'


def remove_document(document_id, algorithm=None):
    document_id = _validate_document_id(document_id)
    if algorithm is not None:
        _validate_algorithm(algorithm)
    query = {'docs': document_id}
    if algorithm is not None:
        query['algorithm'] = algorithm
    collection.update_many(query, {'$pull': {'docs': document_id}})


def index_document(document_id, hashes, algorithm='shingle'):
    document_id = _validate_document_id(document_id)
    _validate_algorithm(algorithm)
    remove_document(document_id, algorithm)
    for batch in _batches(hashes):
        collection.bulk_write(
            [
                UpdateOne(
                    {'_id': _storage_hash(shingle_hash, algorithm)},
                    {
                        '$addToSet': {'docs': document_id},
                        '$set': {'algorithm': algorithm},
                    },
                    upsert=True,
                )
                for shingle_hash in batch
            ],
            ordered=False,
        )


def find_documents_by_hashes(hashes, algorithm='shingle'):
    _validate_algorithm(algorithm)
    found = {}
    for batch in _batches(hashes):
        storage_hashes = [_storage_hash(shingle_hash, algorithm) for shingle_hash in batch]
        for row in collection.find({'_id': {'$in': storage_hashes}}):
            found[row['_id']] = row['docs']
    return found
