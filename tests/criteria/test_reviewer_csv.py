import csv
import io
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import Mock

from bson import ObjectId
from flask import Flask


def test_csv_uses_published_snapshot_and_does_not_expose_private_edits(monkeypatch):
    from app.db.methods import reviewer_comments as module

    identifier, pdf_id = ObjectId(), ObjectId()
    stamp = datetime(2026, 1, 1)
    info = dict(_id=pdf_id, uploadDate=stamp, length=10)
    check = dict(_id=identifier, conv_pdf_fs_id=pdf_id)
    old = dict(
        id='note-one', source='manual', status='confirmed', page=2, comment='Публичный текст, "кавычки"\nВторая строка'
    )
    publication = dict(
        check_id=identifier, author='teacher', pdf_id=str(pdf_id), pdf_incarnation=f'{stamp}:10', notes=[old]
    )
    draft = dict(old, check_id=identifier, author='teacher', draft_only=True, comment='PRIVATE EDIT')
    db = SimpleNamespace(
        fs=SimpleNamespace(files=SimpleNamespace(find=Mock(return_value=[info]))),
        review_publications=SimpleNamespace(find=Mock(return_value=[publication])),
        review_notes=SimpleNamespace(find=Mock(return_value=[draft])),
    )
    monkeypatch.setattr(module, 'get_db', lambda: db)
    exported = module.published_comments(iter([check]), 'http://localhost:8080')[identifier]
    assert old['comment'] in exported and 'PRIVATE' not in exported
    assert f'/results/{identifier}#review=note-one&page=2' in exported
    assert exported.startswith('1. ')


def test_csv_download_round_trips_unicode_quotes_and_newlines(monkeypatch):
    from app.db.methods.reviewer_comments import COLUMN
    from app.routes import get_csv as module

    comment = '1. Текст, "цитата"\nЕщё строка'
    monkeypatch.setattr(module, 'check_export_access', lambda: True)
    monkeypatch.setattr(module, 'get_stats', lambda: [{'filename': 'отчёт.docx', COLUMN: comment}])
    app = Flask(__name__)
    app.register_blueprint(module.get_csv, url_prefix='/get_csv')
    response = app.test_client().get('/get_csv/')
    assert response.status_code == 200 and response.data.startswith(b'\xef\xbb\xbf')
    rows = list(csv.DictReader(io.StringIO(response.data.decode('utf-8-sig'))))
    assert rows[0][COLUMN] == comment and rows[0]['filename'] == 'отчёт.docx'
    monkeypatch.setattr(module, 'get_stats', lambda: [])
    assert COLUMN in app.test_client().get('/get_csv/').data.decode('utf-8-sig')
