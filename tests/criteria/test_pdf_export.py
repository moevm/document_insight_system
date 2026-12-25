import fitz

from app.pdf_export import export_pdf


def test_unicode_comments_and_resolved_annotations_export_without_changing_text():
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), 'Original source')
    page.add_text_annot((30, 30), 'embedded private note')
    source = doc.tobytes()
    doc.close()
    rows = [
        dict(
            source='manual',
            status=status,
            page=1,
            rect=[0.1, 0.1, 0.4, 0.2],
            author='Преподаватель',
            comment='Уточнить вывод: ' + status,
        )
        for status in ('confirmed', 'resolved', 'dismissed')
    ]
    rows.append(dict(source='auto', page=1, comment='Automatic'))
    with fitz.open(stream=export_pdf(source, rows), filetype='pdf') as result:
        notes = [a.info for a in result[0].annots() if a.type[0] == 0]
        assert len(notes) == 2
        assert {n['subject'] for n in notes} == {'Замечание', 'Исправлено'}
        assert all(n['content'].startswith('Уточнить вывод') for n in notes)
        assert result[0].get_text().strip() == 'Original source'
    with fitz.open(stream=export_pdf(source), filetype='pdf') as clean:
        assert list(clean[0].annots() or []) == []
        assert clean[0].get_text().strip() == 'Original source'
