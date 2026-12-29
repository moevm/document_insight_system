from os.path import join

from bson import ObjectId
from celery import chain
from celery.result import AsyncResult
from flask import Blueprint, abort, current_app, jsonify, request
from flask_login import current_user, login_required

from app.db.methods import celery_check as celery_check_methods
from app.db.methods import check as check_methods
from app.db.methods import file as file_methods
from app.db.types.Check import Check
from app.root_logger import get_root_logger
from app.routes.utils import check_access_token
from app.server_consts import ALLOWED_EXTENSIONS, UPLOAD_FOLDER
from app.tasks import convert_check_file_to_pdf, create_task
from app.utils import check_file, get_file_len
from app.work_profiles import WORK_PROFILES
from app.work_versions import owned_parent, reserve_version

tasks = Blueprint('tasks', __name__, template_folder='templates', static_folder='static')
logger = get_root_logger('web')


@tasks.route("/", methods=["POST"])
@login_required
def run_task():
    file = request.files.get("file")
    pdf_file = request.files.get("pdf_file")
    file_type = request.form.get('file_type', 'pres')
    selected_kind = request.form.get('report_type')
    check_type = dict(current_user.file_type)
    criteria = current_user.criteria
    if selected_kind:
        if selected_kind not in WORK_PROFILES:
            abort(400, 'Неизвестный вид работы.')
        check_type = {'type': 'report', 'report_type': selected_kind}
        criteria = WORK_PROFILES[selected_kind][1]
    parent_id = request.form.get('previous_check_id')
    parent = owned_parent(parent_id, current_user.username) if parent_id else None
    if parent:
        check_type, criteria = parent['file_type'], parent['criteria']
    # Old built-in report packs could be attached to a laboratory account/version.
    managed = {'BaseReportCriterionPack', *(info[1] for info in WORK_PROFILES.values())}
    if check_type.get('type') == 'report' and criteria in managed:
        criteria = WORK_PROFILES[check_type['report_type']][1]
    if not file or not file.filename or '.' not in file.filename:
        abort(400, 'Выберите файл работы.')
    filename, extension = file.filename.rsplit('.', 1)
    file_ext_type = check_type['type']

    if not file:
        logger.critical("request doesn't include file")
        return "request doesn't include file"
    if get_file_len(file) * 2 + file_methods.get_storage() > current_app.config['MAX_SYSTEM_STORAGE']:
        logger.critical('Storage overload has occured')
        return 'storage_overload'
    file_check_response = check_file(file, extension, ALLOWED_EXTENSIONS[file_ext_type], check_mime=True)
    if file_check_response != "":
        logger.info('Пользователь загрузил файл с ошибочным расширением: ' + file_check_response)
        return file_check_response

    if pdf_file:
        pdf_file_check_response = check_file(pdf_file, pdf_file.filename.rsplit('.', 1)[1], "pdf", check_mime=True)
        if pdf_file_check_response != "":
            logger.info('Пользователь загрузил файл с ошибочным расширением: pdf_' + pdf_file_check_response)
            return "pdf_" + pdf_file_check_response

        logger.info(
            f"Запуск обработки файла {file.filename} пользователя {current_user.username}"
            f" с критериями {current_user.criteria}"
        )

    # save to file on disk for future checking
    file_id = ObjectId()
    filepath = join(UPLOAD_FOLDER, f"{file_id}.{extension}")
    file.save(filepath)
    # add file and file's info to db
    file_id = file_methods.add_file_info_and_content(current_user.username, filepath, file_type, file_id)
    # use pdf from response or convert to pdf and save on disk and db
    need_convert_pdf = False
    if current_user.two_files and pdf_file:
        if get_file_len(pdf_file) * 2 + file_methods.get_storage() > current_app.config['MAX_SYSTEM_STORAGE']:
            logger.critical('Storage overload has occured')
            return 'storage_overload'
        logger.info(
            f"Запуск обработки файла {pdf_file.filename} пользователя {current_user.username}"
            f" с критериями {current_user.criteria}"
        )
        filenamepdf, extension = pdf_file.filename.rsplit('.', 1)
        filepathpdf = join(UPLOAD_FOLDER, f"{file_id}.{extension}")
        pdf_file.save(filepathpdf)
        converted_id = file_methods.add_file_to_db(filenamepdf, filepathpdf)
    else:
        logger.info(f"Конвертация файла '{file.filename}' в pdf будет запущена в порядке очереди.")
        converted_id = str(ObjectId())
        need_convert_pdf = True

    lineage = reserve_version(parent, file_id, current_user.username)
    check = Check(
        {
            **lineage,
            '_id': file_id,
            'conv_pdf_fs_id': converted_id,
            'user': current_user.username,
            'lms_user_id': current_user.lms_user_id,
            'enabled_checks': criteria,
            'criteria': criteria,
            'file_type': check_type,
            'group_id': parent.get('group_id') if parent else current_user.group_id,
            'filename': file.filename,
            'score': -1,  # score=-1 -> checking in progress
            'is_ended': False,
            'is_failed': False,
            'params_for_passback': current_user.params_for_passback,
        }
    )

    check_methods.add_check(file_id, check)  # add check for parsed_file to db
    if parent:
        from app.db.methods.client import get_db

        assignment = get_db().review_assignments.find_one({'check_id': parent['_id']})
        if assignment:
            get_db().review_assignments.update_one(
                {'check_id': file_id}, {'$setOnInsert': {'reviewers': assignment.get('reviewers', [])}}, upsert=True
            )

    if need_convert_pdf:
        task_chain = chain(convert_check_file_to_pdf.s(check.pack(to_str=True), filepath), create_task.s())
    else:
        task_chain = chain(create_task.s(check.pack(to_str=True)))

    task = task_chain.apply_async()
    celery_check_methods.add_celery_task(task.id, file_id)  # mapping celery_task to check (check_id = file_id)
    return {'task_id': task.id, 'check_id': str(file_id)}


