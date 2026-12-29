import math
import re
from html import escape

from docx.enum.text import WD_ALIGN_PARAGRAPH

from app.formatting_values import russian_value

from ...reports.docx_uploader.style import Style
from ...reports.pdf_document.paragraph_indent import measure_indent
from ...reports.report_layout import is_section, paragraph_role
from ..base_check import BaseReportCriterion, answer

TEMPLATE_URL = 'https://drive.google.com/file/d/1KK7fZkAl9eWNzCQlIHm6S4NynwxhkuV9/view'
GUIDELINES_URL = 'https://se.moevm.pro/doku.php/diplomants:start:review:highlights'
PROFILE = 'ВКР ЛЭТИ / МОЭВМ, шаблон 11.02.2026'

BODY = dict(
    font_name='Times New Roman',
    font_size_pt=14.0,
    alignment=WD_ALIGN_PARAGRAPH.JUSTIFY,
    first_line_indent_cm=1.25,
    line_spacing=1.5,
)
CAPTION = dict(BODY, first_line_indent_cm=0.0, alignment=WD_ALIGN_PARAGRAPH.CENTER)
TABLE_CAPTION = dict(BODY, first_line_indent_cm=0.0, line_spacing=1.0)
UNITS = {'font_size_pt': ' пт', 'first_line_indent_cm': ' см'}
FIXES = {
    'font_name': 'Установите шрифт для выделенного текста и его стиля.',
    'font_size_pt': 'Установите размер шрифта для выделенного текста.',
    'alignment': 'Измените выравнивание в настройках абзаца.',
    'first_line_indent_cm': 'Задайте отступ первой строки в настройках абзаца, без пробелов и табуляции.',
    'line_spacing': 'Установите полуторный межстрочный интервал в настройках абзаца.',
}


def display(value, prop):
    if isinstance(value, (int, float)) and not isinstance(value, bool) and prop != 'alignment':
        return f'{value:.2f}'.rstrip('0').rstrip('.').replace('.', ',') + UNITS.get(prop, '')
    return russian_value(value)


def close(actual, expected):
    # Word stores dimensions in twips: 1.25 cm is rounded to 709 twips.
    if type(expected) in (float, int) and type(actual) in (float, int):
        return math.isclose(actual, expected, abs_tol=0.02, rel_tol=0)
    return actual == expected


def style_names(paragraph):
    names = []
    style = paragraph.style
    while style is not None and style.style_id not in {key for key, _ in names}:
        names.append((style.style_id, style.name.lower()))
        style = style.base_style
    return ' '.join(name for _, name in names)


