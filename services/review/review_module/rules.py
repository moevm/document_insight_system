import hashlib
import json
import math
import re
from html.parser import HTMLParser

from .formatting_values import localize_verdict, russian_value


class VerdictParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.pages = set()

    def handle_data(self, data):
        self.parts.append(data)

    def handle_starttag(self, tag, attrs):
        if tag in ('br', 'p', 'li'):
            self.parts.append(' ')
        if tag == 'a':
            match = re.search(r'#page=(\d+)(?:\D|$)', dict(attrs).get('href', ''))
            if match and int(match[1]) > 0:
                self.pages.add(int(match[1]))


def plain_verdict(value):
    parser = VerdictParser()
    values = value if isinstance(value, (list, tuple)) else [value]
    for part in values:
        parser.feed(str(part))
        parser.parts.append(' ')
    return re.sub(r'\s+', ' ', ''.join(parser.parts)).strip()[:6000], sorted(parser.pages)


def short_issue(title, message):
    match = re.search(r'([^:."]+): ожидалось "([^"]+)", фактически "([^"]+)"', message)
    if match:
        property_name, expected, actual = (part.strip() for part in match.groups())
        name = {'Имя шрифта': 'Шрифт'}.get(property_name, property_name)
        unit = ''
        if name.endswith((', пт', ', см')):
            name, unit = name.rsplit(', ', 1)
            unit = ' ' + unit

        def formatted(value):
            return f'{float(value):g}{unit}' if re.fullmatch(r'-?\d+(?:\.\d+)?', value) else russian_value(value)

        return name[:80], f'Нужно: {formatted(expected)}. Сейчас: {formatted(actual)}.'
    return title[:100], re.sub(r'\s+', ' ', message).strip()[:220]


def criterion_messages(criterion):
    if isinstance(criterion.get('issues'), list):
        return [
            (str(item['message']), [item['page']] if type(item.get('page')) is int and item['page'] > 0 else [])
            for item in criterion['issues']
            if isinstance(item, dict) and item.get('message')
        ]
    raw = criterion.get('verdict', [])
    if criterion.get('id') not in ('style_check', 'header_check', 'main_text_check'):
        return [plain_verdict(raw)]
    values = raw if isinstance(raw, (list, tuple)) else [raw]
    parts = []
    for value in values:
        parts.extend(re.split(r'<br\s*/?>', str(value), flags=re.I))
    return [plain_verdict(part) for part in parts if plain_verdict(part)[0]] or [plain_verdict(raw)]


def proposal_rows(check, version, page_count=None):
    rows = []
    criteria = check.get('enabled_checks', [])
    if not isinstance(criteria, list) or not check.get('is_ended', True) or check.get('is_failed'):
        return rows
    for index, criterion in enumerate(criteria):
        if not isinstance(criterion, dict) or not isinstance(criterion.get('score'), (int, float)):
            continue
        if criterion['score'] >= 1:
            continue
        message, _ = plain_verdict(criterion.get('verdict', []))
        # A checker crash is a technical failure, not a student's typical mistake.
        if 'Информация об ошибке для администратора:' in message:
            continue
        type_id = f"{check.get('file_type', {}).get('type', 'report')}:{criterion.get('id', index)}"
        key = hashlib.sha256(f'{version}:{index}:{type_id}'.encode()).hexdigest()[:24]
        for issue_index, (issue, issue_pages) in enumerate(criterion_messages(criterion)):
            issue_pages = [p for p in issue_pages if page_count is None or p <= page_count]
            short_title, summary = short_issue(str(criterion.get('name', 'Замечание проверки')), issue)
            structured = criterion.get('issues', [])
            if issue_index < len(structured):
                short_title = str(structured[issue_index].get('title', short_title))[:100]
                summary = str(structured[issue_index].get('summary', summary))[:500]
            issue_key = (
                key if issue_index == 0 else hashlib.sha256(f'{key}:{issue_index}:{issue}'.encode()).hexdigest()[:24]
            )
            rows.append(
                {
                    'id': 'auto-' + issue_key,
                    'type_id': type_id,
                    'title': short_title,
                    'summary': summary,
                    'detail': str(structured[issue_index].get('detail', structured[issue_index].get('quote', '')))
                    if issue_index < len(structured)
                    else '',
                    'anchor_quote': str(structured[issue_index].get('quote', ''))
                    if issue_index < len(structured)
                    else '',
                    'message': localize_verdict(issue) or 'Проверьте выполнение этого критерия.',
                    'page': issue_pages[0] if issue_pages else None,
                    'pages': issue_pages,
                    'rect': None,
                    'source': 'auto',
                    'status': 'suggested',
                    'severity': 1 if criterion.get('warning') else 2,
                    'comment': '',
                    'author': None,
                    'updated_at': None,
                    'revision': 0,
                }
            )
    return rows


