from app.db.methods.criteria_pack import get_criteria_pack

from .check_packs import BaseCriterionPack

mock_check_result = (
    [
        dict(
            id='simple_check',
            name="Проверка валидности файла при парсинге",
            score=0,
            verdict=[
                "При обработке загруженного исходного файла возникла ошибка.<br>Попробуйте пересохранить файл"
                "(например, с помощью другого редактора).<br>В случае, если ситуация не изменится - "
                "напишите письмо на почту support@moevm.pro"
            ],
        )
    ],
    0,
    False,
)


def check(parsed_file, check_obj, pack_obj=None, normalized_text=None):
    if not pack_obj:
        pack_obj = get_criteria_pack(check_obj.criteria)
    if parsed_file:
        # parsed_file is not None
        filename = check_obj.filename
        file_info = {
            'file': parsed_file,
            'filename': filename,
            'pdf_id': check_obj.conv_pdf_fs_id,
            'check_id': check_obj._id,
        }
        pack = BaseCriterionPack(**pack_obj)
        pack.init(file_info)
        criterion_args = {}
        if normalized_text is not None:
            criterion_args['anti_plagiarism_check'] = {
                'normalized_text': normalized_text,
            }
        result, score, is_passed = pack.check(criterion_args=criterion_args)
    else:
        result, score, is_passed = mock_check_result

    check_obj.enabled_checks = result
    check_obj.score = score
    check_obj.is_passed = is_passed
    if check_obj.params_for_passback:
        check_obj.is_passbacked = False

    return check_obj
