"""Подготовка уменьшенного изображения для карточки дневника."""

from io import BytesIO

from django.core.files.base import ContentFile, File
from PIL import Image, ImageOps

THUMBNAIL_SIZE = (480, 480)


def thumbnail(source: File) -> ContentFile:
    """Сохранить пропорции снимка и учитывать ориентацию исходника."""
    with Image.open(source, formats=("JPEG", "PNG")) as image:
        with ImageOps.exif_transpose(image) as oriented:
            oriented.thumbnail(THUMBNAIL_SIZE, Image.Resampling.LANCZOS)
            with oriented.convert("RGB") as pixels:
                output = BytesIO()
                pixels.save(output, "JPEG", quality=82)
    return ContentFile(output.getvalue())
