from html import escape

from app.db.methods import parsed_text as parsed_text_methods
from app.plagiarism.service import SUPPORTED_ALGORITHMS, compare_text, delete_document, index_text

from ..base_check import BaseReportCriterion, answer

MIN_PAGES = 4


class AntiPlagiarismCheck(BaseReportCriterion):
    label = "Проверка на заимствования"
    _description = ''
    id = 'anti_plagiarism_check'

    def __init__(self, file_info, originality_threshold=70, algorithm='shingle'):
        super().__init__(file_info)
        if algorithm not in SUPPORTED_ALGORITHMS:
            raise ValueError(f'Неизвестный алгоритм поиска совпадений: {algorithm}')
        self.originality_threshold = originality_threshold
        self.algorithm = algorithm

    def _compare_link(self, source):
        source_check_id = source.get('check_id')
        if not source_check_id or not self.check_id:
            return 'сравнение временно недоступно'
        source_check_id = escape(str(source_check_id), quote=True)
        current_check_id = escape(str(self.check_id), quote=True)
        return (
            f'<a href="/document_diff/{source_check_id}/{current_check_id}" target="_blank" '
            f'data-source-document="{escape(str(source["document_id"]), quote=True)}">'
            'перейти к сравнению</a>'
        )

    def check(self, normalized_text):
        if self.file.page_counter() < MIN_PAGES:
            return answer(False, "В отчете недостаточно страниц. Нечего проверять.")
        document_id = parsed_text_methods.get_or_create_parsed_text_id(self.filename)
        index_text(document_id, normalized_text, self.check_id, algorithm=self.algorithm)
        result = compare_text(normalized_text, excluded_document_id=document_id, algorithm=self.algorithm)
        originality = result['originality']
        if originality < self.originality_threshold:
            delete_document(document_id)

        sources_result = ''
        if result['sources']:
            sources_result = 'Документ заимствуется из:<br><br>'
            for i, source in enumerate(result['sources'], start=1):
                sources_result += (
                    f"{i}. {escape(str(source['filename']))}. Совпадение {source['percent']}%<br>"
                    f"{self._compare_link(source)}<br><br>"
                )

        if originality >= self.originality_threshold:
            user_result_str = f"Уникальность текста {originality}%. Проверка пройдена."
            admin_result_str = user_result_str
            if sources_result:
                admin_result_str += f'<br>{sources_result}'
            return answer(True, user_result_str, admin_result_str)

        user_result_str = (
            f"Обнаружены заимствования в тексте отчета. Уникальность работы составляет {originality}%.<br>"
        )
        admin_result_str = user_result_str + sources_result
        return answer(False, user_result_str, admin_result_str)
