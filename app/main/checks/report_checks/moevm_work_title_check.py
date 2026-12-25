import re
from html import escape

from ..base_check import BaseReportCriterion, answer

LABELS = {'VKR': 'ВКР', 'LR': 'лабораторная работа', 'COURSE': 'курсовая работа'}
PATTERNS = {
    'VKR': (
        r'(?im)^\s*(?:(?:бакалаврская|магистерская)\s+)?'
        r'(?:выпускная\s+квалификационная\s+работа|магистерская\s+диссертация|дипломная\s+работа|ВКР)\b'
    ),
    'LR': (
        r'(?im)^\s*(?:лабораторная\s+работа|'
        r'(?:отч[её]т\s+)?(?:по|о)\s+(?:выполнению\s+)?лабораторной\s+работ[еы])\b'
    ),
    'COURSE': (
        r'(?im)^\s*(?:курсовая\s+работа|'
        r'(?:отч[её]т\s+)?(?:по|о)\s+курсовой\s+работе)\b'
    ),
}


class MoevmWorkTitleCheck(BaseReportCriterion):
    id = 'moevm_work_title_check'
    label = 'Соответствие титульного листа выбранному виду работы'
    _description = (
        'На первой странице должно быть обозначение выбранной работы. '
        'Профиль не переключается по содержимому или имени файла.'
    )

    def check(self):
        expected = self.file_type.get('report_type')
        if expected not in ('VKR', 'LR'):
            return dict(answer(1, 'Критерий предназначен для ВКР и лабораторных.'), applicable=False, issues=[])
        text = self.file.pdf_file.get_text_on_page(1, 1).get(1, '')
        matches = {kind: re.search(pattern, text) for kind, pattern in PATTERNS.items()}
        found = {kind for kind, match in matches.items() if match}
        if found == {expected}:
            return dict(answer(1, 'Обозначение на титульном листе соответствует выбранному виду работы.'), issues=[])
        actual = ', '.join(LABELS[kind] for kind in sorted(found)) if found else 'вид работы не определён'
        summary = f'Выбрано: {LABELS[expected]}. На титульном листе: {actual}.'
        quote = ' '.join(next((m.group(0) for m in matches.values() if m), '').split())
        message = (
            f'Титульный лист, страница 1. {summary} '
            'Используйте титульный лист выбранного вида работы. '
            'Если вид работы выбран ошибочно, загрузите работу с верным видом.'
        )
        if quote:
            message = f'Фрагмент "{quote}". ' + message
        issue = dict(
            title='Титульный лист: вид работы',
            summary=summary,
            message=message,
            page=1,
            quote=quote,
            property='work_title_type',
        )
        return dict(answer(0, escape(message)), issues=[issue])
