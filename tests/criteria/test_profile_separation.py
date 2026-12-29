import docx
import pytest
from docx.enum.text import WD_ALIGN_PARAGRAPH as ALIGN
from docx.shared import Cm, Pt

from app.main.check_packs.pack_config import BASE_PACKS, LAB_CRITERIA, MOEVM_PACKS, VKR_CRITERIA
from app.main.checks.report_checks.leti_vkr_format_check import LetiVkrFormatCheck
from app.main.checks.report_checks.moevm_format_check import MoevmReportFormatCheck
from app.main.checks.report_checks.moevm_headings_check import MoevmHeadingsCheck
from app.main.checks.report_checks.moevm_sections_check import MoevmSectionsCheck
from app.main.checks.report_checks.moevm_vkr_sections_check import MoevmVkrSectionsCheck
from app.main.checks.report_checks.sections_check import LRReportSectionCheck
from app.main.reports.report_layout import paragraph_role
from tests.criteria.test_leti_vkr_format import thesis


def test_managed_packs_are_explicit_separate_and_unique():
    vkr = [c[0] for c in VKR_CRITERIA]
    lab = [c[0] for c in LAB_CRITERIA]
    assert len(vkr) == len(set(vkr)) and len(lab) == len(set(lab))
    assert not set(vkr) & {
        'lr_sections_check',
        'moevm_format_check',
        'moevm_sections_check',
        'page_counter',
        'compare_goal_and_content_check',
    }
    assert not set(lab) & {'leti_vkr_format_check', 'moevm_vkr_sections_check', 'page_counter', 'first_pages_check'}
    assert BASE_PACKS['report'].raw_criterions == VKR_CRITERIA
    assert MOEVM_PACKS['VKR'].to_json()['revision'] == MOEVM_PACKS['LR'].to_json()['revision']


def test_vkr_structure_does_not_require_laboratory_sections(docx_document):
    d = docx.Document()
    for title in (
        'Аннотация',
        'Оглавление',
        'Введение',
        '1 Мой предмет исследования',
        'Заключение',
        'Список литературы',
    ):
        d.add_paragraph(title)
        d.add_paragraph('Произвольный текст без лабораторных разделов.')
    info = docx_document(d)
    assert MoevmVkrSectionsCheck(info).check()['score'] == 1
    assert LRReportSectionCheck(info).check()['applicable'] is False


def test_toc_entries_and_mentions_do_not_replace_vkr_sections(docx_document):
    d = docx.Document()
    toc = d.styles.add_style('TOC 1', 1)
    for title in ('Аннотация', 'Содержание', 'Введение', 'Заключение', 'Список литературы'):
        d.add_paragraph(title, style=toc)
    d.add_paragraph('Введение содержит описание темы, а заключение — выводы.')
    result = MoevmVkrSectionsCheck(docx_document(d)).check()
    assert result['score'] == 0 and len(result['issues']) == 4


@pytest.mark.parametrize('execution', ['Выполнение работы', '2. Ход работы:', 'Результаты работы'])
def test_short_lab_sections_accept_supported_names(docx_document, execution):
    d = docx.Document()
    for title in ('Цель работы', execution, 'Выводы'):
        d.add_paragraph(title)
    info = docx_document(d, report_type='LR', pdf_texts=['one page'])
    assert MoevmSectionsCheck(info).check()['score'] == 1
    assert MoevmVkrSectionsCheck(info).check()['applicable'] is False
    assert LetiVkrFormatCheck(info).check()['applicable'] is False


def test_vkr_section_order_is_checked(docx_document):
    d = docx.Document()
    for title in ('Аннотация', 'Содержание', 'Заключение', 'Введение', 'Список литературы'):
        d.add_paragraph(title)
    assert any(i['title'] == 'Порядок разделов ВКР' for i in MoevmVkrSectionsCheck(docx_document(d)).check()['issues'])


@pytest.mark.parametrize('kind,align', [('VKR', ALIGN.LEFT), ('LR', ALIGN.JUSTIFY)])
def test_numbered_headings_use_the_selected_profile(docx_document, kind, align):
    d = docx.Document()
    p = d.add_heading('1 Выполнение работы' if kind == 'LR' else '1 Исследование', 2)
    p.alignment = align
    p.paragraph_format.first_line_indent = Cm(1.25)
    p.paragraph_format.line_spacing = 1.5
    for run in p.runs:
        run.font.name, run.font.size, run.bold = 'Times New Roman', Pt(14), True
    info = docx_document(d, report_type=kind, pdf_texts=['one page'])
    assert MoevmHeadingsCheck(info).check()['issues'] == []
    p.alignment = ALIGN.CENTER
    issues = MoevmHeadingsCheck(docx_document(d, report_type=kind)).check()['issues']
    assert len(issues) == 1 and issues[0]['property'] == 'alignment'


def test_body_role_overrides_caption_base_style(docx_document):
    d = thesis()
    caption = d.styles.add_style('ВКР_Подпись таблицы', 1)
    body = d.styles.add_style('ВКР_Основной текст', 1)
    body.base_style = caption
    p = d.add_paragraph('Обычный абзац, использующий наследование оформления.', style=body)
    for prop, value in [('first_line_indent', Cm(1.25)), ('line_spacing', 1.5), ('alignment', ALIGN.JUSTIFY)]:
        setattr(p.paragraph_format, prop, value)
    p.runs[0].font.name, p.runs[0].font.size = 'Times New Roman', Pt(14)
    assert paragraph_role(p) == 'body'
    assert not [i for i in LetiVkrFormatCheck(docx_document(d)).check()['issues'] if i.get('quote') == p.text]


def test_lab_body_without_named_word_styles_is_checked(docx_document):
    d = thesis()
    d.paragraphs[-1].runs[0].font.size = Pt(13)
    result = MoevmReportFormatCheck(docx_document(d, report_type='LR')).check()
    assert any(i['property'] == 'font_size_pt' for i in result['issues'])


def test_vkr_structural_heading_has_its_own_format(docx_document):
    d = docx.Document()
    p = d.add_heading('ВВЕДЕНИЕ', 2)
    p.alignment = ALIGN.CENTER
    p.paragraph_format.first_line_indent = Cm(0)
    p.paragraph_format.line_spacing = 1.5
    for run in p.runs:
        run.font.name, run.font.size, run.bold = 'Times New Roman', Pt(14), True
    assert MoevmHeadingsCheck(docx_document(d)).check()['issues'] == []
    p.runs[0].text = 'Введение'
    issues = MoevmHeadingsCheck(docx_document(d)).check()['issues']
    assert len(issues) == 1 and issues[0]['property'] == 'all_caps'


def test_plain_body_in_caption_style_reports_style_not_zero_indent(docx_document):
    d = thesis()
    caption = d.styles.add_style('ВКР_Подпись таблицы', 1)
    caption.base_style = d.styles['Normal']
    p = d.add_paragraph('Анализ результатов показывает необходимость дальнейших исследований.', style=caption)
    assert paragraph_role(p) == 'caption_body'
    issues = LetiVkrFormatCheck(docx_document(d)).check()['issues']
    assert len(issues) == 1 and issues[0]['property'] == 'paragraph_style'
