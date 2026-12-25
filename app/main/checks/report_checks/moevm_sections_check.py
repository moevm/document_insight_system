from ...reports.report_layout import heading_text, paragraph_role
from ..base_check import BaseReportCriterion, answer


class MoevmSectionsCheck(BaseReportCriterion):
    id = 'moevm_sections_check'
    label = 'Основные разделы отчёта МОЭВМ'
    _description = (
        'Для лабораторной: цель, выполнение работы, выводы. Для курсовой: аннотация, введение, заключение, источники.'
    )

    def check(self):
        kind = self.file_type.get('report_type')
        if kind not in ('LR', 'COURSE'):
            return dict(answer(1, 'Критерий предназначен для лабораторных и курсовых.'), applicable=False)
        if self.is_markdown:
            texts = [heading_text(p['text']) for p in self.file.styled_paragraphs if 'heading' in p.get('style', '')]
        else:
            texts = [heading_text(p.text) for p in self.file.file.paragraphs if paragraph_role(p) != 'toc']
        required = (
            ('Цель работы', 'Выполнение работы', 'Выводы')
            if kind == 'LR'
            else ('Аннотация', 'Введение', 'Заключение', 'Список использованных источников')
        )
        missing = [
            name
            for name in required
            if name.casefold() not in texts
            and not (
                name == 'Выполнение работы'
                and any(t in texts for t in ('ход работы', 'результаты работы', 'выполнение лабораторной работы'))
            )
            and not (name == 'Список использованных источников' and 'список литературы' in texts)
        ]
        issues = [
            dict(
                title='Отсутствует раздел',
                summary=f'Добавьте раздел «{name}».',
                message=f'Не найден раздел «{name}». Проверьте название и структуру отчёта.'
                + (' Допустимы также «Ход работы» и «Результаты работы».' if name == 'Выполнение работы' else ''),
            )
            for name in missing
        ]
        return dict(
            answer(not missing, '<br>'.join(i['message'] for i in issues) or 'Основные разделы найдены.'), issues=issues
        )
