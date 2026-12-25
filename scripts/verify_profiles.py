import hashlib
import io
import os
import subprocess
import sys
import time
from pathlib import Path

import requests
from bson import ObjectId
from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH as ALIGN
from docx.shared import Cm, Pt

from app.db.methods.client import get_db
from app.main.check_packs.pack_config import LAB_CRITERIA, PROFILE_REVISION, VKR_CRITERIA

assert os.environ.get('REVIEW_TEST_ISOLATED') == '1'
db = get_db()
base = 'http://127.0.0.1:8080'
session = requests.Session()
response = session.post(
    base + '/login/',
    json={'username': 'admin', 'password_hash': hashlib.md5(os.environ['ADMIN_PASSWORD'].encode()).hexdigest()},
    timeout=20,
)
assert response.text == 'admin'


def lab(missing=False, wrong_font=False, with_tab=False):
    document = Document()
    for section in document.sections:
        section.page_width, section.page_height = Cm(21), Cm(29.7)
        section.left_margin, section.right_margin = Cm(3), Cm(1.5)
        section.top_margin = section.bottom_margin = Cm(2)
    style = document.styles['Normal']
    style.font.name, style.font.size = 'Times New Roman', Pt(14)
    style.paragraph_format.first_line_indent = Cm(1.25)
    style.paragraph_format.line_spacing = 1.5
    style.paragraph_format.alignment = ALIGN.JUSTIFY
    document.add_paragraph('ОТЧЕТ ПО ЛАБОРАТОРНОЙ РАБОТЕ')
    for title in ('Цель работы', 'Ход работы', 'Выводы'):
        if missing and title == 'Выводы':
            continue
        paragraph = document.add_heading(title, 2)
        paragraph.paragraph_format.first_line_indent = Cm(1.25)
        paragraph.paragraph_format.line_spacing = 1.5
        paragraph.alignment = ALIGN.JUSTIFY
        for run in paragraph.runs:
            run.font.name, run.font.size, run.bold = 'Times New Roman', Pt(14), True
        body = document.add_paragraph('Выполнен эксперимент и получены результаты измерений.')
        if with_tab:
            body.runs[0].text = '\t' + title + ': ' + ' '.join([body.runs[0].text] * 3)
            body.paragraph_format.first_line_indent = Cm(0)
        if wrong_font:
            body.runs[0].font.size = Pt(13)
    stream = io.BytesIO()
    document.save(stream)
    return stream.getvalue()


def upload(content, kind, parent=None):
    data = {'file_type': 'report', 'report_type': kind}
    if parent:
        data['previous_check_id'] = parent
    response = session.post(base + '/upload/', data=data, files={'file': ('profile-proof.docx', content)}, timeout=30)
    assert response.status_code == 200, response.text[:300]
    identifier = response.json()['check_id']
    deadline = time.monotonic() + 180
    while time.monotonic() < deadline:
        check = db.checks.find_one({'_id': ObjectId(identifier)})
        if check.get('is_ended'):
            assert not check.get('is_failed')
            assert check['criteria_revision'] == PROFILE_REVISION
            return check
        time.sleep(1)
    raise AssertionError('Profile test did not finish')


def compliant_vkr(cover='ВЫПУСКНАЯ КВАЛИФИКАЦИОННАЯ РАБОТА'):
    document = Document(io.BytesIO(lab()))
    body = document._element.body
    for element in list(body)[:-1]:
        body.remove(element)
    document.add_paragraph(cover)
    document.add_paragraph('Аннотация')
    document.add_paragraph('Содержание')
    for index, title in enumerate(('ВВЕДЕНИЕ', '1 Исследование', 'ЗАКЛЮЧЕНИЕ', 'СПИСОК ИСПОЛЬЗОВАННЫХ ИСТОЧНИКОВ')):
        if index:
            document.add_page_break()
        p = document.add_heading(title, 2)
        structural = not title[:1].isdigit()
        p.alignment = ALIGN.CENTER if structural else ALIGN.LEFT
        p.paragraph_format.first_line_indent = Cm(0 if structural else 1.25)
        p.paragraph_format.line_spacing = 1.5
        for run in p.runs:
            run.font.name, run.font.size, run.bold = 'Times New Roman', Pt(14), True
        document.add_paragraph(
            'Автор. Название источника. 2026.', style='List Number'
        ) if index == 3 else document.add_paragraph('В работе рассмотрен метод исследования [1].')
    stream = io.BytesIO()
    document.save(stream)
    return stream.getvalue()


