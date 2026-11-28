import re

from app.main.reports.section_patterns import APPENDIX_TITLE

from ...reports.docx_uploader.numbering import heading_text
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
        for run in par["runs"]:
            diff_lst = []
            run["style"].matches(template_style, diff_lst)
            diff_lst = list(
                map(lambda diff: f"Заголовок \"{par['text']}\", фрагмент \"{run['text']}\": {diff}.", diff_lst)
            )
            err.extend(diff_lst)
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
            text = heading_text(header)
            if self.file_type['report_type'] == 'LR':
                # LR accepts both "1 Title"/"1. Title" and "1.1"/"1.1.".
                # Normalize only for matching; keep source/PDF titles intact.
                text = re.sub(r'^(\s*\d+(?:\.\d+)*)\.(?=\s)', r'\1', text)
            marked_style = 0
            for key in self.docx_styles.keys():
                if marked_style:
                    break
                pre_headers = self.docx_styles[key]['headers']
                styles = self.docx_styles[key]['styles']
                for style_name in styles:
                    if header["style"].find(style_name) >= 0:
                        if pre_headers and (
                            ' '.join(text.split()).casefold()
                            not in [' '.join(title.split()).casefold() for title in pre_headers]
                            and APPENDIX_TITLE.lower() not in header["text"].lower()
                        ):
                            # если для стиля есть предопределенные заголовки (= структурные части ВКР) -> проверяем
                            # иначе идем дальше, т.к. может быть несколько стилей для одного вида заголовка
                            # (нумерованные и нет)
                            # TODO: исправить костыль, описанный выше
                            continue
                        marked_style = 1
                        if self.style_regex[key].match(text):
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
