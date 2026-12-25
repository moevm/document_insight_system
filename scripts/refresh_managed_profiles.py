"""Recheck managed DOCX reports against current profiles without replacing PDFs or manual notes.

Read-only by default; --apply requires --backup pointing outside the project tree.
"""

import argparse
import tempfile
from pathlib import Path

from bson import ObjectId, json_util

from app.db.methods.client import get_db, get_fs
from app.db.types.Check import Check
from app.main.check_packs.base_criterion_pack import BaseCriterionPack
from app.main.check_packs.pack_config import MOEVM_PACKS, PROFILE_REVISION
from app.main.checker import check
from app.main.checks import AVAILABLE_CHECKS
from app.main.reports.docx_uploader.docx_uploader import DocxUploader

parser = argparse.ArgumentParser()
parser.add_argument('--apply', action='store_true')
parser.add_argument('--backup')
parser.add_argument('--ids', nargs='*')
args = parser.parse_args()
if args.apply and not args.backup:
    parser.error('--apply requires --backup')
db, fs = get_db(), get_fs()
managed = {'BaseReportCriterionPack', MOEVM_PACKS['VKR'].name, MOEVM_PACKS['LR'].name}
query = {
    'criteria_revision': {'$ne': PROFILE_REVISION},
    'criteria': {'$in': list(managed)},
    'file_type.report_type': {'$in': ['VKR', 'LR']},
    'is_ended': True,
    'is_failed': {'$ne': True},
    'filename': {'$regex': r'\.docx$', '$options': 'i'},
}
if args.ids:
    query['_id'] = {'$in': [ObjectId(identifier) for identifier in args.ids]}
rows = list(db.checks.find(query).sort('_id', 1))
if args.apply:
    Path(args.backup).write_text(json_util.dumps(rows), encoding='utf-8')
for row in rows:
    kind = row['file_type']['report_type']
    pack = MOEVM_PACKS[kind].to_json()
    expected_old = [r[0] for r in pack['raw_criterions']]
    old_rows = row.get('enabled_checks', [])
    if (
        row.get('criteria_revision')
        in ('moevm-2026-11-07.3', 'moevm-2026-11-07.4', 'moevm-2026-11-17.5', 'moevm-2026-11-18.6')
        and [r.get('id') for r in old_rows] == expected_old
    ):
        format_id = 'leti_vkr_format_check' if kind == 'VKR' else 'moevm_format_check'
        refresh_ids = (
            {'image_references', 'table_references'}
            if row.get('criteria_revision') == 'moevm-2026-11-18.6'
            else {'moevm_headings_check', 'literature_references', 'image_references', 'table_references'}
            if row.get('criteria_revision') == 'moevm-2026-11-17.5'
            else {format_id, 'moevm_headings_check', 'literature_references', 'image_references', 'table_references'}
        )
        with tempfile.TemporaryDirectory() as directory:
            source, pdf = Path(directory) / 'source.docx', Path(directory) / 'document.pdf'
            source.write_bytes(fs.open_download_stream(row['_id']).read())
            pdf.write_bytes(fs.open_download_stream(ObjectId(row['conv_pdf_fs_id'])).read())
            context = DocxUploader()
            context.upload(str(source), str(pdf))
            context.parse()
            updates = {
                identifier: AVAILABLE_CHECKS['report'][identifier](
                    dict(file=context, file_type=row['file_type'])
                ).check()
                for identifier in refresh_ids & set(expected_old)
            }
        result = Check(row)
        result.enabled_checks = [dict(c, **updates[c['id']]) if c['id'] in updates else c for c in old_rows]
        result.score = BaseCriterionPack.calc_score(result.enabled_checks)
        result.is_passed = BaseCriterionPack.correct(result.score, pack.get('min_score', 1.0))
        result.criteria_revision = PROFILE_REVISION
        if args.apply:
            fields = {k: getattr(result, k) for k in ('enabled_checks', 'score', 'is_passed', 'criteria_revision')}
            fields['criteria'] = pack['name']
            assert (
                db.checks.update_one({'_id': row['_id'], 'enabled_checks': old_rows}, {'$set': fields}).matched_count
                == 1
            )
        print(row['filename'], kind, 'affected criteria updated; other results retained', flush=True)
        continue
    with tempfile.TemporaryDirectory() as directory:
        source, pdf = Path(directory) / 'source.docx', Path(directory) / 'document.pdf'
        source.write_bytes(fs.open_download_stream(row['_id']).read())
        pdf.write_bytes(fs.open_download_stream(ObjectId(row['conv_pdf_fs_id'])).read())
        uploader = DocxUploader()
        uploader.upload(str(source), str(pdf))
        uploader.parse()
        result = check(uploader, Check(dict(row, criteria=pack['name'])), pack_obj=pack)
        assert not any(
            'Информация об ошибке для администратора:' in str(c.get('verdict')) for c in result.enabled_checks
        )
        old = row.get('enabled_checks', [])
        fields = {key: getattr(result, key) for key in ('enabled_checks', 'score', 'is_passed', 'criteria_revision')}
        fields['criteria'] = pack['name']
        if args.apply:
            saved = db.checks.update_one({'_id': row['_id'], 'enabled_checks': old}, {'$set': fields})
            assert saved.matched_count == 1, 'Report changed while being rechecked'
        print(
            row['filename'],
            kind,
            f'criteria={len(result.enabled_checks)}',
            'saved' if args.apply else 'read-only',
            flush=True,
        )
print(f'Processed {len(rows)} managed DOCX reports; PDF IDs, work history and manual comments retained.', flush=True)
