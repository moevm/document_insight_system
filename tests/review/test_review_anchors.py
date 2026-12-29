import unittest

try:
    import fitz
except ImportError:
    fitz = None

try:
    from review_module.anchors import locate_fragments
except ImportError:
    from services.review.review_module.anchors import locate_fragments


@unittest.skipIf(fitz is None, 'PyMuPDF is available in the review Docker image')
class ReviewAnchorTests(unittest.TestCase):
    def row(self, text, **overrides):
        return dict(dict(id='issue', source='auto', message=f'фрагмент "{text}"', pages=[]), **overrides)

    def test_unique_fragment_has_normalized_coordinates_on_correct_page(self):
        with fitz.open() as document:
            document.new_page()
            page = document.new_page()
            page.insert_text((70, 140), 'Unique incorrect passage', fontsize=13)
            result = locate_fragments(document, [self.row('Unique incorrect passage')])['issue']
            self.assertEqual(result['page'], 2)
            self.assertTrue(all(0 <= v <= 1 for v in result['rect']))
            self.assertLess(result['rect'][0], result['rect'][2])
            self.assertLess(result['rect'][1], result['rect'][3])

    def test_repeated_fragment_requires_an_unambiguous_location(self):
        with fitz.open() as document:
            for _ in range(2):
                document.new_page().insert_text((70, 140), 'Repeated passage in report')
            self.assertEqual(locate_fragments(document, [self.row('Repeated passage')]), {})
            found = locate_fragments(document, [self.row('Repeated passage', pages=[2])])
            self.assertEqual(found['issue']['page'], 2)
            document[1].insert_text((70, 180), 'Repeated passage in report')
            self.assertEqual(locate_fragments(document, [self.row('Repeated passage', pages=[2])]), {})

    def test_unique_wrapped_quote_is_one_anchor_but_repeated_quote_is_ambiguous(self):
        quote = 'A unique graduation thesis paragraph that wraps onto several lines in the PDF document.'
        with fitz.open() as document:
            page = document.new_page()
            page.insert_textbox(fitz.Rect(70, 100, 320, 250), quote, fontsize=14)
            result = locate_fragments(document, [self.row(quote)])
            self.assertEqual(result['issue']['page'], 1)
            rect = result['issue']['rect']
            self.assertGreater((rect[3] - rect[1]) * page.rect.height, 20)
            page.insert_textbox(fitz.Rect(70, 350, 320, 500), quote, fontsize=14)
            self.assertEqual(locate_fragments(document, [self.row(quote)]), {})

    def test_crop_rotation_and_missing_or_too_short_fragments(self):
        with fitz.open() as document:
            page = document.new_page()
            page.insert_text((100, 140), 'Rotated unique passage')
            page.set_cropbox(fitz.Rect(50, 50, 500, 700))
            page.set_rotation(90)
            result = locate_fragments(document, [self.row('Rotated unique passage')])['issue']
            self.assertTrue(all(0 <= v <= 1 for v in result['rect']))
            self.assertEqual(locate_fragments(document, [self.row('absent passage')]), {})
            self.assertEqual(locate_fragments(document, [self.row('short')]), {})

    def test_repeated_heading_exposes_candidates_without_guessing(self):
        with fitz.open() as document:
            for _ in range(3):
                document.new_page().insert_text((70, 140), 'Repeated heading')
            result = locate_fragments(document, [self.row('Repeated heading')], include_candidates=True)['issue']
            self.assertNotIn('page', result)
            self.assertEqual([p['page'] for p in result['candidate_locations']], [1, 2, 3])

    def test_explicit_quote_supports_short_headings_and_embedded_quotes(self):
        with fitz.open() as document:
            document.new_page().insert_text((70, 140), 'A "quoted" heading')
            row = self.row('A ', anchor_quote='A "quoted" heading')
            self.assertEqual(locate_fragments(document, [row])['issue']['page'], 1)


if __name__ == '__main__':
    unittest.main()
