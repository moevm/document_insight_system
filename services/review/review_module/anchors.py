import re


def locate_fragments(document, rows, include_candidates=False):
    cache = {}
    result = {}
    for row in rows:
        if row.get('rect') or row.get('source') != 'auto':
            continue
        quotes = re.findall(r'(?:Абзац|Заголовок|фрагмент)\s*"([^"]+)"', row.get('message', ''), flags=re.I)
        if row.get('anchor_quote'):
            quotes.append(row['anchor_quote'])
        for quote in reversed(quotes):
            text = quote.removesuffix('...').removesuffix('…').strip()
            if len(text) < (3 if row.get('anchor_quote') else 8):
                continue
            candidates = tuple(row.get('pages') or range(1, len(document) + 1))
            cache_key = (text, candidates)
            if cache_key not in cache:
                hits = []
                for number in candidates:
                    if not 1 <= number <= len(document):
                        continue
                    page = document[number - 1]
                    rectangles = page.search_for(text)
                    # One unique quote may wrap onto several PDF lines. Join those line
                    # boxes only after proving there is one occurrence in extracted text.
                    if len(rectangles) > 1:
                        normalized = re.sub(r'\s+', ' ', page.get_text()).casefold()
                        needle = re.sub(r'\s+', ' ', text).casefold()
                        if normalized.count(needle) == 1:
                            combined = rectangles[0]
                            for rect in rectangles[1:]:
                                combined = combined | rect
                            rectangles = [combined]
                    for rect in rectangles:
                        visible = (rect * page.rotation_matrix) & page.rect
                        if not visible.is_empty:
                            hits.append(
                                (
                                    page.number + 1,
                                    [
                                        visible.x0 / page.rect.width,
                                        visible.y0 / page.rect.height,
                                        visible.x1 / page.rect.width,
                                        visible.y1 / page.rect.height,
                                    ],
                                )
                            )
                    if len(hits) > 1 and not include_candidates:
                        break
                cache[cache_key] = hits
            hits = cache[cache_key]
            if len(hits) == 1 and (not row.get('pages') or hits[0][0] in row['pages']):
                result[row['id']] = dict(page=hits[0][0], rect=hits[0][1], anchor_text=text)
                break
            if hits and include_candidates:
                result[row['id']] = dict(candidate_locations=[dict(page=p, rect=r) for p, r in hits], anchor_text=text)
                break
    return result
