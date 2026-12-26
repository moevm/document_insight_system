from .base_criterion_pack import BaseCriterionPack

BASE_PRES_CRITERION = [
    ['template_name'],
    ['slides_number', {'slides_number': [10, 12], 'detect_additional': True}],
    ['slides_enum'],
    ['slides_headers'],
    ['find_slides', {'key_slide': 'Цель и задачи'}],
    ['find_slides', {'key_slide': 'Апробация'}],
    ['find_on_slide', {'key_slide': ['Актуальность', 'Актуальности', 'Актуальностью']}],
    ['find_slides', {'key_slide': 'Заключение'}],
    ['slide_every_task', {'min_percent': 70}],
    ['conclusion_actual', {'min_percent': 70}],
    ['pres_right_words'],
    ['pres_image_share'],
    ['future_dev'],
    ['pres_banned_words_check'],
    ['pres_empty_slide'],
    ['theme_in_pres_check'],
    ['verify_git_link'],
    ["slide_headers_duplication_check"],
    ['pres_image_capture'],
    ['task_tracker'],
    ['overview_in_tasks'],
    ['pres_abbreviations_check'],
    ['pres_aspect_ratio_check'],
    ['pres_was_were_check'],
]
DEFAULT_TYPE = 'pres'
REPORT_TYPES = ('LR', 'VKR', 'COURSE')
DEFAULT_REPORT_TYPE_INFO = {'type': 'report', 'report_type': REPORT_TYPES[1]}
DEFAULT_PRES_TYPE_INFO = {'type': 'pres'}
DEFAULT_TYPE_INFO = DEFAULT_PRES_TYPE_INFO

BASE_PACKS = {
    'pres': BaseCriterionPack(
        BASE_PRES_CRITERION, DEFAULT_PRES_TYPE_INFO, min_score=1.0, name="BasePresentationCriterionPack"
    ),
}

VKR_CRITERIA = [
    ['simple_check'],
    ['moevm_work_title_check'],
    ['leti_vkr_format_check'],
    ['title_pages_single_page'],
    ['appendix_reference_check'],
    ['moevm_vkr_sections_check'],
    ['moevm_headings_check'],
    ['literature_references', {'headers_map': 'VKR_HEADERS'}],
    ['image_references'],
    ['table_references'],
]
LAB_CRITERIA = [
    ['simple_check'],
    ['moevm_work_title_check'],
    ['moevm_format_check'],
    ['moevm_sections_check'],
    ['moevm_headings_check'],
]
PROFILE_REVISION = 'moevm-2026-11-18.7'
BASE_REPORT_CRITERION = VKR_CRITERIA
BASE_PACKS['report'] = BaseCriterionPack(
    VKR_CRITERIA, DEFAULT_REPORT_TYPE_INFO, name='BaseReportCriterionPack', revision=PROFILE_REVISION
)
MOEVM_PACKS = {
    'VKR': BaseCriterionPack(
        VKR_CRITERIA, {'type': 'report', 'report_type': 'VKR'}, name='MoevmVkrCriterionPack', revision=PROFILE_REVISION
    ),
    'LR': BaseCriterionPack(
        LAB_CRITERIA,
        {'type': 'report', 'report_type': 'LR'},
        name='MoevmLaboratoryCriterionPack',
        revision=PROFILE_REVISION,
    ),
    'COURSE': BaseCriterionPack(
        [['simple_check'], ['moevm_format_check'], ['moevm_sections_check']],
        {'type': 'report', 'report_type': 'COURSE'},
        name='MoevmCourseCriterionPack',
    ),
}
