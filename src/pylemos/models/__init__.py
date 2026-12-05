"""Модели, обучение, работа с весами и предсказания.

Агентам: фиксируй контракт входа и выхода рядом с моделью. Выбор
устройства и загрузку весов выполняй при вызове, чтобы импорт этого
пакета работал до настройки окружения для обучения и инференса.
"""

from .inference import (
    DEFAULT_CONFIDENCE_THRESHOLD,
    AnalysisResult,
    Detection,
    ImageDecodeError,
    ModelNutrition,
    analyze_image,
)
from .annotation import annotate_image

__all__ = (
    "AnalysisResult", "Detection", "ImageDecodeError", "ModelNutrition", "analyze_image",
    "annotate_image",
    "DEFAULT_CONFIDENCE_THRESHOLD",
)
