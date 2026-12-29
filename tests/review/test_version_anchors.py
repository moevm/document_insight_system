import fitz

from app.db.types.Check import Check
from services.review.review_module.version_anchors import capture_anchor, locate_anchor


def document(lines):
    result = fitz.open()
    for line in lines:
        page = result.new_page()
        page.insert_text((70, 120), line)
    return result


def test_anchor_moves_between_pages_without_using_old_coordinates():
    with document(['Unique scientific statement for review.']) as old:
        box = old[0].search_for('Unique scientific statement for review.')[0]
        rect = [box.x0 / 595, box.y0 / 842, box.x1 / 595, box.y1 / 842]
        anchor = capture_anchor(old, 1, rect)
        assert anchor['exact'] == 'Unique scientific statement for review.'
    with document(['Added title page', anchor['exact']]) as new:
        found = locate_anchor(new, anchor)
        assert found['page'] == 2 and found['rect'] and found['transfer_state'] == 'matched'


def test_removed_or_repeated_text_never_gets_false_coordinates():
    anchor = {'exact': 'A repeated scientific statement.'}
    with document(['Other content']) as new:
        assert locate_anchor(new, anchor)['page'] is None
    with document([anchor['exact'], anchor['exact']]) as new:
        assert locate_anchor(new, anchor)['transfer_state'] == 'ambiguous'
    assert locate_anchor(new, None)['page'] is None


def test_context_disambiguates_repeated_quotes():
    anchor = {'exact': 'A repeated scientific statement.', 'prefix': 'Introduction ', 'suffix': ''}
    with document(['Introduction A repeated scientific statement.', 'Results A repeated scientific statement.']) as new:
        assert locate_anchor(new, anchor)['page'] == 1


def test_worker_pack_preserves_submission_lineage():
    row = Check(
        dict(
            user='student',
            filename='arbitrary-new-name.docx',
            work_id='123',
            previous_check_id='456',
            submission_number=3,
        )
    )
    restored = Check(row.pack(to_str=True))
    assert (restored.work_id, restored.previous_check_id, restored.submission_number) == ('123', '456', 3)


def test_replacement_between_unique_neighbours_is_only_a_proposal():
    anchor = dict(exact='Old section text', prefix='Context before paragraph', suffix='Context after paragraph')
    text = 'Context before paragraph Rewritten section text Context after paragraph'
    with document([text]) as new:
        found = locate_anchor(new, anchor)
        assert found['page'] is None and found['rect'] is None
        assert found['transfer_state'] == 'suggested' and found['suggested_location']['page'] == 1
    with document([text, text]) as new:
        assert locate_anchor(new, anchor)['transfer_state'] == 'unlocated'
    with document(['Context before paragraph Context after paragraph']) as new:
        assert locate_anchor(new, anchor)['transfer_state'] == 'unlocated'
