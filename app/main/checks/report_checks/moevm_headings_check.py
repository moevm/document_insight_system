from html import escape

from docx.enum.text import WD_ALIGN_PARAGRAPH as ALIGN

from ...reports.docx_uploader.style import Style
from ...reports.report_layout import LAB_SECTIONS, STRUCTURAL, heading_text, is_section
from ..base_check import BaseReportCriterion, answer
from .leti_vkr_format_check import close, display


class MoevmHeadingsCheck(BaseReportCriterion):
    id = 'moevm_headings_check'
    label = 'Оформление заголовков по виду работы'
    _description = (
        'ВКР: структурные заголовки по центру, нумерованные главы слева. '
        'Лабораторные: заголовки основных разделов по ширине.'
    )

    def check(self):
        kind = self.file_type.get('report_type')
        if kind not in ('VKR', 'LR'):
            return dict(answer(1, 'Критерий предназначен для ВКР и лабораторных.'), applicable=False, issues=[])
        if self.is_markdown:
            return dict(answer(0, 'Для проверки оформления заголовков загрузите DOCX.'), applicable=False, issues=[])
        issues, started, checked = [], False, 0
        for paragraph in self.file.file.paragraphs:
            text = paragraph.text.strip()
            key = heading_text(text)
            if key == 'введение':
                started = True
            if kind == 'LR' and key in LAB_SECTIONS:
                started = True
            if key.startswith('приложение') and is_section(paragraph):
                break
            if not text or not is_section(paragraph):
                continue
            if not started:
                if text[:1].isdigit():
                    started = True
                else:
                    continue
            structural = key in STRUCTURAL
            profile = 'ВКР МОЭВМ' if kind == 'VKR' else 'лабораторные МОЭВМ'
            target = dict(
                font_name='Times New Roman',
                font_size_pt=14.0,
                bold=True,
                alignment=(ALIGN.CENTER if structural else ALIGN.LEFT) if kind == 'VKR' else ALIGN.JUSTIFY,
                line_spacing=1.5,
                first_line_indent_cm=0.0 if structural and kind == 'VKR' else 1.25,
            )
            if structural and kind == 'VKR':
                target['all_caps'] = True
            seen = set()
            checked += 1
            for run in paragraph.runs:
                if not run.text.strip():
                    continue
                actual = Style(run, paragraph)
                if kind == 'VKR':
                    left = (
                        Style.resolve_style_hierarchy(None, paragraph, ['paragraph_format', 'left_indent', 'cm']) or 0
                    )
                    actual.first_line_indent_cm = left + (actual.first_line_indent_cm or 0)
                for prop, expected in target.items():
                    value = getattr(actual, prop)
                    if close(value, expected):
                        continue
                    signature = (prop, str(value))
                    if signature in seen:
                        continue
                    seen.add(signature)
                    title = (
                        'Отступ заголовка'
                        if prop == 'first_line_indent_cm'
                        else Style._friendly_property_names[prop].split(',')[0]
                    )
                    summary = f'Нужно: {display(expected, prop)}. Сейчас: {display(value, prop)}.'
                    issues.append(
                        dict(
                            title=title,
                            summary=summary,
                            property=prop,
                            quote=text[:180],
                            message=f'Заголовок "{text[:180]}". {summary} Профиль: {profile}.',
                        )
                    )
        if not checked:
            issues.append(
                dict(
                    title='Заголовки не определены',
                    summary='Проверьте стили заголовков.',
                    message='Не найдены заголовки основной части. Примените стили заголовков к разделам работы.',
                )
            )
        return dict(
            answer(
                not issues,
                '<br>'.join(escape(i['message']) for i in issues)
                or 'Оформление проверенных заголовков соответствует выбранному виду работы.',
            ),
            issues=issues,
            checked_headings=checked,
        )
