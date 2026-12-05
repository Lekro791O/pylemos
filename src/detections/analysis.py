"""Переход от проверенного веб-файла к общему интерфейсу инференса."""

from dataclasses import asdict, replace
from decimal import Decimal, ROUND_HALF_UP
from math import isfinite
from pathlib import Path
from typing import BinaryIO, cast

from django.core.files.uploadedfile import UploadedFile

from pylemos import models

from .fruits import FRUITS
from .nutrition import MAX_MASS, MIN_MASS


MODEL_UNAVAILABLE = "Распознавание пока недоступно"


def analyze_photo(
    photo: UploadedFile, confidence_threshold: float, weights: Path | str
) -> models.AnalysisResult:
    """Запустить анализ проверенного файла и оставить его готовым к записи."""
    photo.seek(0)
    try:
        result = models.analyze_image(
            cast(BinaryIO, photo.file),
            confidence_threshold=confidence_threshold,
            weights=weights,
        )
        return replace(
            result,
            confidence_threshold=confidence_threshold,
            detections=tuple(
                item
                for item in result.detections
                if result.status == "ok"
                and item.class_name in FRUITS
                and (
                    not result.supported_classes
                    or item.class_name in result.supported_classes
                )
                and confidence_threshold <= item.confidence <= 1
            ),
        )
    finally:
        photo.seek(0)


def annotate_photo(
    photo: UploadedFile, result: models.AnalysisResult
) -> bytes:
    """Использовать общую разметку и сохранить позицию потока для записи."""
    photo.seek(0)
    try:
        return models.annotate_image(cast(BinaryIO, photo.file), result)
    finally:
        photo.seek(0)


def detection_summary(result: models.AnalysisResult) -> dict[str, object]:
    """Подготовить общий список для предпросмотра и личной записи."""
    counts = result.counts
    return {
        "total": len(result.detections),
        "counts": [
            (label, counts.get(code, 0))
            for code, label in FRUITS.items()
            if code in result.supported_classes or code in counts
        ],
        "missing": [
            label
            for code, label in FRUITS.items()
            if result.supported_classes
            and code not in result.supported_classes
        ],
        "objects": [
            (FRUITS[item.class_name], round(item.confidence * 100))
            for item in result.detections
            if item.class_name in FRUITS
        ],
    }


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
