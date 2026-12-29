from types import SimpleNamespace

import docx
from bson import ObjectId

from app.access_policy import can_read_check, can_review_check
from app.db.types.TeacherComment import TeacherComment
from app.db.types.User import User
from app.main.check_packs.pack_config import MOEVM_PACKS
from app.main.checks.report_checks.moevm_format_check import MoevmReportFormatCheck
from app.main.checks.report_checks.moevm_sections_check import MoevmSectionsCheck


class Collection:
    def __init__(self, rows):
        self.rows = rows

    def find_one(self, query, projection=None):
        return next(
            (
                row
                for row in self.rows
                if all(
                    value in row.get(key, []) if isinstance(row.get(key), list) else row.get(key) == value
                    for key, value in query.items()
                )
            ),
            None,
        )


def policy_db():
    return SimpleNamespace(
        users=Collection([{'username': 'student', 'group_id': '3301'}]),
        groups=Collection([{'_id': '3301', 'teachers': ['teacher']}]),
        review_assignments=Collection([]),
    )


def test_group_teacher_requires_both_role_and_group_assignment():
    db = policy_db()
    check = {'_id': ObjectId(), 'user': 'student', 'group_id': '3301'}
    assert can_review_check(db, {'username': 'teacher', 'role': 'teacher'}, check)
    assert not can_review_check(db, {'username': 'teacher', 'role': 'student'}, check)
    assert not can_review_check(db, {'username': 'other', 'role': 'teacher'}, check)
    assert can_read_check(db, {'username': 'student'}, check)
    assert not can_read_check(db, {'username': 'peer', 'group_id': '3301'}, check)
    assert can_review_check(db, {'username': 'admin', 'is_admin': True}, check)


def test_legacy_reports_use_owner_group_but_username_prefix_never_grants_access():
    db = policy_db()
    check = {'_id': ObjectId(), 'user': 'student'}
    assert can_review_check(db, {'username': 'teacher', 'role': 'teacher'}, check)
    assert not can_read_check(db, {'username': 'student_other_lms'}, check)


def test_role_defaults_and_comment_deep_link():
    user = User({'username': 'student'})
    assert user.role == 'student' and user.group_id is None
    note = TeacherComment('note-a', 'check', 'pdf-version', 'teacher', 'Уточните вывод.', 4)
    assert note.link == '/results/check#review=note-a&page=4'


def test_short_laboratory_profile_is_not_a_thesis_and_checks_actual_body(docx_document):
    document = docx.Document()
    document.add_heading('Цель работы', 2)
    document.add_paragraph('Основной текст краткой лабораторной работы.')
    document.add_heading('Выполнение работы', 2)
    document.add_paragraph('Результаты эксперимента.')
    document.add_heading('Выводы', 2)
    document.add_paragraph('Основные результаты и ограничения эксперимента.')
    info = docx_document(document, pdf_texts=['Short laboratory'], report_type='LR')
    assert MoevmSectionsCheck(info).check()['score'] == 1
    result = MoevmReportFormatCheck(info).check()
    assert result['applicable'] is True
    assert result['checked_paragraphs'] == 3
    assert result['source_url'].endswith('courses:reportrules')
    assert result['issues'], 'An unformatted default Word document must produce formatting remarks'


def test_course_profile_has_its_own_type_and_visible_missing_sections(docx_document):
    document = docx.Document()
    document.add_heading('Введение', 1)
    document.add_paragraph('Описание разработанной программы.')
    info = docx_document(document, report_type='COURSE')
    result = MoevmSectionsCheck(info).check()
    assert result['score'] == 0 and len(result['issues']) == 3
    assert MOEVM_PACKS['COURSE'].file_type['report_type'] == 'COURSE'
    assert all(
        row[0] not in ('first_pages_check', 'page_counter', 'leti_vkr_format_check')
        for row in MOEVM_PACKS['LR'].raw_criterions
    )
