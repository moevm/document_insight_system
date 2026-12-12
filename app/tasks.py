import logging.config
import os
from configparser import ConfigParser
from os.path import dirname, exists, join

from celery import Celery
from celery.signals import worker_ready
from check_log_context import check_log_context, current_check_stage
from db.types.Check import Check
from main.checker import check
from main.parser import parse
from main.reports.parse_file import parse_file
from passback_grades import run_passback
from root_logger import get_root_logger

from app.db.methods import celery_check as celery_check_methods
from app.db.methods import check as check_methods
from app.db.methods import file as file_methods
from app.db.methods import parsed_text as parsed_text_methods
from app.db.types.ParsedText import ParsedText

config = ConfigParser()
config.read('app/config.ini')

TASK_RETRY_COUNTDOWN = 60  # default = 3 * 60
MAX_TASK_RETRIES = 3

log_conf = join(dirname(__file__), 'logging.conf')
if os.path.isfile(log_conf):
    logging.config.fileConfig(log_conf, disable_existing_loggers=False)

logger = get_root_logger('tasks')

FILES_FOLDER = '/usr/src/project/files'

celery = Celery(__name__)
celery.conf.broker_url = os.environ.get("CELERY_BROKER_URL", "redis://redis:6379")
celery.conf.result_backend = os.environ.get("CELERY_RESULT_BACKEND", "redis://redis:6379")

celery.conf.beat_schedule = {
    'passback-grades': {
        'task': 'passback-task',
        'schedule': config.getint('consts', 'PASSBACK_TIMER'),
    },
}
celery.conf.timezone = 'Europe/Moscow'  # todo: get from env


@worker_ready.connect
def at_start(sender, **k):

    from nltk import download

    download("stopwords")
    download("punkt")


@celery.task(name="create_task", queue="check-solution", bind=True)
def create_task(self, check_info):
    check_obj = Check(check_info)
    check_id = str(check_obj._id)
    # get check files filepath
    original_filepath = join(FILES_FOLDER, f"{check_id}.{check_obj.filename.rsplit('.', 1)[-1]}")
    pdf_filepath = join(FILES_FOLDER, f"{check_id}.pdf")
    with check_log_context(check_id):
        paths = (original_filepath, pdf_filepath)
        remove_uploaded_files = False
        try:
            current_check_stage.set("parse")
            logger.info("Пайплайн проверки: начало парсинга файла")
            document_id = parsed_text_methods.get_or_create_parsed_text_id(check_info['filename'])
            document_type = parse_file.get_file_metadata(check_info['filename'])
            parsed = parse(original_filepath, pdf_filepath, check_id, document_id)
            chapters = []
            if parsed is not None:
                if document_type == 'document':
                    parsed.make_chapters(check_obj.file_type['report_type'])
                chapters = parse_file.chapters_to_sections(parsed, document_type)
            current_check_stage.set("check")
            logger.info("Пайплайн проверки: парсинг завершён, запуск критериев")
            updated_check = check(parsed, check_obj)
            parsed_text = ParsedText(
                filename=check_info['filename'],
                document_type=document_type,
                source_check_id=check_obj._id,
            )
            parsed_text.parsed_chapters = parse_file.attach_pages_and_images_to_sections(
                chapters, parsed, document_type
            )
            parsed_text_methods.save_parsed_text(check_id, parsed_text, document_id)
            current_check_stage.set("persist")
            logger.info("Пайплайн проверки: критерии завершены, сохранение результата")
            updated_check.is_ended = True
            updated_check.is_failed = False
            check_methods.update_check(updated_check)  # save to db
            celery_check_methods.mark_celery_task_as_finished(self.request.id)
            remove_uploaded_files = True
            return updated_check.pack(to_str=True)
        except Exception as e:
            current_check_stage.set("error")
            if self.request.retries == MAX_TASK_RETRIES:
                logger.error(
                    "\tДостигнуто максимальное количество попыток перезапуска. Удаление задачи из очереди",
                    exc_info=True,
                )
                celery_check_methods.mark_celery_task_as_finished(self.request.id)
                updated_check = Check(check_info)
                updated_check.is_failed = True
                updated_check.is_ended = True
                check_methods.update_check(updated_check)  # save to db
                remove_uploaded_files = True
                return 'Not OK, error: {}'.format(e)
            logger.error(f"\tПри обработке произошла ошибка: {e}. Попытка повторного запуска", exc_info=True)
            self.retry(countdown=TASK_RETRY_COUNTDOWN)  # Retry the task, adding it to the back of the queue.
        finally:
            if remove_uploaded_files:
                remove_files(paths)


@celery.task(name="convert_to_pdf", queue="convert-pdf", bind=True, retry_kwargs={'max_retries': 3})
def convert_check_file_to_pdf(self, check_obj, filepath, rewrite=False):
    try:
        filename = check_obj['filename']
        pdf_id = check_obj['conv_pdf_fs_id']
        file_methods.write_pdf(filename, filepath, pdf_id, rewrite=rewrite)
        return check_obj
    except Exception as e:
        logger.error(
            f"При конвертации файла произошла ошибка: {e}. Следующая попытка через {TASK_RETRY_COUNTDOWN}",
            exc_info=True,
        )
        raise self.retry(countdown=TASK_RETRY_COUNTDOWN) from e


@celery.task(name="passback-task", queue='passback-grade')
def passback_task():
    return run_passback()


def remove_files(filepaths):
    for filepath in filepaths:
        if exists(filepath):
            os.remove(filepath)
