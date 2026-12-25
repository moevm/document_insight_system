from html import escape

from ...reports.report_layout import heading_text, paragraph_role
from ..base_check import BaseReportCriterion, answer


class MoevmVkrSectionsCheck(BaseReportCriterion):
    id = 'moevm_vkr_sections_check'
    label = 'Основные разделы ВКР МОЭВМ'
    _description = 'Аннотация, содержание, введение, заключение и источники. Тематические главы определяет автор.'

    def check(self):
        if self.file_type.get('report_type') != 'VKR':
            return dict(answer(1, 'Критерий применяется только к ВКР.'), applicable=False, issues=[])
        if self.is_markdown:
            return dict(answer(0, 'Для проверки структуры ВКР загрузите DOCX.'), issues=[], applicable=False)
        required = [
            ('Аннотация', {'аннотация', 'реферат'}),
            ('Содержание', {'содержание', 'оглавление'}),
            ('Введение', {'введение'}),
            ('Заключение', {'заключение'}),
            (
                'Список использованных источников',
                {'список использованных источников', 'список литературы', 'список использованной литературы'},
            ),
        ]
        found = {}
        for index, paragraph in enumerate(self.file.file.paragraphs):
            if paragraph_role(paragraph) == 'toc' and heading_text(paragraph.text) not in ('содержание', 'оглавление'):
                continue
            text = heading_text(paragraph.text)
            for title, names in required:
                if text in names:
                    found.setdefault(title, index)
        issues = [
            dict(
                title='Отсутствует раздел ВКР',
                summary=f'Не найден раздел «{title}».',
                message=f'Не найден отдельный заголовок «{title}». Проверьте структуру ВКР и название раздела.',
            )
            for title, _ in required
            if title not in found
        ]
        present = [title for title, _ in required if title in found]
        if any(found[a] > found[b] for a, b in zip(present, present[1:], strict=False)):
            issues.append(
                dict(
                    title='Порядок разделов ВКР',
                    summary='Проверьте последовательность разделов.',
                    message='Ожидаемый порядок: аннотация, содержание, введение, заключение, список источников.',
                )
            )
        return dict(
            answer(
                not issues,
                '<br>'.join(escape(i['message']) for i in issues)
                or 'Основные разделы ВКР найдены в правильном порядке.',
            ),
            issues=issues,
        )
