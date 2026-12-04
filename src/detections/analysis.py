"""Переход от проверенного веб-файла к общему интерфейсу инференса."""

from dataclasses import asdict
from decimal import Decimal, ROUND_HALF_UP
from math import isfinite
from typing import BinaryIO, cast

from django.core.files.uploadedfile import UploadedFile

from pylemos import models

from .fruits import FRUITS
from .nutrition import MAX_MASS, MIN_MASS


MODEL_UNAVAILABLE = "Распознавание пока недоступно"
MASS_UNAVAILABLE = "Масса не определена"


def analyze_photo(photo: UploadedFile) -> models.AnalysisResult:
    """Запустить анализ проверенного файла и оставить его готовым к записи."""
    photo.seek(0)
    try:
        return models.analyze_image(cast(BinaryIO, photo.file))
    finally:
        photo.seek(0)


def recognized_fruits(result: models.AnalysisResult) -> list[str]:
    if result.status != "ok":
        return []
    classes = {item.class_name for item in result.detections}
    return [fruit for fruit in FRUITS if fruit in classes]


def model_nutrition_data(result: models.AnalysisResult) -> dict[str, object]:
    """Сохранить только пригодную для показа оценку от модели."""
    data = result.nutrition
    if result.status != "ok" or data is None:
        return {}
    values = (
        data.energy_kcal,
        data.protein_g,
        data.fat_g,
        data.carbohydrates_g,
    )
    if any(not isfinite(value) or value < 0 for value in values):
        return {}
    mass = data.accounted_mass_grams
    if mass is not None and (not isfinite(mass) or not 0 < mass <= MAX_MASS):
        return {}
    return asdict(data)


def estimate_masses(
    result: models.AnalysisResult, fruits: list[str]
) -> tuple[dict[str, Decimal], list[str]]:
    """Вернуть известную массу по видам и виды с неполной оценкой."""
    if result.status != "ok":
        return {}, []
    estimates: dict[str, Decimal] = {}
    partial_fruits = []
    for fruit in fruits:
        masses = [
            Decimal(str(item.mass_grams))
            if item.mass_grams is not None
            else None
            for item in result.detections
            if item.class_name == fruit
        ]
        known = [
            mass
            for mass in masses
            if mass is not None
            and mass.is_finite()
            and MIN_MASS <= mass <= MAX_MASS
        ]
        total = sum(known, Decimal(0))
        if 0 < total <= MAX_MASS:
            estimates[fruit] = total.quantize(MIN_MASS, ROUND_HALF_UP)
            if len(known) < len(masses):
                partial_fruits.append(fruit)
    if sum(estimates.values(), Decimal(0)) > MAX_MASS:
        return {}, []
    return estimates, partial_fruits
