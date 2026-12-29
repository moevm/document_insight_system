import re
import unicodedata

from docx.oxml.ns import qn


def heading_text(text):
    text = ' '.join(unicodedata.normalize('NFKC', text).split()).strip().casefold()
    return re.sub(r'^\d+(?:\.\d+)*[.)]?\s+', '', text).rstrip(': .')


def styles(paragraph):
    style, seen = paragraph.style, set()
    while style is not None and style.style_id not in seen:
        seen.add(style.style_id)
        yield style
        style = style.base_style


def paragraph_role(paragraph):
    text = paragraph.text.strip()
    if re.match(r'^(?:продолжение|окончание)\s+таблицы\s+\d+(?:\.\d+)*\.?\s*$', text, re.I):
        return 'table_caption'
    if re.match(r'^таблица\s+\d+(?:\.\d+)*\s*[—–-]\s*\S', text, re.I):
        return 'table_caption'
    if re.match(r'^рисунок\s+\d+(?:\.\d+)*\s*[—–-]\s*\S', text, re.I):
        return 'figure_caption'
    for style in styles(paragraph):
        name = style.name.casefold()
        if any(key in name for key in ('toc ', 'оглавлен', 'содержание')):
            return 'toc'
        if any(key in name for key in ('body text', 'основной текст', 'базовый')):
            return 'body'
        if any(key in name for key in ('heading', 'заголовок')):
            return 'heading'
        if any(key in name for key in ('листинг', 'listing', 'code', 'содержимое таблицы', 'list ', 'список')):
            return 'special'
        if 'подпись таблицы' in name:
            return 'table_caption' if re.match(r'^таблица\s+\d+', text, re.I) else 'caption_body'
        if 'подпись для рисунков' in name:
            return 'figure_caption' if re.match(r'^рисунок\s+\d+', text, re.I) else 'caption_body'
    for element in [paragraph._p, *(s.element for s in styles(paragraph))]:
        levels = element.xpath('./w:pPr/w:outlineLvl')
        if levels:
            return 'heading' if int(levels[0].get(qn('w:val'))) < 9 else 'body'
    return 'body'


STRUCTURAL = {
    'введение',
    'заключение',
    'список использованных источников',
    'список литературы',
    'список использованной литературы',
    'определения, обозначения и сокращения',
}
LAB_SECTIONS = {
    'цель работы',
    'выполнение работы',
    'выполнение лабораторной работы',
    'ход работы',
    'результаты работы',
    'выводы',
}


def is_section(paragraph):
    return paragraph_role(paragraph) == 'heading' or heading_text(paragraph.text) in STRUCTURAL | LAB_SECTIONS
