# позже удалить

from flask import Blueprint, render_template_string
from flask_login import login_required

document_diff = Blueprint('document_diff', __name__)


@document_diff.route('/<string:first_id>/<string:second_id>')
@login_required
def document_diff_page(first_id, second_id):
    return render_template_string(
        '''<!doctype html><title>Сравнение документов</title>
        <h1>Сравнение документов</h1>
        <p>Модуль визуального сравнения будет подключён после мержа PR 856.</p>
        <p>Источник: {{ first_id }}<br>Проверяемый документ: {{ second_id }}</p>''',
        first_id=first_id,
        second_id=second_id,
    )
