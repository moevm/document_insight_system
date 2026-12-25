import re
from collections import Counter

from docx.oxml.ns import qn

from ..base_check import BaseReportCriterion, answer
from ..references import literature_numbers
from .style_check_settings import StyleCheckSettings


class ReferencesToLiteratureCheck(BaseReportCriterion):
    label = "Проверка наличия ссылок на все источники"
    _description = ''
    id = 'literature_references'

    def __init__(self, file_info, min_ref=None, max_ref=None, headers_map=None):
        super().__init__(file_info)
        self.headers = []
        self.min_ref = min_ref
        self.max_ref = max_ref
        self.literature_header = None
        self.literature_reference_text = []
        self.name_pattern = r'список[ \t]*(использованных|использованной|)[ \t]*(источников|литературы)'
        if headers_map:
            self.config = headers_map
        else:
            self.config = 'VKR_HEADERS' if (self.file_type['report_type'] == 'VKR') else 'LR_HEADERS'

    def late_init_vkr(self):
        self.headers = self.file.make_chapters(self.file_type['report_type'])
        self.headers_main = self.file.get_main_headers(self.file_type['report_type'])
        self.literature_header = self.file.find_literature_vkr(self.file_type['report_type'])
        config = StyleCheckSettings.CONFIGS.get(self.config)
        if not isinstance(config, dict):
            raise ValueError(f'Неизвестная карта заголовков: {self.config}')
        settings = config.get(self.headers_main, config.get('any_header', {}))
        if self.min_ref is None:
            self.min_ref = settings.get('min_ref_for_literature_references_check', 1)
        if self.max_ref is None:
            self.max_ref = settings.get('mах_ref_for_literature_references_check', 1000)

    def check(self):
        self.found_references = None
        result = self._check()
        if result['score'] >= 1 or self.found_references is None:
            return result
        references = self.found_references
        sources = self.literature_reference_text
        issues = []
        for number, text in enumerate(sources, 1):
            if number not in references:
                summary = 'Добавьте упоминание источника в основной текст.'
                issues.append(
                    dict(
                        title='Нет ссылки на источник',
                        summary=summary,
                        quote=text[:180],
                        detail=f'Источник {number}: {text[:180]}',
                        message=f'Источник {number}. Фрагмент "{text[:180]}". {summary}',
                    )
                )
        for number in sorted(references - set(range(1, len(sources) + 1))):
            for text in dict.fromkeys(self.reference_texts):
                if number in literature_numbers(text):
                    summary = 'Для ссылки не найден источник в списке литературы.'
                    issues.append(
                        dict(
                            title='Ссылка на несуществующий источник',
                            summary=summary,
                            quote=text[:180],
                            detail=f'Ссылка [{number}]: {text[:180]}',
                            message=f'Ссылка [{number}]. Фрагмент "{text[:180]}". {summary}',
                        )
                    )
        if not issues or self.checking_duplicate_sources():
            issues.append(
                dict(
                    title=self.label,
                    summary='Проверьте порядок и оформление списка источников.',
                    message=' '.join(str(v) for v in result['verdict']),
                )
            )
        return dict(result, issues=issues)

    def _check(self):
        if not self.has_enough_pages():
            return answer(False, "В отчете недостаточно страниц. Нечего проверять.")
        number_of_sources = 0
        start_literature_par = 0
        result_str = ''
        self.literature_reference_text = []
        self.late_init_vkr()
        header = self.literature_header
        if not header:
            return answer(False, 'Не найден Список использованных источников / список литературы.')
        start_literature_par = header['number']
        number_of_sources = self.count_sources_vkr(header)
        if not number_of_sources:
            return answer(
                False,
                'В Списке использованных источников не найдено ни одного источника.<br><br>Проверьте корректность использования нумированного списка.',  # noqa: E501
            )

        duplicates = self.checking_duplicate_sources()
        references, ref_sequence = self.search_references(start_literature_par)
        self.found_references = set(references)
        all_numbers = set(range(1, number_of_sources + 1))
        if len(references.symmetric_difference(all_numbers)) == 0:
            if not self.min_ref <= number_of_sources <= self.max_ref:
                return answer(
                    False,
                    f'Список источников оформлен верно, однако их количество ({number_of_sources}) не удовлетворяет необходимому критерию. <br> Количество источников должно быть в пределах [{self.min_ref}; {self.max_ref}].',  # noqa: E501
                )
            elif ref_sequence:
                result_str += f"Источники должны нумероваться в порядке упоминания в тексте. Неправильные последовательности: {'; '.join(num for num in ref_sequence)}"  # noqa: E501
                return answer(False, result_str)
            elif not duplicates:
                return answer(True, "Пройдена!")
        elif len(references.difference(all_numbers)):
            if len(all_numbers.difference(references)) == 0:
                references -= all_numbers
                result_str += f'Упомянуты несуществующие источники: {", ".join(str(num) for num in sorted(references))} <br> Всего источников: {number_of_sources}<br><br>'  # noqa: E501
            else:
                extras = references - all_numbers
                unnamed = all_numbers - references
                result_str += f'Упомянуты несуществующие источники: {", ".join(str(num) for num in sorted(extras))} <br> А также упомянуты не все источники: {", ".join(str(num) for num in sorted(unnamed))} <br> Всего источников: {number_of_sources}<br><br>'  # noqa: E501
        else:
            all_numbers -= references
            result_str = f'Упомянуты не все источники из списка.<br>Список источников без упоминания: {", ".join(str(num) for num in sorted(all_numbers))} <br> Всего источников: {number_of_sources}<br><br>'  # noqa: E501

        if duplicates:
            message = ''
            for duplicate in duplicates:
                message += f'<li>Источники с номерами: {duplicate[1]} ссылаются на один и тот же источник: {duplicate[0]};</li>\n'  # noqa: E501
            result_str += f'Повторяющиеся источники:<ul>\n{message}</ul>'
        result_str += '''
                    Если возникли проблемы, попробуйте сделать следующее:
                    <ul>
                        <li>Убедитесь, что для ссылки на источник используются квадратные скобки (т.е. [1], [2-4]).</li>
                        <li>Убедитесь, что для оформления списка литературы был использован нумированный список.</li>
                        <li>Убедитесь, что после и перед нумированным списком отсутствуют непустые абзацы.</li>
                        <li>Убедитесь, что один источник не разбит на две строки клавишей "Enter".</li>
                        <li>Убедитесь, что источники не дублируются.</li>
                    </ul>
                    '''
        return answer(False, result_str)

    def get_text_in_table(self, index_table):
        table = self.file.tables[index_table]
        if hasattr(table, '_cells'):
            return ' '.join(cell.text for cell in table._cells)
        return table.text_content()

    def search_references_in_text(self, text, prev_ref, array_of_references, ref_sequence):
        for number in literature_numbers(text):
            prev_ref = self.add_references(number, prev_ref, array_of_references, ref_sequence)
        return prev_ref

    def search_references(self, start_par):
        prev_ref, ref_sequence, references = 0, [], set()
        document = getattr(self.file, 'file', None)
        if document is not None and hasattr(document, 'element'):
            texts = []
            for element in document.element.body:
                text = ''.join(node.text or '' for node in element.iter(qn('w:t')))
                if re.search(self.name_pattern, text, re.I):
                    break
                texts.append(text)
        else:
            texts = [
                paragraph if isinstance(paragraph, str) else paragraph.paragraph_text
                for paragraph in self.file.paragraphs[:start_par]
            ]
        for text in texts:
            prev_ref = self.search_references_in_text(text, prev_ref, references, ref_sequence)
        self.reference_texts = texts
        return references, ref_sequence

    def add_references(self, k, prev_ref, array_of_references, ref_sequence):
        if k not in array_of_references:
            if k - prev_ref != 1:
                ref_sequence.append(f'[{prev_ref}], [{k}]')
            prev_ref = k
        else:
            if k - prev_ref == 1:
                prev_ref = k
        array_of_references.add(k)
        return prev_ref

    def checking_duplicate_sources(self) -> list:
        """Функция нахождения дубликатов в источниках"""
        normalized = [
            re.sub(r'^\s*(?:\[\d+\]|\d+[.)])\s*', '', text.lower()) for text in self.literature_reference_text
        ]
        normalized = [' '.join(text.split()) for text in normalized]
        counter = Counter(normalized)

        duplicates = []
        for text, count in counter.items():
            if count >= 2:
                positions_duplicates = [
                    i + 1 for i, text_in_ref in enumerate(self.literature_reference_text) if text == normalized[i]
                ]

                if positions_duplicates:
                    duplicates.append(
                        (self.literature_reference_text[positions_duplicates[0] - 1], positions_duplicates)
                    )

        return duplicates

    def find_start_paragraph(self):
        start_index = 0
        for i in range(len(self.file.paragraphs)):
            text_string = self.file.paragraphs[i].to_string().lower().split('\n')[1]
            if re.fullmatch(f'{self.name_pattern}', text_string):
                start_index = i
                break
        return start_index

    def count_sources_vkr(self, header):
        literature_counter = 0
        if not len(header["child"]):
            return literature_counter
        for child in header["child"]:
            if child["text"].upper().startswith('ПРИЛОЖЕНИЕ'):
                break
            # if re.search(f"дата обращения", child["text"].lower()):
            literature_counter += 1
            self.literature_reference_text.append(child["text"])
        return literature_counter

    def count_sources(self):
        literature_counter = 0
        start_page, end_page = self.search_literature_start_pdf()
        for i in range(start_page, end_page + 1):
            one_page = self.file.pdf_file.text_on_page[i].split('\n')
            first_string = -1
            last_string = len(one_page)

            for j in range(len(one_page)):
                one_str_lowercase = one_page[j].lower()
                if re.search(self.name_pattern, one_str_lowercase):
                    first_string = j
                    break
            for j in range(first_string, len(one_page)):
                if re.search('приложение а[\n .]', one_page[j].lower()):
                    last_string = j
                    break

            for ind in range(first_string + 1, last_string):
                if re.match(f"{literature_counter + 1}.", one_page[ind]):
                    literature_counter += 1
                    self.literature_reference_text.append(one_page[ind])
        return literature_counter

    def search_literature_start_pdf(self):
        start_page = 0
        end_page = self.file.pdf_file.page_count_all
        for i in self.file.pdf_file.text_on_page.keys():
            lowercase_str = self.file.pdf_file.text_on_page[i].lower()
            if re.search(self.name_pattern, lowercase_str):
                start_page = i
            if re.search('приложение а[\n .]', lowercase_str):
                end_page = i
                break
        return start_page, end_page
