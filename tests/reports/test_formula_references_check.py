import docx
import pytest
from docx.oxml import OxmlElement

from app.main.checks.report_checks.formula_references import FormulaReferences
from app.main.reports.docx_uploader import DocxUploader
from app.main.reports.md_uploader import MdUploader


def formula_check(file):
    return FormulaReferences({'file': file, 'file_type': {'type': 'report', 'report_type': 'VKR'}})


def test_formula_check_requires_docx():
    result = formula_check(MdUploader('report.md')).check()

    assert result['score'] == 0
    assert 'применима к отчётам DOCX' in result['verdict'][0]


def add_word_equation(paragraph, display=True, expression='x=1'):
    equation = OxmlElement('m:oMath')
    run = OxmlElement('m:r')
    text = OxmlElement('m:t')
    text.text = expression
    run.append(text)
    equation.append(run)
    if display:
        block = OxmlElement('m:oMathPara')
        block.append(equation)
        paragraph._p.append(block)
    else:
        paragraph._p.append(equation)


@pytest.mark.parametrize(
    'display, number, reference, error',
    [
        (True, '(1.2)', 'По формуле (1.2) получаем результат. См. также формулу (1.2).', ''),
        (False, '(1)', 'См. форм. 1.', ''),
        (False, '', 'Решение приведено выше.', 'Формул без номера: 1'),
        (True, '', 'Решение приведено выше.', 'Формул без номера: 1'),
        (True, '(1)', 'Решение приведено выше.', 'Нет ссылок на формулы: 1'),
        (True, '(1)', 'См. формулу (2).', 'Ссылки на несуществующие формулы: 2'),
    ],
)
def test_word_formula_references(display, number, reference, error):
    report = DocxUploader()
    report.file = docx.Document()
    report.file.add_paragraph(reference)
    paragraph = report.file.add_paragraph()
    add_word_equation(paragraph, display=display)
    if number:
        paragraph.add_run(f'\t{number}.')

    result = formula_check(report).check()

    assert result['score'] == (0 if error else 1)
    assert (error or 'Пройдена!') in result['verdict'][0]
    if not number:
        verdict = result['verdict'][0]
        assert '№1 по порядку в отчёте: x=1' in verdict
        assert 'x = a + b (3), в том же абзаце' in verdict
        assert 'По формуле (3) получаем результат' in verdict


def test_word_inline_equations_and_appendices_are_skipped():
    report = DocxUploader()
    report.file = docx.Document()
    add_word_equation(report.file.add_paragraph('Параметр '), display=False)
    report.file.add_heading('Приложение А', level=1)
    add_word_equation(report.file.add_paragraph())
    report.file.add_paragraph('См. формулу (99).')

    assert formula_check(report).check()['score'] == 1


def test_word_feedback_includes_unnumbered_formula_in_table():
    report = DocxUploader()
    report.file = docx.Document()
    report.file.add_paragraph('См. формулу (1).')
    paragraph = report.file.add_paragraph()
    add_word_equation(paragraph)
    paragraph.add_run('\t(1)')
    table = report.file.add_table(rows=1, cols=1)
    add_word_equation(table.cell(0, 0).paragraphs[0], expression='x < 3')

    check = formula_check(report)
    result = check.check()

    assert result['score'] == 0
    assert 'Формул без номера: 1' in result['verdict'][0]
    assert '№2 по порядку в отчёте' in result['verdict'][0]
    assert check.check() == result


def test_word_duplicate_formula_numbers_fail():
    report = DocxUploader()
    report.file = docx.Document()
    report.file.add_paragraph('См. формулу (1).')
    for _ in range(2):
        paragraph = report.file.add_paragraph()
        add_word_equation(paragraph)
        paragraph.add_run('\t(1)')

    result = formula_check(report).check()

    assert result['score'] == 0
    assert 'Повторяются номера формул: 1' in result['verdict'][0]
