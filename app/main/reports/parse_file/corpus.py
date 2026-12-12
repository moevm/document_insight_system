from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from zoneinfo import ZoneInfo

from bson import ObjectId

from main.parser import parse
from main.reports.parse_file import parse_file

from app.db.methods import check as check_methods
from app.db.methods import file as file_methods
from app.db.methods import parsed_text as parsed_text_methods
from app.db.types.Check import Check
from app.db.types.ParsedText import ParsedText
from app.root_logger import get_root_logger

logger = get_root_logger('parsed_text_corpus')

MODES = {'all', 'newer', 'since'}
DOCUMENT_TYPES = {'document', 'markdown', 'presentation', 'unknown'}
MOSCOW_TIMEZONE = ZoneInfo('Europe/Moscow')


def _make_parsed_text(check, original_path, pdf_path):
    document_id = parsed_text_methods.get_or_create_parsed_text_id(check.filename)
    parsed = parse(str(original_path), str(pdf_path) if pdf_path else '', check._id, document_id)
    if parsed is None:
        raise ValueError('Не удалось распарсить документ')

    document_type = parse_file.get_file_metadata(check.filename)
    if document_type == 'document':
        parsed.make_chapters(check.file_type['report_type'])
    chapters = parse_file.chapters_to_sections(parsed, document_type)
    parsed_text = ParsedText(
        filename=check.filename,
        document_type=document_type,
        source_check_id=check._id,
    )
    parsed_text.parsed_chapters = parse_file.attach_pages_and_images_to_sections(chapters, parsed, document_type)
    parsed_text_methods.save_parsed_text(check._id, parsed_text, document_id)


def _parse_since(since):
    if since is None:
        return None
    if isinstance(since, datetime):
        value = since
    else:
        value = datetime.fromisoformat(since)
    if value.tzinfo is None:
        value = value.replace(tzinfo=MOSCOW_TIMEZONE)
    return value.astimezone(timezone.utc)


def _make_check_id_range(since, until):
    check_id_range = {}
    if since is not None:
        since_bound = since.replace(microsecond=0)
        if since.microsecond:
            since_bound += timedelta(seconds=1)
        check_id_range['$gte'] = ObjectId.from_datetime(since_bound)
    if until is not None:
        until_bound = until.replace(microsecond=0) + timedelta(seconds=1)
        check_id_range['$lt'] = ObjectId.from_datetime(until_bound)
    return check_id_range or None


def _should_process(check, mode, since, until, source_check_ids):
    generation_time = check._id.generation_time
    if since is not None and generation_time < since:
        return False
    if until is not None and generation_time > until:
        return False
    if mode == 'all':
        return True
    if mode == 'since':
        return True
    source_check_id = source_check_ids.get(check.filename)
    if not source_check_id:
        return True
    try:
        return check._id > ObjectId(source_check_id)
    except Exception:
        return True


def build_parsed_text_corpus(mode='all', since=None, until=None, criteria=None, document_type=None):
    if mode not in MODES:
        raise ValueError(f'Неизвестный режим: {mode}. Допустимые режимы: {sorted(MODES)}')
    if mode == 'since' and since is None:
        raise ValueError('Для режима since укажите дату в параметре since')

    since = _parse_since(since)
    until = _parse_since(until)
    if since is not None and until is not None and since > until:
        raise ValueError('Дата since не может быть позже until')
    check_id_range = _make_check_id_range(since, until)
    if isinstance(document_type, str):
        document_type = {document_type}
    elif document_type is not None:
        document_type = set(document_type)
    if document_type is not None:
        unknown_types = document_type - DOCUMENT_TYPES
        if unknown_types:
            raise ValueError(f'Неизвестный тип документа: {sorted(unknown_types)}')

    source_check_ids = parsed_text_methods.get_source_check_ids()
    result = {'processed': 0, 'skipped': 0, 'failed': 0, 'errors': []}
    for check_data in check_methods.get_latest_checks_by_filename(
        criteria,
        check_id_range=check_id_range,
    ):
        check = Check(check_data)
        check_document_type = parse_file.get_file_metadata(check.filename)
        if document_type is not None and check_document_type not in document_type:
            result['skipped'] += 1
            continue
        if not _should_process(check, mode, since, until, source_check_ids):
            result['skipped'] += 1
            continue
        suffix = Path(check.filename).suffix
        if not suffix:
            result['failed'] += 1
            result['errors'].append({'filename': check.filename, 'error': 'У файла нет расширения'})
            continue

        try:
            with TemporaryDirectory(prefix='parsed-text-corpus-') as directory:
                original_path = Path(directory, f'{check._id}{suffix}')
                file_methods.write_file_from_db_file(check._id, original_path)
                pdf_path = None
                if check.conv_pdf_fs_id:
                    pdf_path = Path(directory, f'{check._id}.pdf')
                    file_methods.write_file_from_db_file(check.conv_pdf_fs_id, pdf_path)
                _make_parsed_text(check, original_path, pdf_path)
            result['processed'] += 1
        except Exception as error:
            logger.error('Не удалось добавить %s в корпус ParsedText', check.filename, exc_info=True)
            result['failed'] += 1
            result['errors'].append({'filename': check.filename, 'error': str(error)})
    return result
