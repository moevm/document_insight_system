import fitz
import pytest
from docx.shared import Cm

from app.main.checks.report_checks.leti_vkr_format_check import LetiVkrFormatCheck
from app.main.reports.report_layout import paragraph_role
from tests.criteria.test_leti_vkr_format import thesis


@pytest.mark.parametrize('prefix,reason', [('\t', 'leading_tab'), ('\t\t', 'leading_tab'), ('    ', 'leading_spaces')])
def test_visual_prefix_has_specific_explanation(docx_document, prefix, reason):
    d = thesis()
    p = d.paragraphs[-1]
    p.paragraph_format.first_line_indent = Cm(0)
    p.runs[0].text = prefix + 'Предметом исследования являются методы анализа данных.'
    result = LetiVkrFormatCheck(docx_document(d)).check()
    assert result['issues'] == []
    assert result['unverified_indents']


@pytest.mark.parametrize('text', ['Продолжение таблицы 4', 'Окончание таблицы 1.', 'Продолжение таблицы 2.1'])
def test_table_continuation_does_not_require_body_indent(docx_document, text):
    d = thesis()
    p = d.add_paragraph(text)
    p.paragraph_format.first_line_indent = Cm(0)
    p.paragraph_format.line_spacing = 1
    assert paragraph_role(p) == 'table_caption'
    assert LetiVkrFormatCheck(docx_document(d)).check()['issues'] == []


def test_real_missing_indent_remains_a_violation(docx_document):
    d = thesis()
    d.paragraphs[-1].paragraph_format.first_line_indent = Cm(0)
    issues = LetiVkrFormatCheck(docx_document(d)).check()['issues']
    assert len(issues) == 1 and issues[0]['title'] == 'Красная строка'
    assert 'reason' not in issues[0]


@pytest.mark.parametrize('cm,word_cm,passes', [(1.25, 0, True), (2.5, 1.25, False)])
def test_checker_uses_pdf_for_tab_and_detects_double_indent(docx_document, cm, word_cm, passes):
    d = thesis()
    p = d.paragraphs[-1]
    p.text = '\tScenario name: candidate information collected from a job platform.'
    p.paragraph_format.first_line_indent = Cm(word_cm)
    info = docx_document(d)
    with fitz.open() as pdf:
        page = pdf.new_page()
        page.insert_text((70 + cm * 72 / 2.54, 100), 'Scenario name: candidate information')
        page.insert_text((70, 120), 'collected from a job platform.')
        info['file'].pdf_file.pages = list(pdf)
        result = LetiVkrFormatCheck(info).check()
    assert result['score'] == int(passes)
    assert result['measured_indents'][0]['cm'] == pytest.approx(cm, abs=0.005)
    if not passes:
        assert result['issues'][0]['reason'] == 'visual_indent'
        assert '2,5 см' in result['issues'][0]['summary']
