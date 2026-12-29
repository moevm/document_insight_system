import unittest

from services.review.review_module.rules import (
    merge_rows,
    plain_verdict,
    proposal_rows,
    review_fingerprint,
    short_issue,
    validate_note,
)


class ReviewServiceTests(unittest.TestCase):
    def check(self, **overrides):
        value = {
            'file_type': {'type': 'report'},
            'enabled_checks': [
                {
                    'id': 'style',
                    'name': 'Оформление',
                    'score': 0,
                    'verdict': [
                        'Исправьте шрифт, страницы <a href="/get_pdf/id#page=2">2</a>, '
                        '<a href="/get_pdf/id#page=4">4</a>'
                    ],
                },
                {'id': 'passed', 'score': 1, 'name': 'Пройденная проверка'},
            ],
        }
        return dict(value, **overrides)

    def test_extracts_only_real_page_links_and_plain_text(self):
        text, pages = plain_verdict(
            ['<b>Ошибка</b> <a href="/get_pdf/id#page=2">2</a>', '100 слов, <a href="https://example.org">8</a>']
        )
        self.assertEqual(pages, [2])
        self.assertNotIn('<b>', text)
        self.assertIn('Ошибка', text)

    def test_proposals_filter_passed_and_out_of_range_pages(self):
        rows = proposal_rows(self.check(), 'version', 3)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['pages'], [2])
        self.assertEqual(rows[0]['status'], 'suggested')

    def test_proposals_never_turn_checker_crashes_into_student_errors(self):
        check = self.check(
            enabled_checks=[
                {'id': 'broken', 'score': 0, 'verdict': ['Информация об ошибке для администратора: traceback']}
            ]
        )
        self.assertEqual(proposal_rows(check, 'v'), [])

    def test_failed_and_processing_documents_have_no_proposals(self):
        self.assertEqual(proposal_rows(self.check(is_failed=True), 'v'), [])
        self.assertEqual(proposal_rows(self.check(is_ended=False), 'v'), [])

    def test_id_changes_with_pdf_version_and_verdict_fingerprint(self):
        check = self.check()
        before = review_fingerprint(check)
        a = proposal_rows(check, 'one' + before)[0]['id']
        self.assertNotEqual(a, proposal_rows(check, 'two' + before)[0]['id'])
        check['enabled_checks'][0]['verdict'] = ['Другая ошибка']
        self.assertNotEqual(before, review_fingerprint(check))

    def test_student_sees_only_published_comments(self):
        proposals = proposal_rows(self.check(), 'v')
        self.assertEqual(merge_rows(proposals, [], False), [])
        saved = [dict(proposals[0], status='confirmed', comment='Исправьте шрифт', revision=1)]
        self.assertEqual(merge_rows(proposals, saved, False)[0]['comment'], 'Исправьте шрифт')
        saved[0]['status'] = 'dismissed'
        self.assertEqual(merge_rows(proposals, saved, False), [])
        saved[0]['status'] = 'deferred'
        self.assertEqual(merge_rows(proposals, saved, False), [])
        self.assertEqual(len(merge_rows(proposals, saved, True)), 1)

    def test_short_style_facts_and_individual_mismatches(self):
        message = (
            'Абзац "Основной текст", фрагмент "Ошибочный фрагмент": '
            'Размер шрифта, пт: ожидалось "14.0", фактически "13.0".'
        )
        title, summary = short_issue('Оформление', message)
        self.assertEqual(title, 'Размер шрифта')
        self.assertEqual(summary, 'Нужно: 14 пт. Сейчас: 13 пт.')
        check = self.check(
            enabled_checks=[
                dict(
                    id='style_check',
                    name='Оформление',
                    score=0,
                    verdict=[message + '<br>' + message.replace('13.0', '12.0')],
                )
            ]
        )
        rows = proposal_rows(check, 'v')
        self.assertEqual(len(rows), 2)
        self.assertNotEqual(rows[0]['id'], rows[1]['id'])
        self.assertIn('12 пт', rows[1]['summary'])
        self.assertNotIn('14', short_issue('Оформление', 'Проверьте шрифт')[1])

    def test_legacy_alignment_and_saved_automatic_comment_are_translated(self):
        message = 'Выравнивание: ожидалось "LEFT (0)", фактически "JUSTIFY (3)"'
        title, summary = short_issue('Оформление', message)
        self.assertEqual(summary, 'Нужно: по левому краю. Сейчас: по ширине.')
        check = self.check(enabled_checks=[dict(id='style_check', name='Оформление', score=0, verdict=[message])])
        rows = proposal_rows(check, 'v')
        stored = dict(
            rows[0],
            summary='Нужно: LEFT (0). Сейчас: JUSTIFY (3).',
            comment='Нужно: LEFT (0). Сейчас: JUSTIFY (3).',
            revision=1,
            status='confirmed',
        )
        result = merge_rows(rows, [stored], True)[0]
        self.assertEqual(result['comment'], summary)
        stored['comment'] = 'Оставьте термин LEFT в примере кода.'
        self.assertEqual(merge_rows(rows, [stored], True)[0]['comment'], stored['comment'])

    def test_structured_vkr_issues_preserve_instructions_and_individual_navigation(self):
        check = self.check(
            enabled_checks=[
                dict(
                    id='leti_vkr_format_check',
                    name='ВКР',
                    score=0,
                    verdict=['Общая информация'],
                    issues=[
                        dict(
                            title='Шрифт',
                            summary='Нужно: Times New Roman. Сейчас: Arial.',
                            message='Фрагмент "Unique incorrect font": установите Times New Roman.',
                        ),
                        dict(
                            title='Левое поле',
                            summary='Нужно: 3 см. Сейчас: 2 см.',
                            message='Раздел 1: исправьте левое поле.',
                        ),
                    ],
                )
            ]
        )
        rows = proposal_rows(check, 'v')
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]['title'], 'Шрифт')
        self.assertIn('Фрагмент "Unique incorrect font"', rows[0]['message'])
        self.assertEqual(rows[0]['status'], 'suggested')
        self.assertIsNone(rows[1]['page'])

    def test_deferred_status_is_persistable_without_publishing(self):
        row = validate_note(dict(comment='Проверить позже', status='deferred', page=1), 3)
        self.assertEqual(row['status'], 'deferred')

    def test_input_limits_reject_invalid_pages_coordinates_and_types(self):
        base = dict(comment='Пояснение', title='Замечание', page=1, rect=[0.1, 0.2, 0.5, 0.6])
        self.assertEqual(validate_note(base, 3)['page'], 1)
        for extra in (
            {'page': True},
            {'page': 4},
            {'rect': [0, 0, 2, 1]},
            {'rect': [0, 0, float('nan'), 1]},
            {'rect': [0.5, 0, 0.1, 1]},
            {'rect': [0, 0, 1, 1], 'page': None},
            {'severity': True},
            {'comment': ''},
            {'comment': 'x' * 6001},
            {'status': 'suggested'},
            {'category': 'invalid'},
        ):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                validate_note(dict(base, **extra), 3)


if __name__ == '__main__':
    unittest.main()
