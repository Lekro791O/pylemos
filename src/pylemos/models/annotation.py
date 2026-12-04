"""Отрисовка рамок в пикселях исходного снимка."""

from io import BytesIO
from typing import BinaryIO

from PIL import Image, ImageDraw, ImageFont

from .inference import AnalysisResult


def annotate_image(source: BinaryIO, result: AnalysisResult) -> bytes:
    """Вернуть PNG исходного размера с рамками успешного анализа."""
    if result.status != "ok":
        raise ValueError("Для аннотации требуется успешный анализ.")
    with Image.open(source, formats=("JPEG", "PNG")) as original:
        with original.convert("RGB") as image, BytesIO() as output:
            draw = ImageDraw.Draw(image)
            font_size = max(10, round(max(image.size) / 26))
            font = ImageFont.load_default(size=font_size)
            stroke = max(1, round(font_size / 10))
            for item in result.detections:
                left, top, right, bottom = map(round, item.box_xyxy)
                draw.rectangle(
                    (left, top, right, bottom), outline="#ffd45c", width=stroke
                )
                label = f"{item.class_name} {item.confidence:.0%}"
                width = round(draw.textlength(label, font=font)) + 2 * stroke
                x = max(0, min(left, image.width - width))
                y = max(0, top - font_size - 2 * stroke)
                draw.rectangle(
                    (x, y, x + width, y + font_size + 2 * stroke),
                    fill="#161616",
                )
                draw.text(
                    (x + stroke, y + stroke),
                    label,
                    font=font,
                    fill="#fff3cd",
                    anchor="lt",
                )
            # Метаданные исходника (включая EXIF) не нужны для предпросмотра.
            image.info.clear()
            image.save(output, format="PNG")
            return output.getvalue()
