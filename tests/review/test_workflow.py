from services.review.review_module.workflow import apply_thread, thread_key


def test_thread_identity_survives_filename_page_and_version_changes():
    assert thread_key(dict(_id='v1', work_id='work', filename='old.docx'), 'n') == thread_key(
        dict(_id='v2', work_id='work', filename='renamed.docx'), 'n'
    )


def test_missing_section_is_an_open_task_not_an_accepted_fix():
    row = dict(id='n', status='confirmed', page=None, rect=None, transfer_state='unlocated')
    result = apply_thread(row, None, dict(_id='v2', work_id='work'))
    assert result['workflow_state'] == 'todo' and result['page'] is None


def test_student_selected_replacement_does_not_overwrite_the_teacher_requirement():
    row = dict(id='n', status='confirmed', comment='Удалить и заменить раздел', page=None, rect=None)
    thread = dict(
        revision=3,
        state='review',
        response=dict(
            check_id='v2',
            comment='Добавил новый раздел',
            page=4,
            rect=[0.1, 0.2, 0.8, 0.4],
            text_anchor={'exact': 'New section'},
        ),
    )
    result = apply_thread(row, thread, dict(_id='v2', work_id='work'))
    assert result['page'] == 4 and result['workflow_state'] == 'review'
    assert result['comment'] == row['comment'] and row['page'] is None
    assert result['text_anchor']['exact'] == 'New section'


def test_previous_version_response_requires_fresh_submission_but_acceptance_persists():
    row = dict(id='n', status='confirmed', page=None, rect=None)
    thread = dict(revision=2, state='review', response=dict(check_id='v1', page=1, rect=[0, 0, 1, 1]))
    result = apply_thread(row, thread, dict(_id='v2', work_id='work'))
    assert result['workflow_state'] == 'todo' and result['student_response'] is None
    assert result['page'] is None
    thread['state'] = 'accepted'
    result = apply_thread(row, thread, dict(_id='v2', work_id='work'))
    assert result['workflow_state'] == 'accepted' and result['status'] == 'resolved'
