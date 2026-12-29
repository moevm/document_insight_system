import os

import requests
from flask_login import current_user
from itsdangerous import URLSafeTimedSerializer


def call_review(path, method='GET', payload=None):
    key = os.environ.get('REVIEW_SERVICE_KEY', '')
    if len(key) < 32:
        raise requests.ConnectionError('Review module key is not configured')
    token = URLSafeTimedSerializer(key, salt='dis-review-principal-v1').dumps(
        {'username': current_user.username, 'aud': 'review'}
    )
    return requests.request(
        method,
        os.environ.get('REVIEW_SERVICE_URL', 'http://review:8082').rstrip('/') + path,
        json=payload,
        headers={'Authorization': 'Bearer ' + token},
        timeout=(2, 15),
        allow_redirects=False,
    )


def is_reviewer(check_id):
    from bson import ObjectId

    from app.access_policy import can_review_check
    from app.db.methods.client import get_db

    if not current_user.is_authenticated or not ObjectId.is_valid(str(check_id)):
        return False
    db = get_db()
    return can_review_check(db, current_user.pack(), db.checks.find_one({'_id': ObjectId(check_id)}))


def can_read_review(check):
    from app.access_policy import can_read_check
    from app.db.methods.client import get_db

    return bool(current_user.is_authenticated and can_read_check(get_db(), current_user.pack(), check))
