import os

from flask import abort, request
from flask_login import current_user

from app.db.methods import check as check_methods
from app.server_consts import URL_DOMEN
from app.utils import checklist_filter, format_check_for_table


def check_access_token(access_token):
    # if request has access_token, and it's equal to ACCESS_TOKEN from env -> accept, esle - check user
    return access_token and (access_token == os.environ.get('ACCESS_TOKEN'))


def check_export_access():
    return check_access_token(request.args.get('access_token', None)) or (
        current_user.is_authenticated and (current_user.is_admin or getattr(current_user, 'role', '') == 'teacher')
    )


def get_query(req):
    try:
        filter_query = checklist_filter(req.args, is_admin=bool(check_access_token(req.args.get('access_token'))))
    except ValueError as error:
        abort(400, description=str(error))
    limit = False
    offset = False
    sort = req.args.get("sort", "")
    sort = 'upload-date' if not sort else sort
    order = req.args.get("order", "")
    order = 'desc' if not order else order
    sort = "_id" if sort == "upload-date" else sort
    latest = True if req.args.get("latest") else False
    return dict(filter=filter_query, limit=limit, offset=offset, sort=sort, order=order, latest=latest)


def get_stats():
    rows, _ = check_methods.get_checks(**get_query(request))
    rows = list(rows)
    from app.access_policy import can_read_check
    from app.db.methods.client import get_db
    from app.db.methods.reviewer_comments import COLUMN, published_comments

    if not check_access_token(request.args.get('access_token')):
        rows = [row for row in rows if can_read_check(get_db(), current_user.pack(), row)]
    comments = published_comments(rows, URL_DOMEN or request.url_root.rstrip('/'))
    return [dict(format_check_for_table(item, set_link=URL_DOMEN), **{COLUMN: comments[item['_id']]}) for item in rows]