@tasks.route("/md", methods=["POST"])
def run_md_task_by_api():
    if not check_access_token(request.form.get('access_token', None)):
        return "No valid access token", 401

    file = request.files.get('file')
    criteria = request.form.get('criteria', None)
    full_response = request.form.get('full_response', None)

    # hardcoded
    file_type = {'type': 'report', 'report_type': 'VKR'}
    file_ext_type = file_type['type']

    filename, extension = file.filename.rsplit('.', 1)

    if not file:
        logger.critical("request doesn't include file")
        return "request doesn't include file"
    if get_file_len(file) * 2 + file_methods.get_storage() > current_app.config['MAX_SYSTEM_STORAGE']:
        logger.critical('Storage overload has occured')
        return 'storage_overload'
    file_check_response = check_file(file, extension, ALLOWED_EXTENSIONS[file_ext_type], check_mime=True)
    if file_check_response != "":
        logger.info('По API загружен файл с ошибочным расширением: ' + file_check_response)
        return file_check_response

    logger.info(f"Запуск обработки файла {file.filename} по API с критериями {criteria}")

    # save to file on disk for future checking
    file_id = ObjectId()
    filepath = join(UPLOAD_FOLDER, f"{file_id}.{extension}")
    file.save(filepath)
    # add file and file's info to db
    file_id = file_methods.add_file_info_and_content("api_access_token", filepath, file_type, file_id)
    # convert to pdf and save on disk and db
    logger.info(f"Конвертация файла '{file.filename}' в pdf будет запущена в порядке очереди.")
    converted_id = str(ObjectId())

    check = Check(
        {
            '_id': file_id,
            'conv_pdf_fs_id': converted_id,
            'user': 'api_access_token',
            'lms_user_id': None,
            'enabled_checks': criteria,
            'criteria': criteria,
            'file_type': file_type,
            'filename': file.filename,
            'score': -1,  # score=-1 -> checking in progress
            'is_ended': False,
            'is_failed': False,
            'params_for_passback': None,
        }
    )
    check_methods.add_check(file_id, check)  # add check for parsed_file to db

    task_chain = chain(convert_check_file_to_pdf.s(check.pack(to_str=True), filepath), create_task.s())
    task = task_chain.apply_async()
    celery_check_methods.add_celery_task(task.id, file_id)  # mapping celery_task to check (check_id = file_id)

    if full_response:
        return {'task_id': task.id, 'check_id': str(file_id)}
    else:
        return str(file_id)


@tasks.route("/<task_id>", methods=["GET"])
@login_required
def get_status(task_id):
    task_result = AsyncResult(task_id)
    result = {
        "task_id": task_id,
        "task_status": task_result.status,
        "task_result": task_result.result,
    }
    return jsonify(result), 200
