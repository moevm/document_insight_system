from datetime import datetime

import pymongo
from gridfs import NoFile

from app.db.db_main import get_checks_collection, get_files_info_collection, get_users_collection
from app.db.methods.client import get_db, get_fs
from app.db.types.Check import Check

db = get_db()
fs = get_fs()

checks_collection = get_checks_collection()

users_collection = get_users_collection()
files_info_collection = get_files_info_collection()


def add_check(file_id, check):
    checks_id = checks_collection.insert_one(check.pack()).inserted_id
    files_info_collection.update_one({'_id': file_id}, {"$push": {'checks': checks_id}})
    return checks_id


def update_check(check):
    return bool(checks_collection.find_one_and_replace({'_id': check._id}, check.pack()))


def update_check_result(check):
    result_fields = ('enabled_checks', 'score', 'is_passed', 'is_passbacked', 'is_failed', 'is_ended')
    packed_check = check.pack()
    return checks_collection.update_one(
        {'_id': check._id},
        {'$set': {field: packed_check[field] for field in result_fields if field in packed_check}},
    )


def get_check(checks_id):
    checks = checks_collection.find_one({'_id': checks_id})
    if checks is not None:
        return Check(checks)
    return None


def _scored_criteria_expr():
    return {
        '$filter': {
            'input': '$enabled_checks',
            'as': 'criterion',
            'cond': {'$ne': [{'$ifNull': ['$$criterion.warning', False]}, True]},
        }
    }


def _avg_score_expr():
    criteria = _scored_criteria_expr()
    return {
        '$let': {
            'vars': {'criteria': criteria},
            'in': {
                '$cond': [
                    {'$gt': [{'$size': '$$criteria'}, 0]},
                    {
                        '$round': [
                            {
                                '$divide': [
                                    {
                                        '$reduce': {
                                            'input': '$$criteria',
                                            'initialValue': 0,
                                            'in': {'$add': ['$$value', '$$this.score']},
                                        }
                                    },
                                    {'$size': '$$criteria'},
                                ]
                            },
                            3,
                        ]
                    },
                    0,
                ]
            },
        }
    }


def _has_failed_priority_expr():
    return {
        '$anyElementTrue': [
            {
                '$map': {
                    'input': '$enabled_checks',
                    'as': 'criterion',
                    'in': {
                        '$and': [
                            {'$eq': [{'$ifNull': ['$$criterion.priority', False]}, True]},
                            {'$eq': ['$$criterion.score', 0]},
                        ]
                    },
                }
            }
        ]
    }


def finish_check_with_tesseract_result(check_id, criterion_id, tesseract_result, min_score):
    verdict, tesseract_score = tesseract_result
    check_filter = {
        '_id': check_id,
        'is_ended': False,
        'is_failed': {'$ne': True},
        'enabled_checks.id': criterion_id,
    }

    return checks_collection.update_one(
        check_filter,
        [
            {
                '$set': {
                    'enabled_checks': {
                        '$map': {
                            'input': '$enabled_checks',
                            'as': 'criterion',
                            'in': {
                                '$cond': [
                                    {'$eq': ['$$criterion.id', criterion_id]},
                                    {
                                        '$mergeObjects': [
                                            '$$criterion',
                                            {
                                                'verdict': {'$literal': verdict},
                                                'score': {'$literal': tesseract_score},
                                            },
                                        ]
                                    },
                                    '$$criterion',
                                ]
                            },
                        }
                    }
                }
            },
            {
                '$set': {
                    'score': {
                        '$cond': [
                            _has_failed_priority_expr(),
                            0,
                            _avg_score_expr(),
                        ]
                    },
                    'is_passed': {
                        '$and': [
                            {'$not': [_has_failed_priority_expr()]},
                            {'$gte': [_avg_score_expr(), min_score]},
                        ]
                    },
                    'is_ended': True,
                }
            },
        ],
    )


def get_checks_pdf(checks_id):
    checks = checks_collection.find_one({'_id': checks_id})
    pdf_id = checks.get('conv_pdf_fs_id')
    try:
        return fs.open_download_stream(pdf_id)
    except NoFile:
        return None


def delete_check(presentation, checks_id):
    if checks_id in presentation.checks:
        files_info_collection.update_one({'_id': presentation._id}, {"$pull": {'checks': checks_id}})
        checks = Check(checks_collection.find_one_and_delete({'_id': checks_id}))
        fs.delete(checks_id)
        return presentation, checks
    else:
        return presentation, get_check(checks_id)


def get_unpassed_checks():
    return checks_collection.find({'is_passbacked': False})


