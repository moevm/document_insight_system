from types import SimpleNamespace

from app.main.checks.report_checks.literature_references import ReferencesToLiteratureCheck
from app.main.checks.report_checks.table_references import TableReferences


def test_table_errors_retain_actual_caption_and_reference_text():
    children = [
        dict(text='Таблица 1 — Результаты', style='вкр_подпись таблицы'),
        dict(text='Как показано в таблице 3, результат отличается.', style='обычный'),
    ]
    context = SimpleNamespace(make_chapters=lambda _: [dict(text='Введение', child=children)])
    result = TableReferences(dict(file=context, file_type={'report_type': 'VKR'})).check()
    assert result['score'] == 0
    assert len(result['issues']) == 2
    assert {issue['quote'] for issue in result['issues']} == {c['text'] for c in children}


def test_missing_sources_are_individual_items_not_an_unlocated_number_list():
    criterion = ReferencesToLiteratureCheck(dict(file=None, file_type={'report_type': 'VKR'}))

    def original_check():
        criterion.literature_reference_text = ['Первый источник', 'Второй источник']
        criterion.found_references = {2}
        criterion.reference_texts = ['В тексте есть ссылка [2].']
        return dict(score=0, verdict=['Упомянуты не все источники'])

    criterion._check = original_check
    result = criterion.check()
    assert len(result['issues']) == 1
    assert result['issues'][0]['quote'] == 'Первый источник'
    assert result['issues'][0]['detail'].startswith('Источник 1:')
