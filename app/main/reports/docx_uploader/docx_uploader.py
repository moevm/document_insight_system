import re
from functools import reduce
from types import SimpleNamespace

import docx
from docx.oxml.ns import qn

from app.main.reports.section_patterns import ABSTRACT_TITLE, REFERAT_TITLE

from ..document_uploader import DocumentUploader
from ..pdf_document.pdf_document_manager import PdfDocumentManager
from ..section_patterns import APPENDIX_PAGE_PATTERN, CONTENTS_TITLE, LITERATURE_PATTERN
from .core_properties import CoreProperties
from .inline_shape import InlineShape
from .paragraph import Paragraph
from .style import Style
from .table import Cell, Table

EMU_PER_CENTIMETER = 360000
IMAGE_CAPTION_STYLE = 'вкр_подпись для рисунков'
DEFAULT_IMAGE_CAPTION = 'picture without caption'
GRAPHIC_XML_MARKER = 'graphic'
IMAGE_DRAWING_NAMESPACE = {'a': 'http://schemas.openxmlformats.org/drawingml/2006/main'}
WORDPROCESSING_DRAWING_NAMESPACE = {'wp': 'http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing'}
IMAGE_BLIP_PATH = './/a:blip'
IMAGE_EXTENT_PATH = './/wp:extent'
IMAGE_RELATIONSHIP_ATTRIBUTE = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}embed'


