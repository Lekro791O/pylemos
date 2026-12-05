"""Публичный контракт анализа фото для сайта и пакетного прогона."""

from collections import Counter
from dataclasses import dataclass
from os import getenv
from pathlib import Path
from typing import BinaryIO, Literal

from PIL import Image

DEFAULT_CONFIDENCE_THRESHOLD = 0.30


class ImageDecodeError(ValueError):
    """Файл не удалось декодировать как JPEG или PNG."""


@dataclass(frozen=True)
class Detection:
    """Класс, уверенность, рамка и необязательная масса съедобной части."""

    class_name: str
    confidence: float
    box_xyxy: tuple[float, float, float, float]
    mass_grams: float | None = None


@dataclass(frozen=True)
class ModelNutrition:
    """КБЖУ учтённой порции в ккал и граммах, масса порции в граммах.

    При частичном охвате модель может перечислить коды неучтённых классов.
    """

    coverage: Literal["complete", "partial"]
    energy_kcal: float
    protein_g: float
    fat_g: float
    carbohydrates_g: float
    accounted_mass_grams: float | None = None
    unaccounted_fruits: tuple[str, ...] = ()


@dataclass(frozen=True)
class AnalysisResult:
    """Состояние модели и детекции. Пустой результат возможен и при успехе."""

    status: Literal["unavailable", "ok"]
    detections: tuple[Detection, ...] = ()
    nutrition: ModelNutrition | None = None
    supported_classes: tuple[str, ...] = ()
    error: str | None = None
    confidence_threshold: float = DEFAULT_CONFIDENCE_THRESHOLD
    weights_version: str | None = None

    @property
    def counts(self) -> dict[str, int]:
        """Подсчитать объекты по классам из детекций."""
        return dict(Counter(item.class_name for item in self.detections))


def analyze_image(
    source: BinaryIO,
    *,
    confidence_threshold: float = DEFAULT_CONFIDENCE_THRESHOLD,
    weights: str | Path | None = None,
) -> AnalysisResult:
    """Принять открытый seekable-поток JPEG/PNG начиная с первого байта.

    Модель получает первый кадр как RGB, H×W×3, uint8 в диапазоне 0–255.
    Размер и ориентация соответствуют сохранённым пикселям без поворота
    по EXIF. Рамка (x_min, y_min, x_max, y_max) задана в пикселях исходного
    изображения от верхнего левого угла, с правой и нижней границей до
    W и H соответственно. Уверенность в [0, 1], класс — код датасета,
    оценка массы съедобной части в граммах или None.
    Если модель умеет считать КБЖУ, она возвращает ModelNutrition для
    проанализированной порции. Если оценки нет, поле nutrition равно None.
    Результат хранит применённый порог и SHA-256 загруженных весов.
    weights задаёт локальный файл; None читает PYLEMOS_MODEL_WEIGHTS,
    пустая строка отключает инференс.
    """
    if not 0 <= confidence_threshold <= 1:
        raise ValueError("Порог уверенности должен быть в диапазоне [0, 1].")
    try:
        with Image.open(source, formats=("JPEG", "PNG")) as image:
            rgb_image = image.convert("RGB")
    except (
        OSError,
        ValueError,
        SyntaxError,
        Image.DecompressionBombError,
    ) as error:
        raise ImageDecodeError(
            "Не удалось декодировать JPEG или PNG."
        ) from error
    with rgb_image:
        return _analyze_rgb(
            rgb_image,
            confidence_threshold,
            getenv("PYLEMOS_MODEL_WEIGHTS", "")
            if weights is None
            else weights,
        )


def _analyze_rgb(
    image: Image.Image, confidence_threshold: float, weights: str | Path
) -> AnalysisResult:
    """Точка подключения модели и ленивой загрузки весов."""
    from .yolo import analyze_rgb

    return analyze_rgb(image, confidence_threshold, weights)
