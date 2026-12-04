"""Модели, обучение, работа с весами и предсказания.

Агентам: фиксируй контракт входа и выхода рядом с моделью. Выбор
устройства и загрузку весов выполняй при вызове, чтобы импорт этого
пакета работал до настройки окружения для обучения и инференса.
"""

from .inference import AnalysisResult, Detection, ModelNutrition, analyze_image

__all__ = ("AnalysisResult", "Detection", "ModelNutrition", "analyze_image")