def validate_note(data, page_count):
    if not isinstance(data, dict):
        raise ValueError('Ожидается объект JSON.')
    comment = data.get('comment', '')
    title = data.get('title', 'Комментарий преподавателя')
    if not isinstance(comment, str) or not comment.strip() or len(comment) > 6000:
        raise ValueError('Введите комментарий от 1 до 6000 символов.')
    if not isinstance(title, str) or not title.strip() or len(title) > 200:
        raise ValueError('Название должно содержать от 1 до 200 символов.')
    severity = data.get('severity', 2)
    if type(severity) is not int or severity not in (1, 2, 3):
        raise ValueError('Важность: 1, 2 или 3.')
    status = data.get('status', 'confirmed')
    if status not in ('confirmed', 'dismissed', 'resolved', 'deferred'):
        raise ValueError('Неизвестный статус замечания.')
    page = data.get('page')
    if page is not None and (type(page) is not int or not 1 <= page <= page_count):
        raise ValueError('Страница отсутствует в этом PDF.')
    rect = data.get('rect')
    if rect is not None:
        if page is None or not isinstance(rect, list) or len(rect) != 4:
            raise ValueError('Область должна быть привязана к странице PDF.')
        if any(type(v) not in (float, int) or not math.isfinite(v) or not 0 <= v <= 1 for v in rect):
            raise ValueError('Координаты области должны находиться в диапазоне от 0 до 1.')
        if rect[0] >= rect[2] or rect[1] >= rect[3]:
            raise ValueError('Некорректные границы области.')
    category = data.get('category', 'Содержание')
    if category not in ('Содержание', 'Оформление', 'Структура', 'Источники', 'Другое'):
        raise ValueError('Неизвестная категория замечания.')
    return dict(
        title=title.strip(),
        comment=comment.strip(),
        severity=severity,
        status=status,
        page=page,
        rect=rect,
        category=category,
    )


def merge_rows(proposals, stored, reviewer):
    overrides = {row['id']: row for row in stored}
    result = [dict(row, **overrides.pop(row['id'], {})) for row in proposals]
    result.extend(dict(row) for row in overrides.values())
    current = {row['id']: row for row in proposals}
    for row in result:
        if row.get('source') != 'auto':
            continue
        old_summary, old_message = row.get('summary', ''), row.get('message', '')
        if row['id'] in current:
            for key in ('summary', 'message'):
                row[key] = current[row['id']].get(key, row.get(key, ''))
        else:
            row['message'] = localize_verdict(old_message)
            row['title'], row['summary'] = short_issue(row.get('title', 'Замечание'), row['message'])
        # Only replace a previously auto-filled comment; retain authored teacher explanations.
        if row.get('comment') and row['comment'] in (old_summary, old_message):
            row['comment'] = row.get('summary') or row['message']
    if not reviewer:
        result = [r for r in result if r['status'] in ('confirmed', 'resolved')]
    return sorted(result, key=lambda r: (-r.get('severity', 2), r.get('page') or 10**6, r['id']))


def review_fingerprint(check):
    return hashlib.sha256(
        json.dumps(check.get('enabled_checks'), ensure_ascii=False, sort_keys=True).encode()
    ).hexdigest()
