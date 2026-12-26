import re
from copy import copy

from app.main.reports.section_patterns import APPENDIX_TITLE

from ...reports.docx_uploader.style import Style
from ..base_check import BaseReportCriterion, answer
from .style_check_settings import StyleCheckSettings


class ReportChapters(BaseReportCriterion):
    label = "Проверка оформления заголовков отчета"
    _description = '(Шрифты, отступы и т.д.)'
    id = 'header_check'

    def __init__(self, file_info, headers_map=None):
        super().__init__(file_info)
        self.headers = []
        self.config = headers_map or ('VKR_HEADERS' if self.file_type['report_type'] == 'VKR' else 'LR_HEADERS')
        config = StyleCheckSettings.CONFIGS.get(self.config)
        if not isinstance(config, dict):
            raise ValueError(f'Неизвестная карта заголовков: {self.config}')
        self.target_styles = [
            {"style": self.construct_style_from_description(elem['style'])} for elem in config.values()
        ]
        self.docx_styles = {}
        self.style_regex = {}
        self.presets = StyleCheckSettings.CONFIGS.get(self.config)
        level = 0
        for _, format_description in self.presets.items():
            self.docx_styles.update(
                {level: {'styles': format_description["docx_style"], 'headers': format_description['headers']}}
            )
            pattern = re.compile(format_description["regex"])
            self.style_regex.update({level: pattern})
            level += 1

    def late_init(self):
        self.headers = self.file.make_chapters()  # self.file_type['report_type'])

    @staticmethod
    def construct_style_from_description(style_dict):
        style = Style()
        style.__dict__.update(style_dict)
        return style

    @staticmethod
    def style_diff(par, template_style):
        err = []
        paragraph_errors = set()
        for run in par["runs"]:
            actual = copy(run['style'])
            # Numbered headings in the MOEVM template use a left paragraph indent.
            # Compare their first-line position, not only Word's relative firstLine.
            positioned = template_style.first_line_indent_cm is not None and template_style.first_line_indent_cm > 0
            if positioned:
                actual.first_line_indent_cm = round(
                    par.get('left_indent_cm', 0.0) + (actual.first_line_indent_cm or 0.0), 2
                )
                if abs(actual.first_line_indent_cm - template_style.first_line_indent_cm) <= 0.02:
                    actual.first_line_indent_cm = template_style.first_line_indent_cm
            diff_lst = []
            actual.matches(template_style, diff_lst)
            unique = []
            for diff in diff_lst:
                if diff.startswith(('Красная строка, см:', 'Выравнивание:', 'Межстрочный интервал:')):
                    if diff in paragraph_errors:
                        continue
                    paragraph_errors.add(diff)
                    if positioned:
                        diff = diff.replace('Красная строка, см:', 'Отступ заголовка, см:', 1)
                    unique.append(f'Заголовок "{par["text"]}": {diff}.')
                else:
                    unique.append(f'Заголовок "{par["text"]}", фрагмент "{run["text"]}": {diff}.')
            err.extend(unique)
        return err

    def check(self):
        if self.is_markdown:
            return answer(False, 'Проверка стилей заголовков применима к отчётам DOCX.')
        if not self.has_enough_pages():
            return answer(False, "В отчете недостаточно страниц. Нечего проверять.")
        self.late_init()
        result_str = ''
        if not len(self.headers):
            return answer(False, "Не найдено ни одного заголовка.<br><br>Проверьте корректность использования стилей.")
        for header in self.headers:
            marked_style = 0
            for key in self.docx_styles.keys():
                if marked_style:
                    break
                pre_headers = self.docx_styles[key]['headers']
                styles = self.docx_styles[key]['styles']
                for style_name in styles:
                    if header["style"].find(style_name) >= 0:
                        if pre_headers and (
                            header["text"] not in pre_headers and APPENDIX_TITLE.lower() not in header["text"].lower()
                        ):
                            # если для стиля есть предопределенные заголовки (= структурные части ВКР) -> проверяем
                            # иначе идем дальше, т.к. может быть несколько стилей для одного вида заголовка
                            # (нумерованные и нет)
                            # TODO: исправить костыль, описанный выше
                            continue
                        marked_style = 1
                        if self.style_regex[key].match(header["text"]):
                            err = self.style_diff(header["styled_text"], self.target_styles[key]["style"])
                            err = list(map(lambda msg: f'Стиль "{header["style"]}": ' + msg, err))
                            result_str += "<br>".join(err) + "<br>" if len(err) else ""
                        else:
                            err = f'Заголовок "{header["text"]}": '
                            err += f"текст заголовка не соответствует требуемому формату ({self.style_regex[key]})."
                            result_str += err + "<br>"
                        break
            if not marked_style:
                err = f"Заголовок \"{header['text']}\": "
                err += f'Стиль "{header["style"]}" не соответствует ни одному из стилей заголовков.'
                result_str += str(err) + "<br>"
        if not result_str:
            return answer(True, "Форматирование заголовков соответствует требованиям.")
        else:
            result_string = f'Найдены ошибки в оформлении заголовков:<br>{result_str}<br>'
            result_string += '''
                                    Попробуйте сделать следующее:
                                    <ul>
                                        <li>Убедитесь в соответствии стиля заголовка требованиям к отчету по ВКР;</li>
                                        <li>Убедитесь, что названия разделов и нумированные разделы оформлены по ГОСТу;</li>
                                        <li>Убедитесь, что красная строка не сделана с помощью пробелов или табуляции.</li>
                                    </ul>
                                    '''  # noqa: E501
            return answer(False, result_string)
