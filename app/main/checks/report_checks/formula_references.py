import re
from collections import Counter
from html import escape

from docx.oxml.ns import qn

from ...reports.section_patterns import BODY_END_PREFIX_PATTERN, CONTENTS_STYLE_PATTERN
from ..base_check import BaseReportCriterion, answer

NUMBER = r'[0-9]+(?:\.[0-9]+)*'
DOCX_NUMBER = re.compile(rf'\s*[.,;]?\s*\(\s*({NUMBER})\s*\)\s*[.,;]?\s*')

REFERENCE_NUMBER = rf'(?:\(\s*{NUMBER}\s*\)|{NUMBER}\b)'
REFERENCES = re.compile(
    rf'\b(?:формул(?:ами|ах|ам|ой|ою|а|е|у|ы)?|форм\.)\s+'
    rf'({REFERENCE_NUMBER}(?:\s*(?:[,;]|\bи\b)\s*{REFERENCE_NUMBER})*)',
    re.I,
)


class FormulaReferences(BaseReportCriterion):
    label = 'Проверка нумерации и упоминаний формул'
    _description = 'У каждой отдельной формулы должен быть уникальный номер и ссылка на неё в тексте.'
    id = 'formula_references'

    def check(self):
        if self.is_markdown:
            return answer(False, 'Проверка нумерации и упоминаний формул применима к отчётам DOCX.')

        numbers = Counter()
        references = set()
        unnumbered = []
        formula_index = 0
        for paragraph in self._body_paragraphs():
            text = paragraph.text
            number = DOCX_NUMBER.fullmatch(text)
            equation = paragraph._p.find(qn('m:oMathPara'))
            if equation is None and (number or not text.strip(' \t\r\n.,;')):
                equation = paragraph._p.find(qn('m:oMath'))
            if equation is None:
                for match in REFERENCES.finditer(text):
                    references.update(re.findall(NUMBER, match[1]))
                continue

            formula_index += 1
            if number:
                numbers[number[1]] += 1
                continue
            fragment = ''.join(node.text or '' for node in equation.iter(qn('m:t')))
            if len(fragment) > 100:
                fragment = fragment[:100] + '…'
            preview = escape(fragment) if fragment else 'текст формулы не распознан'
            unnumbered.append(f'<li>Формула №{formula_index} по порядку в отчёте: {preview}</li>')

        errors = []
        if unnumbered:
            errors.append(f'Формул без номера: {len(unnumbered)}<ul>{"".join(unnumbered)}</ul>')
        duplicates = [number for number, count in numbers.items() if count > 1]
        if duplicates:
            errors.append('Повторяются номера формул: ' + ', '.join(duplicates))
        missing = numbers.keys() - references
        if missing:
            errors.append('Нет ссылок на формулы: ' + ', '.join(sorted(missing)))
        unknown = references - numbers.keys()
        if unknown:
            errors.append('Ссылки на несуществующие формулы: ' + ', '.join(sorted(unknown)))
        if not errors:
            return answer(True, 'Пройдена!')

        numbering_hint = 'Укажите справа от формулы номер в скобках, например x = a + b (3), в том же абзаце.'
        reference_hint = 'Упомяните этот же номер в тексте, например «По формуле (3) получаем результат».'
        return answer(False, '<br>'.join([*errors, numbering_hint, reference_hint]))

    def _body_paragraphs(self):
        for paragraph in self.file.iter_paragraphs():
            style = paragraph.style.name.lower()
            if (style.startswith('heading') or style.startswith('заголовок')) and re.match(
                BODY_END_PREFIX_PATTERN, paragraph.text.strip(), re.I
            ):
                break
            if not re.fullmatch(CONTENTS_STYLE_PATTERN, style):
                yield paragraph