valid = upload(lab(), 'LR')
assert valid['is_passed'] and valid['score'] == 1, valid['enabled_checks']
assert [c['id'] for c in valid['enabled_checks']] == [r[0] for r in LAB_CRITERIA]
missing = upload(lab(missing=True), 'LR')
assert next(c for c in missing['enabled_checks'] if c['id'] == 'moevm_sections_check')['score'] == 0
font = upload(lab(wrong_font=True), 'LR')
assert next(c for c in font['enabled_checks'] if c['id'] == 'moevm_format_check')['score'] == 0
tabbed = upload(lab(with_tab=True), 'LR')
assert tabbed['is_passed'], tabbed['enabled_checks']
tab_issues = next(c for c in tabbed['enabled_checks'] if c['id'] == 'moevm_format_check')['issues']
assert not [i for i in tab_issues if i.get('property') == 'first_line_indent_cm' and i.get('reason') != 'visual_indent']
assert next(c for c in tabbed['enabled_checks'] if c['id'] == 'moevm_format_check')['measured_indents']
thesis = upload(lab(), 'VKR')
assert [c['id'] for c in thesis['enabled_checks']] == [r[0] for r in VKR_CRITERIA]
assert next(c for c in thesis['enabled_checks'] if c['id'] == 'moevm_vkr_sections_check')['score'] == 0
assert next(c for c in thesis['enabled_checks'] if c['id'] == 'moevm_work_title_check')['score'] == 0
assert thesis['file_type']['report_type'] == 'VKR'
title_bundle = session.get(base + '/reviews/api/' + str(thesis['_id']), timeout=30).json()
title_row = next(r for r in title_bundle['rows'] if r.get('type_id') == 'report:moevm_work_title_check')
assert title_row['page'] == 1 and title_row['pages'] == [1]
wrong_title = upload(compliant_vkr(), 'LR')
assert next(c for c in wrong_title['enabled_checks'] if c['id'] == 'moevm_work_title_check')['score'] == 0
assert wrong_title['file_type']['report_type'] == 'LR'
old_rows = thesis['enabled_checks']
db.checks.update_one(
    {'_id': thesis['_id']}, {'$set': {'enabled_checks': old_rows, 'criteria_revision': 'moevm-2026-11-07.3'}}
)
refresh = subprocess.run(
    [
        sys.executable,
        str(Path('/usr/src/project/scripts/refresh_managed_profiles.py')),
        '--apply',
        '--backup',
        '/tmp/profile-delta-before.json',
        '--ids',
        str(thesis['_id']),
    ],
    capture_output=True,
    text=True,
)
assert refresh.returncode == 0, refresh.stdout + refresh.stderr
updated = db.checks.find_one({'_id': thesis['_id']})
assert updated['criteria_revision'] == PROFILE_REVISION and updated['file_type']['report_type'] == 'VKR'
assert updated['conv_pdf_fs_id'] == thesis['conv_pdf_fs_id']
assert next(c for c in updated['enabled_checks'] if c['id'] == 'moevm_work_title_check')['score'] == 0
refreshed = {
    'leti_vkr_format_check',
    'moevm_headings_check',
    'literature_references',
    'image_references',
    'table_references',
}
assert [c for c in updated['enabled_checks'] if c['id'] not in refreshed] == [
    c for c in old_rows if c['id'] not in refreshed
]
correct_thesis = upload(compliant_vkr(), 'VKR')
assert correct_thesis['is_passed'] and correct_thesis['score'] == 1, correct_thesis['enabled_checks']
mistitled = upload(compliant_vkr('ОТЧЕТ ПО ЛАБОРАТОРНОЙ РАБОТЕ'), 'VKR')
assert not mistitled['is_passed'] and mistitled['file_type']['report_type'] == 'VKR'
assert [c['id'] for c in mistitled['enabled_checks'] if c['score'] < 1] == ['moevm_work_title_check']
revision = upload(lab(), 'VKR', str(valid['_id']))
assert revision['file_type']['report_type'] == 'LR' and revision['criteria'] == 'MoevmLaboratoryCriterionPack'
assert revision['is_passed']
page = session.get(base + '/results/' + str(valid['_id']), timeout=20)
assert page.status_code == 200 and 'Профиль проверки: Лабораторная работа МОЭВМ' in page.text
print(
    'PASS: known-valid one-page lab and synthetic VKR; missing section; wrong font; separate VKR profile; '
    'revision cannot switch profile.',
    flush=True,
)
