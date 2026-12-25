import fitz


def export_pdf(content, rows=()):
    with fitz.open(stream=content, filetype='pdf') as document:
        for page in document:
            for annotation in list(page.annots() or []):
                page.delete_annot(annotation)
        for row in rows:
            if row.get('source') != 'manual' or row.get('status') == 'dismissed':
                continue
            number = row.get('page') or 1
            if not 1 <= number <= len(document):
                continue
            page = document[number - 1]
            bounds = page.rect
            rectangle = row.get('rect')
            if rectangle:
                area = (
                    fitz.Rect(
                        rectangle[0] * bounds.width,
                        rectangle[1] * bounds.height,
                        rectangle[2] * bounds.width,
                        rectangle[3] * bounds.height,
                    )
                    & bounds
                )
                if not area.is_empty:
                    highlight = page.add_highlight_annot(area)
                    highlight.set_colors(stroke=(0.3, 0.7, 0.45))
                    highlight.update()
                point = (max(8, min(bounds.width - 24, area.x1)), max(8, min(bounds.height - 24, area.y0)))
            else:
                point = (bounds.width - 35, 30 + (sum(1 for _ in (page.annots() or [])) % 20) * 22)
            state = 'Исправлено' if row.get('status') == 'resolved' else 'Замечание'
            text = row.get('comment') or row.get('title') or ''
            note = page.add_text_annot(point, text, icon='Comment')
            note.set_info(title=row.get('author') or 'Преподаватель', subject=state, content=text)
            note.set_open(True)
            note.update()
        return document.tobytes(garbage=4, deflate=True)
