from collections import defaultdict
from pathlib import Path
from shutil import copy2
from tempfile import TemporaryDirectory

from bson import ObjectId

from app.db.methods import corpus_document, shingle_index

from .config import (
    MAX_SOURCE_SIMILARITY_FOR_INDEXING_PERCENT,
    MIN_SHARED_SHINGLES,
    MIN_SHARED_SUPER_SHINGLES,
    MIN_SOURCE_SIMILARITY_PERCENT,
)
from .preprocess import normalize, tokenize
from .shingles import shingle_hashes, super_shingle_hashes

HASHERS = {
    'shingle': shingle_hashes,
    'super_shingle': super_shingle_hashes,
}
SUPPORTED_ALGORITHMS = frozenset(HASHERS)


def _percent(value, total):
    return round(100 * value / total) if total else 100


def _validate_algorithm(algorithm):
    if algorithm not in SUPPORTED_ALGORITHMS:
        raise ValueError(f'Неподдерживаемый алгоритм шинглов: {algorithm}')


def _hashes_for(text, algorithm):
    _validate_algorithm(algorithm)
    return HASHERS[algorithm](tokenize(text))


def compare_text(text, excluded_document_id=None, algorithm='shingle'):
    if excluded_document_id is not None and not isinstance(excluded_document_id, ObjectId):
        excluded_document_id = ObjectId(excluded_document_id)
    hashes = _hashes_for(text, algorithm)
    if not hashes:
        return {'originality': 100, 'sources': []}

    documents_by_hash = shingle_index.find_documents_by_hashes(hashes, algorithm)
    document_ids = {document_id for matched_ids in documents_by_hash.values() for document_id in matched_ids}
    corpus_documents = corpus_document.get_documents(document_ids)
    source_hashes = defaultdict(set)

    for shingle, matched_document_ids in documents_by_hash.items():
        for document_id in matched_document_ids:
            if document_id not in corpus_documents or document_id == excluded_document_id:
                continue
            source_hashes[document_id].add(shingle)

    source_matches = [
        {
            'document_id': document_id,
            'percent': _percent(len(matched_hashes), len(hashes)),
            'shared_shingles': len(matched_hashes),
        }
        for document_id, matched_hashes in source_hashes.items()
        if len(matched_hashes) >= (MIN_SHARED_SHINGLES if algorithm == 'shingle' else MIN_SHARED_SUPER_SHINGLES)
        and _percent(len(matched_hashes), len(hashes)) >= MIN_SOURCE_SIMILARITY_PERCENT
    ]
    check_ids = [
        corpus_documents[source['document_id']].get('check_id')
        for source in source_matches
        if corpus_documents[source['document_id']].get('check_id') is not None
    ]
    filenames_by_check_id = corpus_document.get_filenames_by_check_ids(check_ids)
    sources = [
        {
            **source,
            'check_id': corpus_documents[source['document_id']].get('check_id'),
            'filename': filenames_by_check_id.get(
                corpus_documents[source['document_id']].get('check_id'),
                str(source['document_id']),
            ),
        }
        for source in source_matches
    ]
    sources.sort(key=lambda source: (-source['percent'], source['filename']))
    borrowed_hashes = (
        set().union(*(source_hashes[source['document_id']] for source in sources)) if sources else set()
    )
    return {'originality': _percent(len(hashes) - len(borrowed_hashes), len(hashes)), 'sources': sources}


def index_text(document_id, text, check_id=None, algorithm='shingle'):
    document_id = ObjectId() if document_id is None else ObjectId(document_id)
    normalized_text = normalize(text)
    hashes = _hashes_for(normalized_text, algorithm)
    previous_document = corpus_document.get_document(document_id)
    if previous_document and previous_document.get('normalized_text') != normalized_text:
        shingle_index.remove_document(document_id)
        corpus_document.clear_indexed(document_id)
    corpus_document.save(document_id, normalized_text, check_id)
    shingle_index.index_document(document_id, hashes, algorithm)
    corpus_document.mark_indexed(document_id, algorithm)
    return len(hashes)


def delete_document(document_id):
    document_id = ObjectId(document_id)
    shingle_index.remove_document(document_id)
    corpus_document.delete_document(document_id)


