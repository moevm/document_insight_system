import docx
import pytest
from docx.enum.section import WD_ORIENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Cm, Pt

from app.formatting_values import localize_verdict, russian_value
from app.main.checks.report_checks.leti_vkr_format_check import LetiVkrFormatCheck
from app.main.reports.docx_uploader.style import Style


def thesis():
    document = docx.Document()
    for section in document.sections:
        section.page_width, section.page_height = Cm(21), Cm(29.7)
        section.left_margin, section.right_margin = Cm(3), Cm(1.5)
        section.top_margin = section.bottom_margin = Cm(2)
    body = document.styles['Normal']
    body.font.name, body.font.size = 'Times New Roman', Pt(14)
    body.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    body.paragraph_format.first_line_indent = Cm(1.25)
    body.paragraph_format.line_spacing = 1.5
    document.add_paragraph('Титульный лист').runs[0].font.size = Pt(22)
    document.add_heading('ВВЕДЕНИЕ', 1)
    document.add_paragraph('Уникальный абзац основного текста дипломной работы.')
    return document


def test_compliant_plain_normal_style_and_inherited_properties(docx_document):
    result = LetiVkrFormatCheck(docx_document(thesis())).check()
    assert result['score'] == 1, result
    assert result['checked_paragraphs'] == 1
    assert result['issues'] == []


def test_each_violation_is_a_separate_actionable_issue(docx_document):
    document = thesis()
    paragraph = document.paragraphs[-1]
    paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT
    paragraph.paragraph_format.first_line_indent = Cm(0)
    paragraph.paragraph_format.line_spacing = 1
    paragraph.runs[0].font.name = 'Arial'
    paragraph.runs[0].font.size = Pt(13)
    document.sections[0].left_margin = Cm(2)
    result = LetiVkrFormatCheck(docx_document(document)).check()
    assert result['score'] == 0
    assert len(result['issues']) == 6, result
    assert {issue['property'] for issue in result['issues']} == {
        'alignment',
        'font_name',
        'font_size_pt',
        'first_line_indent_cm',
        'line_spacing',
        'left_margin',
    }
    align = next(i for i in result['issues'] if i['property'] == 'alignment')
    assert align['summary'] == 'Нужно: по ширине. Сейчас: по левому краю.'
    assert 'Измените выравнивание' in align['message']
    assert align['quote'] == paragraph.text
    margin = next(i for i in result['issues'] if i['property'] == 'left_margin')
    assert margin['summary'] == 'Нужно: 3 см. Сейчас: 2 см.'


def test_paragraph_errors_are_not_duplicated_for_each_run(docx_document):
    document = thesis()
    paragraph = document.paragraphs[-1]
    paragraph.add_run(' Дополнительный фрагмент.')
    paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT
    result = LetiVkrFormatCheck(docx_document(document)).check()
    assert len(result['issues']) == 1


def test_exact_line_spacing_is_not_a_large_multiplier(docx_document):
    document = thesis()
    document.paragraphs[-1].paragraph_format.line_spacing = Pt(18)
    result = LetiVkrFormatCheck(docx_document(document)).check()
    assert len(result['issues']) == 1
    assert result['issues'][0]['summary'] == 'Нужно: 1,5. Сейчас: точно 18 пт.'


def test_laboratory_and_markdown_are_not_checked_as_theses(docx_document, md_document):
    for info in (docx_document(thesis(), report_type='LR'), md_document('# Лабораторная')):
        result = LetiVkrFormatCheck(info).check()
        assert result['applicable'] is False
        assert result['issues'] == []


def test_missing_body_is_not_reported_as_passed(docx_document):
    result = LetiVkrFormatCheck(docx_document(docx.Document())).check()
    assert result['score'] == 0
    assert any(i['title'] == 'Основной текст не определён' for i in result['issues'])


