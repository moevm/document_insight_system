import re
from collections import Counter

from docx.oxml.ns import qn

from ...reports.section_patterns import BODY_END_PATTERN, BODY_END_PREFIX_PATTERN
from ..base_check import BaseReportCriterion, answer


class CaptionReferences(BaseReportCriterion):
    caption_word = ''
    reference_pattern = ''

    def check(self):
        chapters = self.file.make_chapters(self.file_type['report_type'])
        if not chapters:
            return answer(False, 'Не найдено ни одного заголовка.')
        numbers, text_parts, body_children = [], [], []
        caption_entries, reference_entries = {}, {}
        for chapter in chapters:
            if re.search(BODY_END_PATTERN, chapter['text'], re.I):
                break
            for child in chapter['child']:
                body_children.append(child)
                text = child['text'].strip()
                if re.match(r'^(?:продолжение|окончание)\s+таблицы\s+\d+(?:\.\d+)*\b', text, re.I):
                    continue
                match = re.match(self.caption_word + r'\s+(\d+(?:\.\d+)*)\b', text, re.I)
                named_caption = match and re.match(r'\s*[—–-]\s*\S', text[match.end() :])
                if match and (child['style'].strip().casefold() == self.caption_style.casefold() or named_caption):
                    numbers.append(match.group(1))
                    caption_entries.setdefault(match.group(1), []).append(child['text'])
                else:
                    text_parts.append(child['text'])
        references = set()
        for text in text_parts:
            for match in re.finditer(self.reference_pattern + r'\s*((?:\d+(?:\.\d+)*\s*[,;]?\s*)+)', text, re.I):
                for number in re.findall(r'\d+(?:\.\d+)*', match.group(1)):
                    references.add(number)
                    reference_entries.setdefault(number, []).append(text)
        captions = set(numbers)
        errors = []
        duplicate = [number for number, count in Counter(numbers).items() if count > 1]
        if duplicate:
            errors.append('Повторяются номера подписей: ' + ', '.join(duplicate))
        if references - captions:
            errors.append('Не найдены подписи для упоминаний: ' + ', '.join(sorted(references - captions)))
        if captions - references:
            errors.append('Нет ссылок на объекты: ' + ', '.join(sorted(captions - references)))
        if not captions:
            if self.is_markdown:
                has_images = any(child.get('styled_text', {}).get('image_count', 0) for child in body_children)
                has_tables = any(child['style'] == 'md_table' for child in body_children)
            else:
                document = getattr(self.file, 'file', None)
                has_images = has_tables = in_body = False
                if document is not None:
                    paragraphs = [paragraph for paragraph in document.paragraphs if paragraph.text.strip()]
                    start = paragraphs[chapters[0]['number']]._p
                    end = next(
                        (
                            chapter
                            for chapter in chapters
                            if re.match(
                                BODY_END_PREFIX_PATTERN,
                                chapter['text'],
                                re.I,
                            )
                        ),
                        None,
                    )
                    boundary = paragraphs[end['number']]._p if end else None
                    for element in document.element.body:
                        if element is start:
                            in_body = True
                        if element is boundary:
                            break
                        if in_body:
                            has_tables = has_tables or element.tag.endswith('}tbl')
                            has_images = has_images or any(
                                node.tag in (qn('w:drawing'), qn('w:pict')) for node in element.iter()
                            )
            if self.caption_word == 'Рисунок' and has_images:
                errors.append('В основном тексте есть рисунки, но не найдены их подписи.')
            if self.caption_word == 'Таблица' and has_tables:
                errors.append('В основном тексте есть таблицы, но не найдены их подписи.')
        issues = []

        def add(title, summary, number, quote):
            issues.append(
                dict(
                    title=title,
                    summary=summary,
                    quote=quote[:180],
                    detail=f'{self.caption_word} {number}: {quote[:180]}',
                    message=f'{self.caption_word} {number}. Фрагмент "{quote[:180]}". {summary}',
                )
            )

        for number in duplicate:
            for quote in caption_entries[number]:
                add('Повторяется номер подписи', 'Используйте уникальные номера подписей.', number, quote)
        for number in sorted(references - captions):
            for quote in dict.fromkeys(reference_entries[number]):
                add('Не найдена подпись объекта', 'Для упомянутого номера не распознана подпись.', number, quote)
        for number in sorted(captions - references):
            for quote in caption_entries[number]:
                add('Нет ссылки на объект', 'Добавьте ссылку на объект в основной текст.', number, quote)
        for error in errors:
            if not error.startswith(('Повторяются номера', 'Не найдены подписи', 'Нет ссылок')):
                issues.append(dict(title=self.label, summary=error, message=error))
        return dict(
            answer(not errors, '<br>'.join(errors) or 'Пройдена!'),
            issues=issues,
            objects=[
                dict(number=number, quote=quote) for number, quotes in caption_entries.items() for quote in quotes
            ],
        )
