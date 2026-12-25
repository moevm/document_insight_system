import pandas as pd
from flask import Blueprint, Response, abort

from app.db.methods.reviewer_comments import COLUMN
from app.routes.utils import check_export_access, get_stats

get_csv = Blueprint('get_csv', __name__)


@get_csv.route('/')
def get_csv_main():
    if not check_export_access():
        abort(403)
    rows = get_stats()
    frame = pd.DataFrame(rows) if rows else pd.DataFrame(columns=[COLUMN])
    return Response(
        '\ufeff' + frame.to_csv(index=False, sep=',', decimal=','),
        content_type='text/csv; charset=utf-8',
        headers={'Content-Disposition': 'attachment; filename="reviews.csv"', 'Cache-Control': 'private, no-store'},
    )
