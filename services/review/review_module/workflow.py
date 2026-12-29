def thread_key(check, note_id):
    return f"{check.get('work_id') or check['_id']}:{note_id}"


def apply_thread(row, thread, check):
    row = dict(row)
    response = (thread or {}).get('response')
    current_response = response and response.get('check_id') == str(check['_id'])
    state = (thread or {}).get('state', 'accepted' if row.get('status') == 'resolved' else 'todo')
    if state == 'review' and not current_response:
        state = 'todo'
    row.update(
        thread_id=thread_key(check, row['id']),
        workflow_state=state,
        workflow_revision=(thread or {}).get('revision', 0),
        student_response=response if current_response else None,
        thread_events=(thread or {}).get('events', []),
        original_url=row.get('origin_url') or f"/results/{check['_id']}#review={row['id']}",
    )
    if state == 'accepted':
        row['status'] = 'resolved'
    elif thread and row.get('status') == 'resolved':
        row['status'] = 'confirmed'
    if current_response and response.get('page') and response.get('rect'):
        row.pop('suggested_location', None)
        row['source_location'] = dict(page=row.get('page'), rect=row.get('rect'))
        row.update(
            page=response['page'],
            rect=response['rect'],
            pages=[response['page']],
            text_anchor=response.get('text_anchor'),
            transfer_state='student_selected',
        )
    return row
