import re

ALIGNMENTS = {
    'LEFT': 'по левому краю',
    'CENTER': 'по центру',
    'RIGHT': 'по правому краю',
    'JUSTIFY': 'по ширине',
    'DISTRIBUTE': 'распределённое',
    'JUSTIFY_MED': 'по ширине (среднее)',
    'JUSTIFY_HI': 'по ширине (высокое)',
    'JUSTIFY_LOW': 'по ширине (низкое)',
    'THAI_JUSTIFY': 'по ширине (тайское)',
}


def russian_value(value):
    if isinstance(value, (list, tuple, set)):
        return ' или '.join(russian_value(item) for item in value)
    if value is None:
        return 'не определено'
    if isinstance(value, bool):
        return 'да' if value else 'нет'
    text = str(value)
    # Replace enums only in technical values; quoted English document text stays intact.
    text = re.sub(
        r'\b(' + '|'.join(ALIGNMENTS) + r')\b(?:\s*\(\d+\))?',
        lambda m: ALIGNMENTS[m[1]],
        text,
    )
    text = re.sub(r'\bTrue\b', 'да', text)
    text = re.sub(r'\bFalse\b', 'нет', text)
    text = re.sub(r'\bNone\b', 'не определено', text)
    # Old python-docx tuples contain both enum names and numeric codes.
    if text.startswith('(') and text.endswith(')') and ',' in text:
        text = ' или '.join(part.strip() for part in text[1:-1].split(',') if part.strip())
    return text


def localize_verdict(value):
    return re.sub(
        r'((?:ожидалось|фактически)\s*")([^"]*)(")',
        lambda m: m[1] + russian_value(m[2]) + m[3],
        str(value),
    )
