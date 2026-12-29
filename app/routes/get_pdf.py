import bson
from bson import ObjectId
from flask import Blueprint, Response, render_template, request
from flask_login import login_required

from app.db.methods import file as file_methods
from app.db.methods.client import get_db
from app.review_client import call_review, can_read_review
from app.root_logger import get_root_logger

db = get_db()

get_pdf = Blueprint("get_pdf", __name__, template_folder="templates", static_folder="static")
logger = get_root_logger("web")


@get_pdf.route("/<string:_id>", methods=["GET"])
@login_required
def get_pdf_main(_id):
    if not ObjectId.is_valid(_id):
        return render_template('./404.html'), 404
    check = db.checks.find_one({'conv_pdf_fs_id': {'$in': [ObjectId(_id), _id]}})
    if not check or not can_read_review(check):
        return 'У вас нет доступа к этому документу', 403
    try:
        file = file_methods.find_pdf_by_file_id(ObjectId(_id))
    except bson.errors.InvalidId:
        logger.error("_id exception in fetching pdf occured:", exc_info=True)
        return render_template("./404.html")
    if file is not None:
        content = file.read()
        variant = request.args.get('export')
        if variant is not None:
            if variant not in ('clean', 'comments'):
                return 'Неизвестный вариант PDF', 400
            rows = []
            if variant == 'comments':
                import requests

                try:
                    response = call_review('/api/' + str(check['_id']))
                    if response.status_code != 200:
                        return 'Не удалось загрузить комментарии', 503
                    rows = response.json()['rows']
                except (requests.RequestException, ValueError, KeyError):
                    return 'Модуль комментариев недоступен', 503
            from urllib.parse import quote

            from app.pdf_export import export_pdf

            content = export_pdf(content, rows)
            name = check['filename'].rsplit('.', 1)[0] + ('-comments.pdf' if variant == 'comments' else '.pdf')
            return Response(
                content,
                mimetype='application/pdf',
                headers={
                    'Content-Disposition': "attachment; filename*=UTF-8''" + quote(name),
                    'Cache-Control': 'private, no-store',
                },
            )
        return Response(content, mimetype="application/pdf")
    else:
        logger.info(f"pdf файл для проверки {_id} не найден")
        return render_template("./404.html")
