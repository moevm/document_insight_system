from types import SimpleNamespace

import pytest

from app.main.checks.report_checks.moevm_work_title_check import MoevmWorkTitleCheck
from services.review.review_module.rules import proposal_rows


@pytest.mark.parametrize(
    'kind,text,passes',
    [
        ('VKR', 'ВЫПУСКНАЯ КВАЛИФИКАЦИОННАЯ РАБОТА', True),
        ('LR', 'ОТЧЕТ\nпо лабораторной работе № 19', True),
        ('VKR', 'ОТЧЕТ\nпо лабораторной работе № 19', False),
        ('LR', 'ВЫПУСКНАЯ КВАЛИФИКАЦИОННАЯ РАБОТА', False),
        ('VKR', 'ВЫПУСКНАЯ КВАЛИФИКАЦИОННАЯ РАБОТА\nТема: Проверка лабораторных работ', True),
        ('VKR', 'ВЫПУСКНАЯ КВАЛИФИКАЦИОННАЯ РАБОТА\nТема: Система проверки\nлабораторной работы', True),
        ('LR', 'ОТЧЕТ ПО ЛАБОРАТОРНОЙ РАБОТЕ\nТема: автоматизация проверки\nкурсовой работы', True),
        ('VKR', 'Нет обозначения вида работы', False),
        ('LR', 'ОТЧЕТ ПО КУРСОВОЙ РАБОТЕ', False),
    ],
)
def test_title_is_checked_without_switching_selected_profile(kind, text, passes):
    pdf = SimpleNamespace(get_text_on_page=lambda *args: {1: text})
    info = dict(file=SimpleNamespace(pdf_file=pdf), file_type={'type': 'report', 'report_type': kind})
    result = MoevmWorkTitleCheck(info).check()
    assert result['score'] == int(passes)
    assert info['file_type']['report_type'] == kind
    if not passes:
        criterion = dict(result, id='moevm_work_title_check', name='Титульный лист')
        rows = proposal_rows(dict(enabled_checks=[criterion], file_type=info['file_type']), 'test', 5)
        assert rows[0]['page'] == 1 and rows[0]['pages'] == [1]