def test_landscape_a4_captions_and_appendices(docx_document):
    document = thesis()
    section = document.sections[0]
    section.orientation = WD_ORIENT.LANDSCAPE
    section.page_width, section.page_height = Cm(29.7), Cm(21)
    figure = document.add_paragraph('Рисунок 1 — Архитектура системы')
    figure.alignment = WD_ALIGN_PARAGRAPH.CENTER
    figure.paragraph_format.first_line_indent = Cm(0)
    table = document.add_paragraph('Таблица 1 — Результаты измерений')
    table.paragraph_format.first_line_indent = Cm(0)
    table.paragraph_format.line_spacing = 1
    document.add_heading('СПИСОК ИСПОЛЬЗОВАННЫХ ИСТОЧНИКОВ', 1)
    document.add_paragraph('Библиографическое описание').runs[0].font.size = Pt(11)
    document.add_heading('ПРИЛОЖЕНИЕ А', 1)
    document.add_paragraph('print(123)').runs[0].font.name = 'Courier New'
    assert LetiVkrFormatCheck(docx_document(document)).check()['issues'] == []


def test_section_dimensions_and_docx_rounding(docx_document):
    document = thesis()
    section = document.add_section()
    section.page_width = Cm(22)
    section.right_margin = Cm(1)
    result = LetiVkrFormatCheck(docx_document(document)).check()
    assert {i['property'] for i in result['issues']} == {'right_margin', 'page_size'}
    assert all('Раздел документа 2' in i['message'] for i in result['issues'])


def test_legacy_values_are_translated_without_translating_english_quotations():
    text = 'Абзац "LEFT (0) text": Выравнивание: ожидалось "LEFT (0)", фактически "JUSTIFY (3)".'
    localized = localize_verdict(text)
    assert 'Абзац "LEFT (0) text"' in localized
    assert 'ожидалось "по левому краю", фактически "по ширине"' in localized
    assert russian_value((WD_ALIGN_PARAGRAPH.LEFT, WD_ALIGN_PARAGRAPH.JUSTIFY)) == 'по левому краю или по ширине'
    assert russian_value(False) == 'нет'
    actual, expected = Style(), Style()
    actual.alignment, expected.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY, WD_ALIGN_PARAGRAPH.LEFT
    errors = []
    assert not actual.matches(expected, errors)
    assert errors == ['Выравнивание: ожидалось "по левому краю", фактически "по ширине"']


@pytest.mark.parametrize('value', [0, True, float('nan'), float('inf'), '14'])
def test_invalid_profile_configuration_is_visible(docx_document, value):
    with pytest.raises(ValueError):
        LetiVkrFormatCheck(docx_document(thesis()), font_size_pt=value)


def test_registry_and_default_pack_use_the_profile():
    from app.main.check_packs.pack_config import BASE_REPORT_CRITERION
    from app.main.checks import AVAILABLE_CHECKS

    assert 'leti_vkr_format_check' in AVAILABLE_CHECKS['report']
    identifiers = [row[0] for row in BASE_REPORT_CRITERION]
    assert identifiers.count('leti_vkr_format_check') == 1
    assert 'style_check' not in identifiers
    assert 'main_text_check' not in identifiers


def test_list_styles_and_mentions_of_appendices_do_not_end_body_check(docx_document):
    document = thesis()
    document.add_paragraph('Пункт перечисления', style='List Bullet')
    document.add_paragraph('Приложение содержит дополнительную информацию об эксперименте.')
    paragraph = document.add_paragraph('Следующий абзац с неправильным размером шрифта.')
    paragraph.runs[0].font.size = Pt(13)
    result = LetiVkrFormatCheck(docx_document(document)).check()
    assert len(result['issues']) == 1, result
    assert result['issues'][0]['property'] == 'font_size_pt'


def test_at_least_spacing_is_distinguished_from_exact_spacing(docx_document):
    from docx.enum.text import WD_LINE_SPACING

    document = thesis()
    paragraph = document.paragraphs[-1]
    paragraph.paragraph_format.line_spacing = Pt(18)
    paragraph.paragraph_format.line_spacing_rule = WD_LINE_SPACING.AT_LEAST
    result = LetiVkrFormatCheck(docx_document(document)).check()
    assert result['issues'][0]['summary'] == 'Нужно: 1,5. Сейчас: не менее 18 пт.'
