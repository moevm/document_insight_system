import pytest
from docx.shared import Cm

from app.main.checks.report_checks.chapters import ReportChapters
from app.main.checks.report_checks.leti_vkr_format_check import LetiVkrFormatCheck
from app.main.reports.docx_uploader.style import Style
from tests.criteria.test_leti_vkr_format import thesis


@pytest.mark.parametrize('left,first', [(1.25, 0), (0, 1.25), (0.75, 0.5), (1.249, 0)])
def test_heading_first_line_position_includes_inherited_left_indent(docx_document, left, first):
    document = thesis()
    style = document.styles['Heading 3']
    style.paragraph_format.left_indent = Cm(left)
    style.paragraph_format.first_line_indent = Cm(first)
    heading = document.add_paragraph('2.5.1 Описание подхода', style='Heading 4')
    heading.style.base_style = style
    info = docx_document(document)
    target = Style()
    target.first_line_indent_cm = 1.25
    parsed = next(p for p in info['file'].styled_paragraphs if p['text'] == heading.text)
    assert ReportChapters.style_diff(parsed, target) == []
    assert not any('2.5.1' in i.get('quote', '') for i in LetiVkrFormatCheck(info).check()['issues'])


def test_wrong_heading_indent_is_one_paragraph_issue(docx_document):
    document = thesis()
    p = document.add_paragraph('2.5.1 ', style='Heading 4')
    p.add_run('Описание ')
    p.add_run('подхода')
    p.paragraph_format.left_indent = Cm(0)
    p.paragraph_format.first_line_indent = Cm(0)
    info = docx_document(document)
    target = Style()
    target.first_line_indent_cm = 1.25
    errors = ReportChapters.style_diff(info['file'].styled_paragraphs[-1], target)
    assert len(errors) == 1
    assert 'Отступ заголовка, см:' in errors[0] and 'фрагмент' not in errors[0]


def test_body_still_requires_relative_first_line_indent(docx_document):
    document = thesis()
    p = document.paragraphs[-1]
    p.paragraph_format.left_indent = Cm(1.25)
    p.paragraph_format.first_line_indent = Cm(0)
    issues = LetiVkrFormatCheck(docx_document(document)).check()['issues']
    assert any(i['property'] == 'first_line_indent_cm' for i in issues)
