from app.main.reports.section_patterns import ABSTRACT_TITLE, REFERAT_TITLE

from ...reports.section_patterns import CONTENTS_TITLE
from ..base_check import BaseReportCriterion, answer


class ReportMaxSizeOfAbstractCheck(BaseReportCriterion):
    label = "Максимальный размер раздела Реферат в ВКР"
    _description = "Максимальный размер раздела Реферат в ВКР (1 стр.)"
    id = "max_abstract_size_check"

    def __init__(
        self,
        file_info,
        max_size=1,
        referat_header=REFERAT_TITLE,
        abstract_header=ABSTRACT_TITLE,
        contents_header=CONTENTS_TITLE,
    ):
        super().__init__(file_info)
        self.headers = []
        self.referat_size = 0
        self.abstract_size = 0
        self.max_size = max_size
        self.section_names = (referat_header, abstract_header, contents_header)

    def late_init(self):
        if self.section_names == (REFERAT_TITLE, ABSTRACT_TITLE, CONTENTS_TITLE):
            self.headers = self.file.make_headers(self.file_type['report_type'])
        else:
            self.headers = self.file.make_headers(self.file_type['report_type'], self.section_names)
        referat_page = 0
        abstract_page = 0
        main_page = 0
        for header in self.headers:
            if header["name"] == self.section_names[0]:
                referat_page = header["page"]
            if header["name"] == self.section_names[1]:
                abstract_page = header["page"]
            if header['name'].replace('C', 'С') == self.section_names[2]:
                main_page = header["page"]
        self.valid_pages = 0 < referat_page < abstract_page < main_page
        self.referat_size = abstract_page - referat_page
        self.abstract_size = main_page - abstract_page
        self.empty_pages = []
        if self.valid_pages:
            pdf = self.file.pdf_file
            text_pages = pdf.get_text_on_page()
            for start, end in ((referat_page, abstract_page), (abstract_page, main_page)):
                for number in range(start + 1, end):
                    if number not in text_pages or number > len(pdf.pages):
                        continue
                    page = pdf.pages[number - 1]
                    text = text_pages[number].strip()
                    if (not text or text.isdecimal()) and not page.get_image_info() and not page.get_drawings():
                        self.empty_pages.append(number)

    def check(self):
        if not hasattr(self.file, 'make_headers'):
            return answer(False, 'Проверка реферата применима к отчётам DOCX.')
        self.late_init()
        if not self.valid_pages:
            return answer(False, 'Не найдены разделы реферата, Abstract и содержания в требуемом порядке.')
        if self.empty_pages:
            return answer(
                False,
                'В диапазоне реферата/Abstract есть страницы без содержимого: '
                + ', '.join(self.format_page_link(self.empty_pages))
                + '. Проверьте разрывы страниц и результат конвертации PDF.',
            )
        if self.referat_size > self.max_size and self.abstract_size > self.max_size:
            return answer(False, "<br><br>Размеры разделов \"Реферат\" и \"Abstract\" превышает максимальный размер")
        if self.referat_size > self.max_size:
            return answer(
                False,
                f"<br><br>Размер раздела \"Реферат\" равен {self.referat_size} страницы, должен быть {self.max_size}",
            )
        if self.abstract_size > self.max_size:
            return answer(
                False,
                f"<br><br>Размер раздела \"Abstract\" равен {self.abstract_size} страницы, должен быть {self.max_size}",
            )
        return answer(True, "<br><br>Размеры разделов \"Реферат\" и \"Abstract\" соответствуют шаблону")
