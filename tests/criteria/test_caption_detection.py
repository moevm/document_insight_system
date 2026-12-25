from types import SimpleNamespace

import docx
import pytest
from docx.enum.style import WD_STYLE_TYPE

from app.main.checks.report_checks.image_references import ImageReferences
from app.main.checks.report_checks.table_references import TableReferences


def info(children):
    return dict(
        file=SimpleNamespace(make_chapters=lambda _: [dict(text='Введение', child=children)]),
        file_type={'report_type': 'VKR'},
    )


@pytest.mark.parametrize(
    'criterion,word,reference,style',
    [
        (TableReferences, 'Таблица', 'в таблице 3', 'вкр_подпись таблицы'),
        (ImageReferences, 'Рисунок', 'на рисунке 3', 'вкр_подпись для рисунков'),
    ],
)
@pytest.mark.parametrize('prefix', ['\t', ' \u00a0', ''])
@pytest.mark.parametrize('correct_style', [True, False])
def test_numbered_caption_is_visible_despite_indent_or_different_style(
    criterion, word, reference, style, prefix, correct_style
):
    result = criterion(
        info(
            [
                dict(text=f'{prefix}{word} 3 – Результаты измерений ', style=style if correct_style else 'body text'),
                dict(text=f'Результаты приведены {reference}.', style='body text'),
            ]
        )
    ).check()
    assert result['score'] == 1
    assert [item['number'] for item in result['objects']] == ['3']


def test_actual_docx_caption_after_tab_is_not_a_missing_object(docx_document):
    document = docx.Document()
    document.styles.add_style('ВКР_Подпись таблицы', WD_STYLE_TYPE.PARAGRAPH)
    document.add_heading('Введение', 1)
    document.add_paragraph('\tРасчет основной заработной платы приведен в таблице 3.')
    document.add_paragraph('\tТаблица 3 – Расчет основной заработной платы ', style='ВКР_Подпись таблицы')
    document.add_table(rows=2, cols=2)
    result = TableReferences(docx_document(document)).check()
    assert result['score'] == 1 and result['objects'][0]['number'] == '3'


def test_mention_alone_does_not_create_a_caption():
    result = TableReferences(info([dict(text='Таблица 3 содержит результаты расчётов.', style='body text')])).check()
    assert result['score'] == 0 and result['objects'] == []


def test_really_missing_caption_still_fails():
    result = TableReferences(
        info(
            [
                dict(text='Таблица 1 — Расчёт', style='body text'),
                dict(text='См. таблицу 1 и таблицу 3.', style='body text'),
            ]
        )
    ).check()
    assert result['score'] == 0
    assert any('Таблица 3.' in item['message'] for item in result['issues'])


def test_continuations_are_neither_duplicate_objects_nor_prose_references():
    children = [
        dict(text='Таблица 3 — Расчёт', style='body text'),
        dict(text='Продолжение таблицы 3', style='вкр_подпись таблицы'),
        dict(text='Окончание таблицы 3', style='вкр_подпись таблицы'),
    ]
    result = TableReferences(info(children)).check()
    assert result['score'] == 0 and len(result['objects']) == 1
    assert {item['title'] for item in result['issues']} == {'Нет ссылки на объект'}
    result = TableReferences(info([*children, dict(text='См. таблицу 3.', style='body text')])).check()
    assert result['score'] == 1


def test_real_duplicate_numbers_still_fail():
    result = TableReferences(
        info(
            [
                dict(text='\tТаблица 3 — Первый расчёт', style='body text'),
                dict(text=' Таблица 3 – Второй расчёт', style='body text'),
                dict(text='См. таблицу 3.', style='body text'),
            ]
        )
    ).check()
    assert result['score'] == 0
    assert sum(item['title'] == 'Повторяется номер подписи' for item in result['issues']) == 2
