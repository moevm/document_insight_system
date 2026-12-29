def can_review_check(db, user, check):
    if not user or not check:
        return False
    if user.get('is_admin'):
        return True
    if db.review_assignments.find_one({'check_id': check['_id'], 'reviewers': user['username']}):
        return True
    if user.get('role') != 'teacher':
        return False
    owner = db.users.find_one({'username': check.get('user')}, {'group_id': 1}) or {}
    group_id = check.get('group_id') or owner.get('group_id')
    return bool(group_id and db.groups.find_one({'_id': group_id, 'teachers': user['username']}))


def can_read_check(db, user, check):
    return bool(user and check and (check.get('user') == user['username'] or can_review_check(db, user, check)))