def index_if_original(
    document_id,
    text,
    check_id=None,
    comparison=None,
    algorithm='shingle',
):
    comparison = comparison or compare_text(text, excluded_document_id=document_id, algorithm=algorithm)
    is_too_similar = any(
        source['percent'] > MAX_SOURCE_SIMILARITY_FOR_INDEXING_PERCENT for source in comparison['sources']
    )
    if is_too_similar:
        return {'indexed': False, 'comparison': comparison, 'shingles': 0}

    return {
        'indexed': True,
        'comparison': comparison,
        'shingles': index_text(document_id, text, check_id, algorithm),
    }


def index_corpus(documents, algorithm='shingle'):
    result = {'indexed': 0, 'skipped': 0, 'rejected': 0}
    for document in documents:
        try:
            text = document['text']
        except KeyError as error:
            raise ValueError(f'В документе корпуса отсутствует поле {error.args[0]!r}') from error
        document_id = document.get('document_id')
        check_id = document.get('check_id')

        if document_id is not None and corpus_document.is_indexed(document_id, algorithm):
            result['skipped'] += 1
            continue
        indexed_document = index_if_original(
            document_id,
            text,
            check_id,
            algorithm=algorithm,
        )
        if indexed_document['indexed']:
            result['indexed'] += 1
        else:
            result['rejected'] += 1
    return result


def index_parsed_text_corpus(algorithm='shingle'):
    from app.db.methods import parsed_text as parsed_text_methods

    documents = (
        {
            'document_id': parsed_text['_id'],
            'check_id': parsed_text.get('source_check_id'),
            'text': ' '.join(chapter.get('text', '') for chapter in parsed_text.get('parsed_chapters', [])),
        }
        for parsed_text in parsed_text_methods.get_parsed_texts()
    )
    return index_corpus(documents, algorithm)


def _extract_file_text(filepath):
    from app.main.reports.parse_file.parse_file import get_file_metadata

    document_type = get_file_metadata(filepath.name)
    if document_type == 'markdown':
        import markdown
        from lxml import html

        html_text = markdown.markdown(filepath.read_text(encoding='utf-8'), extensions=['tables', 'fenced_code'])
        return html.fragment_fromstring(html_text or '<p></p>', create_parent='div').text_content().strip()

    from app.main.parser import parse
    from app.main.reports.parse_file import parse_file

    parsed = parse(str(filepath), '', None, None)
    if parsed is None:
        raise ValueError(f'Не удалось распарсить файл {filepath.name}')
    if document_type == 'document':
        return ' '.join(paragraph.get('text', '') for paragraph in parsed.styled_paragraphs).strip()
    sections = parse_file.chapters_to_sections(parsed, document_type)
    return ' '.join(' '.join((section['header'], section['text'])) for section in sections).strip()


def index_directory(directory, algorithm='shingle', recursive=True):
    _validate_algorithm(algorithm)
    source_directory = Path(directory).expanduser().resolve(strict=True)
    if not source_directory.is_dir():
        raise NotADirectoryError(source_directory)

    from app.main.reports.parse_file.parse_file import get_file_metadata

    paths = source_directory.rglob('*') if recursive else source_directory.iterdir()
    files = [
        path
        for path in sorted(paths)
        if not path.is_symlink() and path.is_file() and get_file_metadata(path.name) != 'unknown'
    ]
    if not files:
        raise ValueError(f'В каталоге {source_directory} нет поддерживаемых документов')

    corpus = []
    for source_path in files:
        relative_path = source_path.relative_to(source_directory).as_posix()
        with TemporaryDirectory(prefix='plagiarism-corpus-') as temporary_directory:
            temporary_path = Path(temporary_directory, f'document{source_path.suffix.lower()}')
            copy2(source_path, temporary_path)
            text = _extract_file_text(temporary_path)
        if not text:
            raise ValueError(f'Не удалось извлечь текст из {relative_path}')
        corpus.append(text)

    for text in corpus:
        index_text(None, text, algorithm=algorithm)

    return {'indexed': len(corpus), 'algorithm': algorithm}
