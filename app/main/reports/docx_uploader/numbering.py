"""Номера и отступы Word; свойства абзаца имеют приоритет над стилями списка."""

import re

from docx.oxml.ns import qn


def paragraph_properties(paragraph):
    yield paragraph._p.pPr
    style = paragraph.style
    while style is not None:
        yield style.element.pPr
        style = style.base_style


def value(element, name, default=None):
    node = element.find(qn('w:' + name)) if element is not None else None
    return node.get(qn('w:val'), default) if node is not None else default


def heading_text(header):
    text = header['text']
    layout = header.get('layout', {})
    if layout.get('format') == 'decimal' and layout.get('label') and not re.match(r'^\d', text):
        return layout['label'] + ' ' + text
    return text


def indents(paragraph, numbering_properties=None):
    """Return left/first-line offsets in cm, including a hanging first line."""
    left = first = None
    direct, *styles = paragraph_properties(paragraph)
    # Word applies numbering properties after paragraph styles (MS-OI29500
    # 17.7.2); direct formatting remains the final override.
    for properties in [direct, numbering_properties, *styles]:
        node = properties.find(qn('w:ind')) if properties is not None else None
        if node is None:
            continue
        if left is None:
            left = node.get(qn('w:start'), node.get(qn('w:left')))
        if first is None:
            hanging = node.get(qn('w:hanging'))
            direct = node.get(qn('w:firstLine'))
            if hanging is not None:
                first = -int(hanging)
            elif direct is not None:
                first = int(direct)
    return round(int(left or 0) * 2.54 / 1440, 3), round(int(first or 0) * 2.54 / 1440, 3)


class WordNumbering:
    def __init__(self, document):
        try:
            root = document.part.numbering_part.element
        except (KeyError, NotImplementedError):
            self.instances, self.abstracts, self.counters = {}, {}, {}
            return
        self.instances = {node.get(qn('w:numId')): node for node in root.findall(qn('w:num'))}
        self.abstracts = {node.get(qn('w:abstractNumId')): node for node in root.findall(qn('w:abstractNum'))}
        self.counters = {}

    def definition(self, instance, level):
        override = next(
            (node for node in instance.findall(qn('w:lvlOverride')) if node.get(qn('w:ilvl')) == str(level)), None
        )
        definition = override.find(qn('w:lvl')) if override is not None else None
        if definition is None:
            abstract = self.abstracts.get(value(instance, 'abstractNumId'))
            definition = (
                next((node for node in abstract.findall(qn('w:lvl')) if node.get(qn('w:ilvl')) == str(level)), None)
                if abstract is not None
                else None
            )
        start = value(override, 'startOverride', value(definition, 'start', '1'))
        return definition, int(start)

    def paragraph(self, paragraph):
        num_id = level = None
        for properties in paragraph_properties(paragraph):
            num = properties.find(qn('w:numPr')) if properties is not None else None
            if num_id is None:
                num_id = value(num, 'numId')
            if level is None:
                level = value(num, 'ilvl')
        if num_id in (None, '0'):
            left, first = indents(paragraph)
            return {'left_cm': left, 'first_cm': first}, None
        level = int(level or 0)
        instance = self.instances.get(num_id)
        if instance is None:
            left, first = indents(paragraph)
            return {'left_cm': left, 'first_cm': first, 'numbering_error': True}, None
        definition, start = self.definition(instance, level)
        properties = definition.find(qn('w:pPr')) if definition is not None else None
        left, first = indents(paragraph, properties)
        fmt, label = value(definition, 'numFmt'), value(definition, 'lvlText', '')
        key = num_id, level
        self.counters[key] = self.counters.get(key, start - 1) + 1
        for other in list(self.counters):
            # lvlRestart is one-based; zero explicitly disables restart.
            if other[0] == num_id and other[1] > level:
                nested, _ = self.definition(instance, other[1])
                restart = int(value(nested, 'lvlRestart', str(other[1])))
                if restart and level < restart:
                    del self.counters[other]

        def number(match):
            index = int(match.group(1)) - 1
            nested, default = self.definition(instance, index)
            if value(nested, 'numFmt') != 'decimal':
                return match.group(0)
            return str(self.counters.get((num_id, index), default))

        label = re.sub(r'%([1-9])', number, label) if fmt == 'decimal' else label
        return {
            'left_cm': left,
            'first_cm': first,
            'num_id': num_id,
            'level': level,
            'format': fmt,
            'label': label if fmt != 'none' else '',
            'explicit_indent': paragraph._p.pPr is not None and paragraph._p.pPr.find(qn('w:ind')) is not None,
        }, properties
