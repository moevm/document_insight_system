"""Back up the local DB, then explicitly reset work history while preserving accounts/config.

Default: create and verify an archive. --apply clears work data from a matching archive.
Run with web/review/workers stopped. --restore restores work data into empty collections.
"""

import argparse
import hashlib
import zipfile
from pathlib import Path

from bson import BSON, decode_all, json_util

from app.db.methods.client import get_db

WORK_COLLECTIONS = (
    'checks',
    'files',
    'fs.files',
    'fs.chunks',
    'celery_check',
    'review_notes',
    'review_publications',
    'review_assignments',
    'review_transfers',
    'review_threads',
    'work_heads',
    'logs',
)


def encode(collection):
    return b''.join(BSON.encode(row) for row in collection.find().sort('_id', 1))


def read_backup(path):
    with zipfile.ZipFile(path) as archive:
        manifest = json_util.loads(archive.read('manifest.json').decode())
        content = {}
        for name, info in manifest['collections'].items():
            raw = archive.read(name + '.bson')
            assert hashlib.sha256(raw).hexdigest() == info['sha256'], name
            assert len(decode_all(raw)) == info['count'], name
            content[name] = raw
    return manifest, content


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--backup', required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--apply', action='store_true')
    mode.add_argument('--restore', action='store_true')
    args = parser.parse_args()
    db = get_db()
    path = Path(args.backup).resolve()
    project = Path(__file__).resolve().parent.parent
    assert not path.is_relative_to(project), 'Keep backups outside the project'
    if not args.apply and not args.restore:
        assert not path.exists(), 'Use a new backup filename'
        path.parent.mkdir(parents=True, exist_ok=True)
        manifest = dict(database=db.name, collections={})
        with zipfile.ZipFile(path, 'x', compression=zipfile.ZIP_DEFLATED) as archive:
            for name in sorted(db.list_collection_names()):
                raw = encode(db[name])
                archive.writestr(name + '.bson', raw)
                manifest['collections'][name] = dict(
                    count=db[name].count_documents({}),
                    sha256=hashlib.sha256(raw).hexdigest(),
                    options=db[name].options(),
                    indexes=list(db[name].list_indexes()),
                )
            archive.writestr('manifest.json', json_util.dumps(manifest))
        read_backup(path)
        print('Verified database backup:', path, flush=True)
        return
    manifest, content = read_backup(path)
    assert manifest['database'] == db.name
    protected = {
        name: encode(db[name])
        for name in db.list_collection_names()
        if name not in WORK_COLLECTIONS and name != 'users'
    }
    users = [{k: v for k, v in row.items() if k != 'files'} for row in db.users.find().sort('_id', 1)]
    if args.restore:
        assert all(db[name].count_documents({}) == 0 for name in WORK_COLLECTIONS), 'History must be empty'
        for name in WORK_COLLECTIONS:
            rows = decode_all(content.get(name, b''))
            if rows:
                db[name].insert_many(rows, ordered=True)
        for user in decode_all(content.get('users', b'')):
            db.users.update_one({'_id': user['_id']}, {'$set': {'files': user.get('files', [])}})
        print('Work history restored. Account credentials/configuration retained.', flush=True)
    else:
        assert db.checks.count_documents({'is_ended': False}) == 0, 'Wait for active checks'
        # A stale snapshot must never erase work uploaded after the backup.
        for name in WORK_COLLECTIONS:
            assert encode(db[name]) == content.get(name, b''), 'Backup is stale: ' + name
        for name in WORK_COLLECTIONS:
            if name == 'logs' and db[name].options().get('capped'):
                options = db[name].options()
                db.drop_collection(name)
                db.create_collection(name, **options)
                for index in manifest['collections'][name]['indexes']:
                    if index['name'] != '_id_':
                        db[name].create_index(list(index['key'].items()), name=index['name'])
            else:
                db[name].delete_many({})
        db.users.update_many({}, {'$set': {'files': []}})
        assert all(db[name].count_documents({}) == 0 for name in WORK_COLLECTIONS)
        print('Work history, documents and review data cleared.', flush=True)
    assert protected == {name: encode(db[name]) for name in protected}
    assert users == [{k: v for k, v in row.items() if k != 'files'} for row in db.users.find().sort('_id', 1)]
    print('Users, groups, criteria and application configuration unchanged.', flush=True)


if __name__ == '__main__':
    main()
