from flask import Blueprint, abort, render_template, request
from flask_login import current_user, login_required

from app.db.methods import criteria_pack as criteria_pack_methods
from app.main.check_packs.pack_config import MOEVM_PACKS
from app.main.checks import CRITERIA_INFO
from app.routes.tasks import run_task
from app.server_consts import ALLOWED_EXTENSIONS
from app.work_profiles import WORK_PROFILES
from app.work_versions import owned_parent

upload = Blueprint('upload', __name__, template_folder='templates', static_folder='static')


@upload.route("/", methods=["GET", "POST"])
@login_required
def upload_main():
    if request.method == "POST":
        if current_user.is_LTI or current_user.is_admin or current_user.role == 'student':
            return run_task()
        else:
            abort(401)
    elif request.method == "GET":
        parent_id = request.args.get('previous_check_id')
        parent = owned_parent(parent_id, current_user.username) if parent_id else None
        pack = criteria_pack_methods.get_criteria_pack(current_user.criteria)
        list_of_check = pack['raw_criterions']
        file_type = current_user.file_type['type']
        check_labels_and_discrpt = {
            CRITERIA_INFO[file_type][check[0]]['label']: CRITERIA_INFO[file_type][check[0]].description(
                current_user.criteria
            )
            for check in list_of_check
        }
        formats = set(current_user.formats)
        formats = formats & ALLOWED_EXTENSIONS[file_type] if formats else ALLOWED_EXTENSIONS[file_type]
        return render_template(
            "./upload.html",
            navi_upload=False,
            parent_work=parent,
            formats=sorted(formats),
            list_of_check=check_labels_and_discrpt,
            work_profiles=WORK_PROFILES,
            profile_info={
                kind: {
                    'name': info[0],
                    'criteria': [CRITERIA_INFO['report'][row[0]]['label'] for row in MOEVM_PACKS[kind].raw_criterions],
                }
                for kind, info in WORK_PROFILES.items()
            },
        )
