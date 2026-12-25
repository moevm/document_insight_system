import hmac
import secrets

import requests
from flask import Blueprint, jsonify, request, session
from flask_login import login_required

from app.review_client import call_review

reviews = Blueprint('reviews', __name__)


@reviews.route('/api/<check_id>', defaults={'resource': ''}, methods=['GET'])
@reviews.route('/api/<check_id>/<path:resource>', methods=['GET', 'POST', 'PATCH', 'PUT'])
@login_required
def proxy(check_id, resource):
    if request.method != 'GET':
        expected = session.get('review_csrf', '')
        supplied = request.headers.get('X-Review-CSRF', '')
        if not supplied and resource == 'leave':
            data = request.get_json(silent=True)
            supplied = data.get('csrf', '') if isinstance(data, dict) else ''
        if not isinstance(supplied, str):
            supplied = ''
        if not expected or not hmac.compare_digest(expected, supplied):
            return jsonify(error='Обновите страницу перед сохранением.'), 403
    path = '/api/' + check_id + ('/' + resource if resource else '')
    try:
        response = call_review(path, request.method, request.get_json(silent=True) if request.method != 'GET' else None)
        body = response.json()
    except (requests.RequestException, ValueError):
        return jsonify(error='Модуль рецензирования временно недоступен. Повторите попытку позже.'), 503
    if response.status_code == 200 and request.method == 'GET':
        if 'review_csrf' not in session:
            session['review_csrf'] = secrets.token_urlsafe(32)
        body['csrf'] = session['review_csrf']
    return jsonify(body), response.status_code, {'Cache-Control': 'no-store'}