class LetiVkrFormatCheck(BaseReportCriterion):
    allowed_report_types = ('VKR',)
    profile = PROFILE
    source_url = TEMPLATE_URL
    table_alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    id = 'leti_vkr_format_check'
    label = 'Оформление ВКР по профилю ЛЭТИ / МОЭВМ'
    _description = (
        'Поля и формат листа; основной текст и подписи рисунков и таблиц: '
        'шрифт, размер, выравнивание, красная строка и интервал. Шаблон 11.02.2026.'
    )

    def __init__(self, file_info, font_size_pt=14.0):
        super().__init__(file_info)
        if type(font_size_pt) not in (int, float) or not math.isfinite(font_size_pt) or not 1 <= font_size_pt <= 100:
            raise ValueError('Размер шрифта должен быть числом от 1 до 100 пт.')
        self.font_size = float(font_size_pt)

    def check(self):
        if self.file_type.get('report_type') not in self.allowed_report_types or self.is_markdown:
            result = answer(1, 'Этот профиль оформления применим к соответствующему виду работы в DOCX.')
            return dict(result, applicable=False, issues=[], profile=self.profile)
        issues = []
        unverified_indents = []
        measured_indents = []

        def add(title, expected, actual, context, fix, quote='', prop=''):
            summary = f'Нужно: {expected}. Сейчас: {actual}.'
            message = f'{context} {summary} {fix} Основание: {self.profile}.'
            issues.append(dict(title=title, summary=summary, message=message, quote=quote, property=prop))

        document = self.file.file
        for number, section in enumerate(document.sections, 1):
            context = f'Раздел документа {number} (параметры страницы).'
            for prop, expected, title in (
                ('left_margin', 3.0, 'Левое поле'),
                ('right_margin', 1.5, 'Правое поле'),
                ('top_margin', 2.0, 'Верхнее поле'),
                ('bottom_margin', 2.0, 'Нижнее поле'),
            ):
                length = getattr(section, prop)
                actual = length.cm if length is not None else None
                if actual is None or not close(actual, expected):
                    add(
                        title,
                        display(expected, 'first_line_indent_cm'),
                        display(actual, 'first_line_indent_cm'),
                        context,
                        'Исправьте поле в параметрах страницы этого раздела.',
                        prop=prop,
                    )
            width, height = section.page_width, section.page_height
            size = sorted((width.cm, height.cm)) if width is not None and height is not None else []
            if not size or not (close(size[0], 21.0) and close(size[1], 29.7)):
                actual = (
                    ' × '.join(f'{value:.2f}'.replace('.', ',') for value in size) + ' см' if size else 'не определён'
                )
                add(
                    'Формат страницы',
                    'А4 (21 × 29,7 см)',
                    actual,
                    context,
                    'Выберите формат А4. Альбомная ориентация А4 допустима.',
                    prop='page_size',
                )

        paragraphs = document.paragraphs
        intro = next((i for i, p in enumerate(paragraphs) if p.text.strip().upper() == 'ВВЕДЕНИЕ'), None)
        if intro is None:
            intro = next(
                (
                    i
                    for i, p in enumerate(paragraphs)
                    if 'heading' in style_names(p) and re.match(r'^\d+[. ]', p.text.strip())
                ),
                None,
            )
        if self.file_type.get('report_type') in ('LR', 'COURSE'):
            intro = next((i for i, p in enumerate(paragraphs) if is_section(p)), None)
        checked = 0
        end_main = False
        for index, paragraph in enumerate(paragraphs):
            text = paragraph.text.strip()
            names = style_names(paragraph)
            role = paragraph_role(paragraph)
            if not text or (intro is not None and index <= intro):
                continue
            is_heading = is_section(paragraph)
            if re.fullmatch(r'СПИСОК (?:ИСПОЛЬЗОВАННЫХ ИСТОЧНИКОВ|ЛИТЕРАТУРЫ)', text.upper()) or (
                is_heading and re.match(r'^ПРИЛОЖЕНИ[ЕЯ](?:\s|$)', text.upper())
            ):
                end_main = True
            if end_main:
                continue
            if is_heading or role == 'toc':
                continue
            if role == 'special':
                continue
            if paragraph._p.xpath('.//m:oMath | .//w:numPr | .//w:drawing') or any(
                style.element.xpath('.//w:numPr') for style in (paragraph.style,) if style is not None
            ):
                continue
            if role == 'table_caption':
                target = dict(TABLE_CAPTION, font_size_pt=self.font_size, alignment=self.table_alignment)
            elif role == 'figure_caption':
                target = dict(CAPTION, font_size_pt=self.font_size)
            elif (
                intro is not None
                or any(value in names for value in ('body text', 'основной текст'))
                or self.file_type.get('report_type') in ('LR', 'COURSE')
            ):
                target = dict(BODY, font_size_pt=self.font_size)
            else:
                continue
            runs = [run for run in paragraph.runs if run.text.strip() and not run._r.xpath('.//w:vertAlign')]
            if not runs:
                continue
            if role == 'caption_body':
                add(
                    'Стиль абзаца',
                    'стиль основного текста',
                    'стиль подписи',
                    f'Фрагмент "{text[:180]}".',
                    'Для обычного текста примените стиль основного текста вместо стиля подписи рисунка или таблицы.',
                    quote=text[:180],
                    prop='paragraph_style',
                )
            checked += 1
            paragraph_seen = set()
            for run in runs:
                actual_style = Style(run, paragraph)
                for prop, expected in target.items():
                    actual = getattr(actual_style, prop)
                    prefix = paragraph.text[: len(paragraph.text) - len(paragraph.text.lstrip())]
                    manual_indent = '\t' in prefix or len(prefix) >= 2
                    if prop == 'first_line_indent_cm' and manual_indent:
                        if prop in paragraph_seen:
                            continue
                        paragraph_seen.add(prop)
                        visual = (
                            measure_indent(getattr(self.file.pdf_file, 'pages', []), paragraph.text.strip())
                            if actual_style.alignment in (WD_ALIGN_PARAGRAPH.LEFT, WD_ALIGN_PARAGRAPH.JUSTIFY)
                            else None
                        )
                        if visual is None:
                            unverified_indents.append(text[:180])
                            continue
                        measured_indents.append(dict(quote=text[:180], **visual))
                        if math.isclose(visual['cm'], expected, abs_tol=0.05, rel_tol=0):
                            continue
                        summary = f'На PDF: {display(visual["cm"], prop)}. Требуется: {display(expected, prop)}.'
                        issues.append(
                            dict(
                                title='Отступ первой строки на PDF',
                                summary=summary,
                                message=f'Фрагмент "{text[:180]}". {summary} '
                                'Измерено относительно следующих строк абзаца.',
                                quote=text[:180],
                                property=prop,
                                reason='visual_indent',
                                page=visual['page'],
                            )
                        )
                        continue
                    if close(actual, expected):
                        continue
                    is_paragraph = prop in ('alignment', 'first_line_indent_cm', 'line_spacing')
                    if is_paragraph and prop in paragraph_seen:
                        continue
                    paragraph_seen.add(prop)
                    quote = (text if is_paragraph else run.text.strip())[:180].replace('"', '«')
                    title = Style._friendly_property_names[prop].split(',')[0].replace('Имя шрифта', 'Шрифт')
                    add(
                        title,
                        display(expected, prop),
                        display(actual, prop),
                        f'Фрагмент "{quote}".',
                        FIXES[prop],
                        quote=quote,
                        prop=prop,
                    )
        if not checked:
            add(
                'Основной текст не определён',
                'основной текст ВКР',
                'не найден',
                '',
                'Отметьте введение и главы стилями заголовков, а основной текст — стилем «ВКР_Основной текст».',
            )
        verdict = '<br>'.join(escape(item['message']) for item in issues)
        if not verdict:
            verdict = f'Проверенные параметры соответствуют профилю «{self.profile}». Проверено абзацев: {checked}.'
        if unverified_indents:
            verdict += (
                f' Не удалось однозначно измерить визуальный отступ в {len(unverified_indents)} абзацах; '
                'он не оценивался как нулевой.'
            )
        return dict(
            answer(not issues, verdict),
            issues=issues,
            profile=self.profile,
            source_url=self.source_url,
            checked_paragraphs=checked,
            measured_indents=measured_indents,
            unverified_indents=unverified_indents,
            applicable=True,
        )
