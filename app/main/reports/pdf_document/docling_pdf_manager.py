from functools import lru_cache
from pathlib import Path

from docling.datamodel.base_models import InputFormat
from docling.datamodel.pipeline_options import PdfPipelineOptions
from docling.document_converter import DocumentConverter, PdfFormatOption
from docling_core.types.doc import PictureItem

from app.utils import convert_to


@lru_cache(maxsize=1)
def _get_converter() -> DocumentConverter:
    options = PdfPipelineOptions(generate_parsed_pages=True)
    return DocumentConverter(format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=options)})


class DoclingPdfManager:
    def __init__(self, path_to_file: str | Path, pdf_filepath: str | Path | None) -> None:

        if not pdf_filepath:
            pdf_filepath = convert_to(path_to_file, target_format='pdf')

        conversion = _get_converter().convert(pdf_filepath)
        self.doc = conversion.document
        self._conversion_pages = conversion.pages

        self.pictures_by_page: dict[int, list[PictureItem]] = {
            page_no: [] for page_no in self.doc.pages
        }

        for picture in self.doc.pictures:
            for page_no in {prov.page_no for prov in picture.prov}:
                self.pictures_by_page[page_no].append(picture)

        self.pages = self.doc.pages
        self.page_count_all = len(self.doc.pages)
        self.text_on_page = self.get_text_on_page()

    def get_text_on_page(self, start_page: int | None = None, end_page: int | None = None) -> dict[int, str]:
        start = 1 if start_page is None else max(start_page, 1)
        end = self.page_count_all if end_page is None else min(end_page, self.page_count_all)
        return {index: self.doc.export_to_text(page_no=index) for index in range(start, end + 1)}

    def get_uri_pages(self, start_page: int | None = None, end_page: int | None = None) -> dict[str, list[int]]:
        start = 1 if start_page is None else max(start_page, 1)
        end = self.page_count_all if end_page is None else min(end_page, self.page_count_all)
        uri_pages = {}
        for page in self._conversion_pages:
            page_no = page.page_no
            if not start <= page_no <= end or page.parsed_page is None:
                continue
            for link in page.parsed_page.hyperlinks:
                if link.uri:
                    pages = uri_pages.setdefault(str(link.uri), [])
                    if page_no not in pages:
                        pages.append(page_no)
        return uri_pages

    def get_image_num(self) -> int:
        return len({id(picture) for pictures in self.pictures_by_page.values() for picture in pictures})

    def page_images(self, page_without_pril: int) -> float:
        total_height = 0
        for page_no, pictures in self.pictures_by_page.items():
            if not 1 <= page_no <= page_without_pril:
                continue
            for picture in pictures:
                for prov in picture.prov:
                    if prov.page_no == page_no and prov.bbox is not None:
                        total_height += prov.bbox.height

        return total_height

    def page_images_count(self, page_without_pril: int) -> int:
        """Считает изображения, распознанные на страницах без приложения."""
        return sum(len(pictures) for page_no, pictures in self.pictures_by_page.items() if 1 <= page_no <= page_without_pril)

    def page_height(self, page_without_pril: int) -> float:
        """
        Dont have bottom_margin and top_margin
        """
        first_page = self.doc.pages[1]
        page_size = first_page.size
        height = page_size.height

        available_space = height * page_without_pril
        return available_space

    def page_rows_text(self, page_num: int) -> list[dict[str, str | float]]:
        result = []

        for item in self.doc.texts:
            if not item.prov:
                continue
            for prov in item.prov:
                if prov.page_no == page_num and prov.bbox:
                    result.append(
                        {
                            "text": item.text,
                            "x0": prov.bbox.l,
                            "y0": prov.bbox.t,
                            "x1": prov.bbox.r,
                            "y1": prov.bbox.b,
                        }
                    )
                    break

        return result
