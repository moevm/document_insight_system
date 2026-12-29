from docx.enum.text import WD_ALIGN_PARAGRAPH

from .leti_vkr_format_check import LetiVkrFormatCheck


class MoevmReportFormatCheck(LetiVkrFormatCheck):
    id = 'moevm_format_check'
    label = 'Оформление отчёта по требованиям МОЭВМ'
    _description = 'Общие параметры оформления лабораторных и курсовых: поля, А4, шрифт, абзацы и подписи.'
    allowed_report_types = ('LR', 'COURSE')
    profile = 'Отчёты МОЭВМ: общие требования к оформлению'
    source_url = 'https://se.moevm.pro/doku.php/courses:reportrules'
    table_alignment = WD_ALIGN_PARAGRAPH.LEFT
