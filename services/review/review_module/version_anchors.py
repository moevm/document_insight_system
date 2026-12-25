import re
import unicodedata

import fitz


def normalize(text):
    return re.sub(r'\s+', ' ', unicodedata.normalize('NFKC', text)).strip()


def page_text(page):
    words = page.get_text('words', sort=True)
    parts, spans, offset = [], [], 0
    for word in words:
        text = normalize(word[4])
        if not text:
            continue
        if parts:
            offset += 1
        spans.append((offset, offset + len(text), fitz.Rect(word[:4])))
        parts.append(text)
        offset += len(text)
    return ' '.join(parts), spans


def capture_anchor(document, number, rectangle):
    if not number or not rectangle or not 1 <= number <= len(document):
        return None
    page = document[number - 1]
    region = fitz.Rect(
        rectangle[0] * page.rect.width,
        rectangle[1] * page.rect.height,
        rectangle[2] * page.rect.width,
        rectangle[3] * page.rect.height,
    )
    text, spans = page_text(page)
    selected = [
        (start, end)
        for start, end, box in spans
        if region.contains(
            (box * page.rotation_matrix).tl + ((box * page.rotation_matrix).br - (box * page.rotation_matrix).tl) * 0.5
        )
    ]
    if not selected:
        return None
    start, end = selected[0][0], selected[-1][1]
    quote = text[start:end]
    if len(quote) < 8:
        return None
    return dict(exact=quote, prefix=text[max(0, start - 60) : start], suffix=text[end : end + 60])


def locate_anchor(document, anchor):
    if not anchor or len(anchor.get('exact', '')) < 8:
        return dict(page=None, rect=None, transfer_state='unlocated')
    needle = normalize(anchor['exact'])
    hits = []
    for page in document:
        text, spans = page_text(page)
        start = text.find(needle)
        while start >= 0:
            end = start + len(needle)
            boxes = [box for a, b, box in spans if b > start and a < end]
            if boxes and any(a == start for a, _, _ in spans) and any(b == end for _, b, _ in spans):
                box = fitz.Rect(boxes[0])
                for other in boxes[1:]:
                    box |= other
                box = (box * page.rotation_matrix) & page.rect
                score = int(bool(anchor.get('prefix')) and text[:start].endswith(anchor['prefix']))
                score += int(bool(anchor.get('suffix')) and text[end:].startswith(anchor['suffix']))
                hits.append(
                    (
                        score,
                        page.number + 1,
                        [
                            box.x0 / page.rect.width,
                            box.y0 / page.rect.height,
                            box.x1 / page.rect.width,
                            box.y1 / page.rect.height,
                        ],
                    )
                )
            start = text.find(needle, start + 1)
    if not hits:
        proposal = suggest_replacement(document, anchor)
        if proposal:
            return dict(page=None, rect=None, transfer_state='suggested', suggested_location=proposal)
        return dict(page=None, rect=None, transfer_state='unlocated')
    best = max(h[0] for h in hits)
    candidates = [h for h in hits if h[0] == best]
    if len(candidates) != 1:
        return dict(page=None, rect=None, transfer_state='ambiguous')
    _, page, rect = candidates[0]
    return dict(page=page, rect=rect, transfer_state='matched')


def suggest_replacement(document, anchor):
    prefix, suffix = normalize(anchor.get('prefix', '')), normalize(anchor.get('suffix', ''))
    if len(prefix) < 12 or len(suffix) < 12:
        return None
    candidates = []
    for page in document:
        text, spans = page_text(page)
        if text.count(prefix) != 1 or text.count(suffix) != 1:
            continue
        start = text.index(prefix) + len(prefix)
        end = text.index(suffix, start) if suffix in text[start:] else -1
        if not 8 <= end - start <= 4000:
            continue
        boxes = [box for a, b, box in spans if b > start and a < end]
        if not boxes:
            continue
        box = fitz.Rect(boxes[0])
        for other in boxes[1:]:
            box |= other
        box = (box * page.rotation_matrix) & page.rect
        if not box.is_empty:
            candidates.append(
                dict(
                    page=page.number + 1,
                    rect=[
                        box.x0 / page.rect.width,
                        box.y0 / page.rect.height,
                        box.x1 / page.rect.width,
                        box.y1 / page.rect.height,
                    ],
                )
            )
    return candidates[0] if len(candidates) == 1 else None
