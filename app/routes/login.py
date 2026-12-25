import hmac
import secrets

from flask import Blueprint, abort, redirect, render_template, request, session, url_for
from flask_login import current_user, login_user

import app.servants.user as user

login = Blueprint('login', __name__, template_folder='templates', static_folder='static')


def account_switch_token():
    if 'account_switch_token' not in session:
        session['account_switch_token'] = secrets.token_urlsafe(32)
    return session['account_switch_token']


@login.app_context_processor
def account_switch_template_context():
    return {'account_switch_token': account_switch_token}


@login.post('/switch')
def switch_account():
    if current_user.is_authenticated:
        expected = session.get('account_switch_token', '')
        supplied = request.form.get('csrf', '')
        if not expected or not supplied.isascii() or not hmac.compare_digest(expected, supplied):
            abort(403, 'Обновите страницу и повторите смену аккаунта.')
        user.logout()
        session.pop('account_switch_token', None)
        session.pop('review_csrf', None)
    return redirect(url_for('login.login_main'), code=303)


@login.route("/", methods=["GET", "POST"])
def login_main():
    if request.method == "GET":
        return render_template("./login.html", navi_upload=False)
    elif request.method == "POST":
        u = user.login(request.json)
        return u.username if u is not None and login_user(u, remember=True) else ""
