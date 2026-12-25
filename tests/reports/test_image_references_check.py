from unittest.mock import MagicMock

from app.main.checks.report_checks.image_references import ImageReferences
from tests.util.report_file_utils import create_report_file_info


class TestImageReferencesCheck:
    def test_01_valid_references(self, reports_fixture_dir):
        file_info = create_report_file_info(reports_fixture_dir / "image_references" / "valid.md")
        checker = ImageReferences(file_info, image_style="вкр_подпись для рисунков")
        file_info['file'].pdf_file.pdf_file.get_page_images = MagicMock(return_value=[1])
        result = checker.check()
        assert result["score"] == 1.0

    def test_02_missing_references(self, reports_fixture_dir):
        file_info = create_report_file_info(reports_fixture_dir / "image_references" / "invalid.md")
        checker = ImageReferences(file_info, image_style="вкр_подпись для рисунков")
        file_info['file'].pdf_file.pdf_file.get_page_images = MagicMock(return_value=[1, 2])
        result = checker.check()
        assert result["score"] == 0.0
        assert "Нет ссылок на объекты" in result["verdict"][0]

    def test_03_non_existent_reference(self, reports_fixture_dir):
        file_info = create_report_file_info(reports_fixture_dir / "image_references" / "valid.md")
        file_info['file'].paragraphs = ["Reference to рис. 99.", "But no image."]
        file_info['file'].make_chapters = lambda t: [
            {
                "text": "Раздел",
                "child": [
                    {"style": "вкр_подпись для рисунков", "text": "Рисунок 1", "number": 1},
                    {"style": "body text", "text": "рис. 99."},
                ],
            }
        ]
        checker = ImageReferences(file_info, image_style="вкр_подпись для рисунков")
        result = checker.check()
        assert result["score"] == 0.0
        assert "Не найдены подписи для упоминаний: 99" in result["verdict"][0]
        assert any(
            issue['title'] == 'Не найдена подпись объекта' and 'Рисунок 99.' in issue['message']
            for issue in result['issues']
        )