def set_passbacked_flag(checks_id, flag):
    upd_check = {"$set": {}}
    upd_check['$set']['is_passbacked'] = flag

    if flag is None:
        # flag = None - if user without passback
        upd_check['$set']['lms_passback_time'] = None
    elif flag:
        upd_check['$set']['lms_passback_time'] = datetime.now()

    check = checks_collection.update_one({'_id': checks_id}, upd_check)
    return check if check else None


def get_latest_users_check(filter=None):
    return get_latest_check_cursor(filter or {}, limit=0)


def get_latest_user_check_by_moodle(moodle_id):
    return list(db.checks.find({'lms_user_id': moodle_id}).sort('_id', -1).limit(1))


def get_latest_check_cursor(filter=None, limit=10, offset=0, sort=None, order=None):
    sort = {'upload-date': '_id', 'moodle-date': 'lms_passback_time'}.get(sort, sort) or '_id'
    rows = [{'$sort': {sort: 1 if order == 'asc' else -1, **({'_id': -1} if sort != '_id' else {})}}]
    if offset:
        rows.append({'$skip': offset})
    if limit:
        rows.append({'$limit': limit})
    pipeline = [
        {'$match': filter or {}},
        {'$sort': {'_id': -1}},
        {'$group': {'_id': '$user', 'check': {'$first': '$$ROOT'}}},
        {'$replaceRoot': {'newRoot': '$check'}},
        {'$facet': {'rows': rows, 'count': [{'$count': 'total'}]}},
    ]
    if not limit and not offset:
        all_rows = list(checks_collection.aggregate(pipeline[:-1] + rows))
        return all_rows, len(all_rows)
    result = next(iter(checks_collection.aggregate(pipeline)), {'rows': [], 'count': []})
    return result['rows'], result['count'][0]['total'] if result['count'] else 0


def get_latest_checks_by_filename(criteria=None, check_types=None, check_id_range=None):
    check_types = check_types or ['report', 'pres']
    match = {
        'file_type.type': {'$in': check_types},
        'filename': {'$ne': ''},
        'is_failed': {'$ne': True},
        'is_ended': {'$ne': False},
    }
    if check_id_range:
        match['_id'] = check_id_range
    if criteria:
        if isinstance(criteria, str):
            criteria = [criteria]
        match['criteria'] = {'$in': list(criteria)}
    return checks_collection.aggregate(
        [
            {'$match': match},
            {'$sort': {'filename': 1, '_id': -1}},
            {'$group': {'_id': '$filename', 'check': {'$first': '$$ROOT'}}},
            {'$replaceRoot': {'newRoot': '$check'}},
        ]
    )


def get_latest_report_checks_by_filename():
    return get_latest_checks_by_filename(check_types=['report'])


def get_latest_checks_by_filename(criteria=None, check_types=None, check_id_range=None):
    check_types = check_types or ['report', 'pres']
    match = {
        'file_type.type': {'$in': check_types},
        'filename': {'$ne': ''},
        'is_failed': {'$ne': True},
        'is_ended': {'$ne': False},
    }
    if check_id_range:
        match['_id'] = check_id_range
    if criteria:
        if isinstance(criteria, str):
            criteria = [criteria]
        match['criteria'] = {'$in': list(criteria)}
    return checks_collection.aggregate(
        [
            {'$match': match},
            {'$sort': {'filename': 1, '_id': -1}},
            {'$group': {'_id': '$filename', 'check': {'$first': '$$ROOT'}}},
            {'$replaceRoot': {'newRoot': '$check'}},
        ]
    )


def get_latest_report_checks_by_filename():
    return get_latest_checks_by_filename(check_types=['report'])


def get_checks(filter=None, latest=None, limit=10, offset=0, sort=None, order=None):
    filter = filter or {}
    if latest:
        return get_latest_check_cursor(filter, limit, offset, sort, order)
    else:
        return get_checks_cursor(filter, limit, offset, sort, order)


def get_checks_cursor(filter=None, limit=10, offset=0, sort=None, order=None):
    filter = filter or {}
    sort = 'lms_passback_time' if sort == 'moodle-date' else sort

    count = checks_collection.count_documents(filter)
    rows = checks_collection.find(filter)

    if sort and order in ('asc', 'desc'):
        rows = rows.sort(
            [(sort, pymongo.ASCENDING if order == 'asc' else pymongo.DESCENDING)]
            + ([('_id', -1)] if sort != '_id' else [])
        )

    rows = rows.skip(offset) if offset else rows
    rows = rows.limit(limit) if limit else rows

    return rows, count