class DocxUploader(DocumentUploader):
    def __init__(self):
        super().__init__()
        self.inline_shapes = []
        self.core_properties = None
        self.headers = []
        self.headers_main = ''
        self.file = None
        self.special_paragraph_indices = {}
        self.headers_page = 0
        self.page_count = 0  # без приложений
        self.literature_page = 0

    def upload(self, file, pdf_filepath=''):
        self.file = docx.Document(file)
        # Expose visible paragraphs/tables inside Word content controls to python-docx.
        # This changes only the in-memory reader; the uploaded file is preserved.
        for control in reversed(list(self.file.element.iter(qn('w:sdt')))):
            content = control.find(qn('w:sdtContent'))
            parent = control.getparent()
            if content is not None and parent is not None:
                index = parent.index(control)
                for child in list(content):
                    parent.insert(index, child)
                    index += 1
                parent.remove(control)
        # Word uses logical start/end alignment; python-docx only accepts left/right.
        for root in (self.file.element, self.file.styles.element):
            for alignment in root.xpath('.//w:jc'):
                value = alignment.get(qn('w:val'))
                if value in ('start', 'end'):
                    alignment.set(qn('w:val'), 'left' if value == 'start' else 'right')
        self.pdf_file = PdfDocumentManager(file, pdf_filepath)

    def parse(self):
        self.core_properties = CoreProperties(self.file)
        for i in range(len(self.file.inline_shapes)):
            self.inline_shapes.append(InlineShape(self.file.inline_shapes[i]))
        self.paragraphs = self.__make_paragraphs(self.file.paragraphs)
        self.parse_effective_styles()
        self.tables = self.__make_table(self.file.tables)

    def __make_paragraphs(self, paragraphs):
        tmp_paragraphs = []
        for i in range(len(paragraphs)):
            if len(paragraphs[i].text.strip()):
                tmp_paragraphs.append(Paragraph(paragraphs[i]))
        return tmp_paragraphs

    def make_chapters(self, work_type='VKR'):
        if not self.chapters:
            tmp_chapters = []
            # find headers
            header_ind = -1
            par_num = 0
            head_par_ind = -1
            for par_ind in range(len(self.styled_paragraphs)):
                head_par_ind += 1
                style_name = self.paragraphs[par_ind].paragraph_style_name.lower()
                if style_name.find("heading") >= 0:
                    header_ind += 1
                    par_num = 0
                    tmp_chapters.append(
                        {
                            "style": style_name,
                            "text": self.styled_paragraphs[par_ind]["text"].strip(),
                            "styled_text": self.styled_paragraphs[par_ind],
                            "number": head_par_ind,
                            "child": [],
                        }
                    )
                elif header_ind >= 0:
                    par_num += 1
                    tmp_chapters[header_ind]["child"].append(
                        {
                            "style": style_name,
                            "text": self.styled_paragraphs[par_ind]["text"],
                            "styled_text": self.styled_paragraphs[par_ind],
                            "number": head_par_ind,
                        }
                    )
            self.chapters = tmp_chapters
        return self.chapters

    def make_headers(self, work_type, required_headers=None):
        configuration = (work_type, tuple(required_headers) if required_headers is not None else None)
        if getattr(self, '_headers_configuration', None) != configuration:
            self.headers = []
            self._headers_configuration = configuration
        if not self.headers:
            if work_type == 'VKR' or required_headers is not None:
                # find first pages
                headers = [
                    {
                        "name": "Титульный лист",
                        "marker": False,
                        "key": "санкт-петербургский государственный",
                        "main_character": True,
                        "page": 0,
                    },
                    {
                        "name": "Задание на выпускную квалификационную работу",
                        "marker": False,
                        "key": "задание",
                        "main_character": True,
                        "page": 0,
                    },
                    {
                        "name": "Календарный план",
                        "marker": False,
                        "key": "календарный план",
                        "main_character": True,
                        "page": 0,
                    },
                    {
                        "name": REFERAT_TITLE,
                        "marker": False,
                        "key": REFERAT_TITLE.lower(),
                        "main_character": False,
                        "page": 0,
                    },
                    {
                        "name": ABSTRACT_TITLE,
                        "marker": False,
                        "key": ABSTRACT_TITLE.lower(),
                        "main_character": False,
                        "page": 0,
                    },
                    {
                        "name": CONTENTS_TITLE,
                        "marker": False,
                        "key": CONTENTS_TITLE.lower(),
                        "main_character": False,
                        "page": 0,
                    },
                ]
                if required_headers is not None:
                    headers = [
                        {'name': name, 'key': name.lower(), 'marker': False, 'main_character': False, 'page': 0}
                        for name in required_headers
                    ]
                self.page_counter()
                previous_page = 0
                for header in headers:
                    for page, text in self.pdf_file.get_text_on_page(end_page=self.page_count).items():
                        first_line = text.splitlines()[0].strip().lower() if text.splitlines() else ''
                        if page > previous_page and header['key'] in first_line:
                            header['marker'] = True
                            header['page'] = page
                            previous_page = page
                            break
                self.headers = headers
        return self.headers

    def get_main_headers(
        self, work_type
    ):  # this method helps to avoid mistake in "needed_headers_check" (because of structure checks for md)
        if not self.headers_main:
            if work_type == 'VKR':
                self.headers_main = self.make_headers(work_type)[1]['name']
        return self.headers_main

    def __make_table(self, tables):
        for i in range(len(tables)):
            table = []
            for j in range(len(tables[i].rows)):
                row = []
                for k in range(len(tables[i].rows[j].cells)):
                    tmp_paragraphs = self.__make_paragraphs(tables[i].rows[j].cells[k].paragraphs)
                    row.append(Cell(tables[i].rows[j].cells[k], tmp_paragraphs))
                table.append(row)
            self.tables.append(Table(tables[i], table))
        return tables

    def find_header_page(self, work_type):
        if not self.headers_page:
            if work_type != 'VKR':
                self.headers_page = 1
                return self.headers_page
            for header in self.make_headers(work_type):
                if header["name"].find(CONTENTS_TITLE) >= 0:
                    if not header["page"]:
                        self.headers_page = 1
                    else:
                        self.headers_page = header["page"]
                    break
        return self.headers_page

    def find_literature_page(self, work_type=None):
        if not self.literature_page:
            for page, text in self.pdf_file.get_text_on_page().items():
                first_lines = ' '.join(text.splitlines()[:2])
                if any(
                    re.fullmatch(
                        LITERATURE_PATTERN,
                        line.strip(),
                        re.I,
                    )
                    for line in (text.splitlines()[0] if text.splitlines() else '', first_lines)
                ):
                    self.literature_page = page
                    break
        return self.literature_page

    def find_literature_vkr(self, work_type):
        if not self.literature_header:
            for header in self.make_chapters(work_type):
                header_text = header["text"].lower()
                if re.search(LITERATURE_PATTERN, header_text):
                    self.literature_header = header
        return self.literature_header

    # Parses styles once; subsequent calls have no effect, since the file itself shouldn't change
    def parse_effective_styles(self):
        if self.styled_paragraphs:
            return
        for par in filter(lambda p: len(p.text.strip()) > 0, self.file.paragraphs):
            paragraph = {"text": par.text, "runs": []}
            for run in filter(lambda r: len(r.text.strip()) > 0, par.runs):
                paragraph["runs"].append({"text": run.text, "style": Style(run, par)})
            self.styled_paragraphs.append(paragraph)

    def get_paragraph_indices_by_style(self, style_list):
        result = []
        for template_style in style_list:
            matched_pars = []
            for i in range(len(self.styled_paragraphs)):
                par = self.styled_paragraphs[i]
                if reduce(lambda prev, run: prev and run["style"].matches(template_style), par["runs"], True):
                    matched_pars.append(i)
            result.append(matched_pars)
        return result

    def page_counter(self):
        if not self.page_count:
            for _, v in self.pdf_file.text_on_page.items():
                line = v[:20] if len(v) > 21 else v
                match = re.search(APPENDIX_PAGE_PATTERN, line.strip())
                if match:
                    remaining_text = line[match.end() :]
                    match_ellipsis = re.match(r'\.{2,}\s*', remaining_text.lstrip())
                    if not match_ellipsis:
                        break
                self.page_count += 1
                line = ''
                lines = v.split("\n")
                for i in range(len(lines)):
                    if i > 1:
                        break
                    if i > 0:
                        line += " "
                    line += lines[i].strip()
                self.first_lines.append(line.lower())
        return self.page_count

    def upload_from_cli(self, file):
        self.upload(file=file)

    def print_info(self):
        print(self.core_properties.to_string())
        for i in range(len(self.paragraphs)):
            print(self.paragraphs[i].to_string())

    def __str__(self):
        return (
            self.core_properties.to_string()
            + '\n'
            + '\n'.join([self.paragraphs[i].to_string() for i in range(len(self.paragraphs))])
        )

    def show_chapters(self, work_type):
        chapters_str = "<br>"
        for header in self.make_chapters(work_type):
            if header["style"] == 'heading 2':
                chapters_str += header["text"] + "<br>"
            else:
                chapters_str += "&nbsp;&nbsp;&nbsp;&nbsp;" + header["text"] + "<br>"
        return chapters_str

    def _find_image_data_and_size(self, run):
        if GRAPHIC_XML_MARKER not in run._element.xml:
            return None
        for image_stream in run._element.findall(IMAGE_BLIP_PATH, namespaces=IMAGE_DRAWING_NAMESPACE):
            embed_id = image_stream.get(IMAGE_RELATIONSHIP_ATTRIBUTE)
            if not embed_id:
                continue
            image_data = self.file.part.related_parts[embed_id].blob
            extent = run._element.find(IMAGE_EXTENT_PATH, namespaces=WORDPROCESSING_DRAWING_NAMESPACE)
            if extent is None:
                return SimpleNamespace(data=image_data, size=(None, None))
            return SimpleNamespace(
                data=image_data,
                size=(
                    int(extent.get('cx')) / EMU_PER_CENTIMETER,
                    int(extent.get('cy')) / EMU_PER_CENTIMETER,
                ),
            )
        return None

    def _find_image_caption(self, paragraph_index):
        paragraphs = self.file.paragraphs
        end_index = min(paragraph_index + 3, len(paragraphs))
        for index in range(paragraph_index, end_index):
            paragraph = paragraphs[index]
            if index > paragraph_index and any(
                GRAPHIC_XML_MARKER in run._element.xml for run in paragraph.runs
            ):
                break
            style_name = paragraph.style.name.lower()
            text = paragraph.text.strip()
            if text and style_name == IMAGE_CAPTION_STYLE and 'Рисунок' in text:
                return text
        return DEFAULT_IMAGE_CAPTION

    def extract_images_with_captions(self, check_id):
        from app.db.methods.image import get_images_by_check_id, save_image_to_db

        self.check_id = str(check_id)
        if not self.images:
            for i, paragraph in enumerate(self.file.paragraphs):
                for run in paragraph.runs:
                    image_info = self._find_image_data_and_size(run)
                    if image_info is None:
                        continue
                    save_image_to_db(
                        [check_id],
                        image_info.data,
                        self._find_image_caption(i),
                        image_info.size,
                    )

            self.images = get_images_by_check_id([check_id])


def main(args):
    file = args.file
    uploader = DocxUploader()
    uploader.upload_from_cli(file=file)
    uploader.parse()
    uploader.print_info()
    uploader.parse_effective_styles()
