import re

from ...reports.docx_uploader.numbering import heading_text
from ...reports.section_patterns import APPENDIX_TITLE, CONTENTS_PAGE_SUFFIX_PATTERN
from ..base_check import BaseReportCriterion, answer


class ReportHeadersAtPageTopCheck(BaseReportCriterion):
    label = "Проверка расположения разделов второго уровня с новой страницы"
    _description = ''
    id = "headers_at_page_top_check"

    def __init__(self, file_info, headers=None):
        super().__init__(file_info)
        self.headers_page = 1
        self.chapters = []
        self.headers = headers if headers else []
        self.pdf = self.file.pdf_file if self.file else None

    def late_init_vkr(self):
        self.chapters = self.file.make_chapters(self.file_type['report_type'])
        self.headers = self.find_headers()
        self.headers_page = self.file.find_header_page(self.file_type['report_type'])

    def check(self):
        if not self.has_enough_pages():
            return answer(False, "В отчете недостаточно страниц. Нечего проверять.")
        if self.is_markdown:
            return answer(False, 'Проверка расположения заголовков применима к отчётам DOCX.')
        # PDF content streams can draw the footer before the body.
        page_lines = [
            [' '.join(line.split()) for line in page.get_text(sort=True).splitlines() if line.strip()]
            for page in self.pdf.pages
        ]
        result = True
        result_str = ""
        # TODO: проверить совместимость / дублируемость LR и VKR
        if self.file_type["report_type"] == 'LR':
            if not self.headers:
                return answer(False, 'Для LR необходимо задать список headers.')
            for header in self.headers:
                found = False
                for lines in page_lines[1:]:
                    last_header_line = 0
                    collected_text = ""
                    while True:
                        collected_text += " "
                        if last_header_line >= len(lines):
                            break
                        collected_text += lines[last_header_line]
                        collected_text = collected_text.strip()
                        if collected_text.lower() == header.lower():
                            found = True
                            break
                        # first condition is needed for cases like that: collected_text == [""]
                        if len(collected_text) > 0 and header.lower().startswith(collected_text.lower()):
                            last_header_line += 1
                        else:
                            break
                    if found:
                        break
                if not found:
                    result = False
                    result_str += (
                        "<br>" if len(result_str) else ""
                    ) + f"Заголовка \"{header}\" нет в документе или он находится не в начале страницы."
        elif self.file_type["report_type"] == 'VKR':
            self.late_init_vkr()
            for lines in page_lines[: self.file.page_counter()]:
                if not self.headers:
                    return answer(
                        False,
                        "Не найдено ни одного заголовка второго уровня.<br><br>"
                        "Проверьте корректность использования стилей.",
                    )
                collected_text = ' '.join(lines[:2]).lower()
                for header in self.headers:
                    if not header["marker"]:
                        header_text = header["text"].lower()
                        if collected_text.startswith(header_text.strip()) and (
                            not re.fullmatch(CONTENTS_PAGE_SUFFIX_PATTERN, collected_text[len(header_text.strip()) :])
                            or lines[0].lower() == header_text.strip()
                        ):
                            header["marker"] = 1
                            break

            for header in self.headers:
                if not header["marker"]:
                    result = False
                    result_str += (
                        ("<br>" if len(result_str) else "") + f"Заголовок второго уровня \"{header['text']}\" "
                        f"находится не в начале страницы или занимает больше двух строк."
                    )
        else:
            result_str = (
                "Во время обработки произошла критическая ошибка - указан неверный тип работы в наборе критериев"
            )
            return answer(False, result_str)

        if not result_str:
            result_str = "Все требуемые разделы начинаются с новой страницы."
        else:
            result_str += (
                f"<br><br>Если сгенерированный PDF-файл {self.format_page_link([self.headers_page])} "
                f"имеет проблемы с оформлением, попробуйте загрузить свой PDF."
            )
        return answer(result, result_str)

    def find_headers(self):
        chapters = []
        for header in self.chapters:
            if header["style"] == 'heading 2':
                if header["text"].find(APPENDIX_TITLE) >= 0:
                    break
                chapters.append({"text": heading_text(header), "marker": 0})
        return chapters
