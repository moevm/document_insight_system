import fitz
import pytest

from app.main.reports.pdf_document.paragraph_indent import measure_indent


@pytest.mark.parametrize('cm', [0, 0.5, 1.25, 2.5])
def test_measure_first_line_relative_to_following_lines(cm):
    with fitz.open() as doc:
        page = doc.new_page()
        page.insert_text((70 + cm * 72 / 2.54, 100), 'Scenario name: candidate information')
        page.insert_text((70, 120), 'collected from a job platform.')
        result = measure_indent(list(doc), 'Scenario name: candidate information collected from a job platform.')
        assert result and result['cm'] == pytest.approx(cm, abs=0.005)


def test_repeated_or_single_line_text_is_not_guessed():
    with fitz.open() as doc:
        for _ in range(2):
            doc.new_page().insert_text((100, 100), 'Repeated paragraph text is ambiguous.')
        assert measure_indent(list(doc), 'Repeated paragraph text is ambiguous.') is None
    with fitz.open() as doc:
        doc.new_page().insert_text((100, 100), 'A single line has no next-line baseline.')
        assert measure_indent(list(doc), 'A single line has no next-line baseline.') is None
