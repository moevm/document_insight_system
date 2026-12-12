import re
from pathlib import Path

CONTENTS_PAGE_MARKERS = ('содержание',)
CAPTION_PREFIX_LENGTH = 20
DOCUMENT_SUFFIXES = {'.doc', '.docx', '.odt'}
MARKDOWN_SUFFIXES = {'.md'}
PRESENTATION_SUFFIXES = {'.odp', '.ppt', '.pptx'}


def get_file_metadata(filename):
    extension = Path(filename or '').suffix.lower()
    if extension in DOCUMENT_SUFFIXES:
        document_type = 'document'
    elif extension in MARKDOWN_SUFFIXES:
        document_type = 'markdown'
    elif extension in PRESENTATION_SUFFIXES:
        document_type = 'presentation'
    else:
        document_type = 'unknown'
    return document_type


def normalize_text(text):
    text = re.sub(r"(-\n)", "", text or "")
    text = re.sub(r"\s+", " ", text)
    return text.lower().strip()


def _plain_text(text):
    return re.sub(r'<[^>]+>', '', text or '')


def _is_contents_page(text):
    return any(marker in text for marker in CONTENTS_PAGE_MARKERS)


def _new_section(header, text='', start_page=0):
    return {
        'header': normalize_text(header) or 'документ',
        'start_page': start_page,
        'text': normalize_text(text),
        'images': [],
    }


def _document_to_sections(document):
    sections = []
    for chapter in getattr(document, 'chapters', []):
        children = chapter.get('child', [])
        if not children:
            continue
        sections.append(
            _new_section(
                chapter.get('text', ''),
                ' '.join(child.get('text', '') for child in children),
            )
        )
    return sections


def _markdown_to_sections(document):
    sections = []
    current_section = None
    for paragraph in getattr(document, 'styled_paragraphs', []):
        text = _plain_text(paragraph.get('text', ''))
        runs = paragraph.get('runs', [])
        style = runs[0].get('style', '') if runs else ''
        if 'heading' in style:
            current_section = _new_section(text)
            sections.append(current_section)
        else:
            if current_section is None:
                current_section = _new_section('Текст до первого заголовка')
                sections.append(current_section)
            current_section['text'] = normalize_text(f"{current_section['text']} {text}")
    return sections


def _presentation_to_sections(document):
    sections = []
    for number, slide in enumerate(getattr(document, 'slides', []), 1):
        title = slide.get_title().strip() or f'Слайд {number}'
        sections.append(_new_section(title, slide.get_text(), number))
    return sections


def chapters_to_sections(document, document_type):
    if document_type == 'markdown':
        return _markdown_to_sections(document)
    if document_type == 'presentation':
        return _presentation_to_sections(document)
    if document_type == 'document':
        return _document_to_sections(document)
    return []


def _attach_image(section, image, page):
    caption = normalize_text(getattr(image, 'caption', ''))
    if caption and caption in section['text'] and image._id not in section['images']:
        section['images'].append(image._id)
    if caption and not image.page and caption[:CAPTION_PREFIX_LENGTH] in section['text']:
        from app.db.methods.image import update_image_fields

        image.page = page
        update_image_fields(image.pk, page=image.page)


def attach_pages_and_images_to_sections(sections, document, document_type):
    if not sections:
        return sections

    images = getattr(document, 'images', []) if document is not None else []

    if document_type == 'presentation':
        for section in sections:
            for image in images:
                _attach_image(section, image, section['start_page'])
        return sections

    if document_type not in {'document', 'markdown'}:
        return sections

    pdf_file = getattr(document, 'pdf_file', None)
    if pdf_file is None:
        return sections
    for page, text in pdf_file.get_text_on_page().items():
        text = normalize_text(text)
        if _is_contents_page(text):
            continue
        for section in sections:
            if not section['start_page'] and section['header'] in text:
                section['start_page'] = page
            for image in images:
                _attach_image(section, image, page)
    return sections
