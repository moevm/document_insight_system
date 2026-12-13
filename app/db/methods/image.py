import hashlib

from bson import ObjectId

from app.db.db_main import get_images_collection
from app.db.types.Image import Image

images_collection = get_images_collection()


def _as_object_ids(check_ids):
    if not isinstance(check_ids, (list, tuple, set)):
        raise TypeError('check_ids должен быть списком ObjectId')
    return [check_id if isinstance(check_id, ObjectId) else ObjectId(check_id) for check_id in check_ids]


def get_image(image_id):
    image = images_collection.find_one({'_id': image_id})
    return Image.from_document(image) if image is not None else None


def get_images_by_check_id(check_id):
    images = []
    check_object_ids = _as_object_ids(check_id)
    for image in images_collection.find({'check_ids': {'$in': check_object_ids}}):
        image_model = Image.from_document(image)
        image_model.active_check_id = str(check_object_ids[0]) if len(check_object_ids) == 1 else None
        images.append(image_model)
    return images


def calculate_image_checksum(image_data):
    return hashlib.sha256(image_data).hexdigest() if image_data else None


def is_checksum_in_db(checksum):
    return bool(checksum and images_collection.find_one({'checksum': checksum}))


def save_image_to_db(
    check_ids,
    image_data,
    caption,
    image_size,
    document_id=None,
    text=None,
    page=None,
    checksum=None,
    text_density=None,
    symbols_percentage=None,
):
    check_ids = _as_object_ids(check_ids)
    checksum = checksum or calculate_image_checksum(image_data)
    image_fields = {
        'document_id': str(document_id) if document_id is not None else '',
        'image_data': image_data,
        'caption': caption,
        'image_size': image_size,
        'text': text,
        'page': page,
        'checksum': checksum,
        'laplacian_score': None,
        'entropy_score': None,
        'text_density': text_density,
        'symbols_percentage': symbols_percentage,
    }
    if checksum:
        existing_image = images_collection.find_one({'checksum': checksum})
        if existing_image is not None:
            update_image_fields(existing_image['_id'], check_ids_to_add=check_ids, **image_fields)
            return existing_image['_id']

    image = Image(
        check_ids=check_ids,
        **image_fields,
    )
    return images_collection.insert_one(image.to_son()).inserted_id


def update_image_fields(image_id, check_ids_to_add=None, **fields):
    update = {}
    if fields:
        update['$set'] = fields
    if check_ids_to_add:
        update['$addToSet'] = {'check_ids': {'$each': _as_object_ids(check_ids_to_add)}}
    if not update:
        return False
    result = images_collection.update_one({'_id': image_id}, update)
    return bool(result.modified_count)
