import re
import statistics
import unicodedata


def normalized(text):
    return ' '.join(unicodedata.normalize('NFKC', text).split()).casefold()


def measure_indent(pages, text):
    quote = ' '.join(text.split())[:180].strip()
    if len(quote) < 20:
        return None
    hits = []
    for page in pages:
        rectangles = page.search_for(quote)
        if not rectangles:
            continue
        content = page.get_text()
        variants = (normalized(content), normalized(re.sub(r'(?<=\w)-\s*\n\s*(?=\w)', '', content)))
        if not any(v.count(normalized(quote)) == 1 for v in variants):
            return None
        hits.append((page, rectangles))
        if len(hits) > 1:
            return None
    if len(hits) != 1:
        return None
    page, rectangles = hits[0]
    if page.rotation:
        return None
    lines = []
    for rect in sorted(rectangles, key=lambda r: (r.y0, r.x0)):
        if lines and abs(lines[-1][0] - rect.y0) < 2:
            lines[-1][1] = min(lines[-1][1], rect.x0)
        else:
            lines.append([rect.y0, rect.x0])
    if len(lines) < 2:
        return None
    starts = [line[1] for line in lines[1:]]
    if max(starts) - min(starts) > 1.5:
        return None
    heights = [r.height for r in rectangles]
    if any(b[0] - a[0] > statistics.median(heights) * 2.5 for a, b in zip(lines, lines[1:], strict=False)):
        return None
    indent = (lines[0][1] - statistics.median(starts)) * 2.54 / 72
    return dict(cm=round(indent, 3), page=page.number + 1)
