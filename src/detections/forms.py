"""Серверная проверка фото и разрешённых данных перекуса."""

from dataclasses import asdict
from decimal import Decimal
from typing import Any
from uuid import uuid4

from django import forms
from django.contrib.auth.models import AbstractBaseUser
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import UploadedFile
from django.db import transaction
from PIL import Image, UnidentifiedImageError

from core.models import NutritionMode
from pylemos.models import AnalysisResult
from stats.reactions import record_reactions

from .analysis import (
    annotate_photo,
    estimate_masses,
    model_nutrition_data,
    recognized_fruits,
)
from .fruits import FRUITS
from .models import CompositionSource, DiaryEntry
from .nutrition import MAX_MASS, MIN_MASS, SOURCE_NAME

MAX_PHOTO_BYTES = 10 * 1024 * 1024
MAX_PHOTO_PIXELS = 25_000_000
PHOTO_EXTENSIONS = {"JPEG": ".jpg", "PNG": ".png"}


class PhotoForm(forms.Form):
    photo = forms.FileField(
        allow_empty_file=True,
        error_messages={"required": "Выберите фотографию."},
    )

    def clean_photo(self) -> UploadedFile:
        photo: UploadedFile = self.cleaned_data["photo"]
        if not photo.size:
            raise ValidationError("Файл пуст. Выберите другую фотографию.")
        if photo.size > MAX_PHOTO_BYTES:
            raise ValidationError("Фото должно быть не больше 10 МБ.")
        try:
            with Image.open(photo, formats=list(PHOTO_EXTENSIONS)) as image:
                if image.width * image.height > MAX_PHOTO_PIXELS:
                    raise ValidationError("Фото должно быть не больше 25 Мп.")
                image.verify()
                self.photo_extension = PHOTO_EXTENSIONS[image.format or ""]
            photo.seek(0)
            with Image.open(photo, formats=list(PHOTO_EXTENSIONS)) as image:
                image.load()
        except UnidentifiedImageError as error:
            raise ValidationError(
                "Выберите исправный файл JPEG или PNG."
            ) from error
        except Image.DecompressionBombError as error:
            raise ValidationError(
                "Фото должно быть не больше 25 Мп."
            ) from error
        except (OSError, SyntaxError, ValueError) as error:
            raise ValidationError(
                "Фото повреждено. Выберите другой файл JPEG или PNG."
            ) from error
        finally:
            photo.seek(0)
        return photo


class SnackForm(PhotoForm):
    mass_grams = forms.DecimalField(
        label="Общая масса съедобной части, г (необязательно)",
        required=False,
        min_value=MIN_MASS,
        max_value=MAX_MASS,
        max_digits=5,
        decimal_places=1,
        widget=forms.NumberInput(attrs={"inputmode": "decimal"}),
        error_messages={
            "invalid": "Введите массу числом в граммах.",
            "min_value": "Масса должна быть не меньше 0,1 г.",
            "max_value": "Масса должна быть не больше 5000 г.",
            "max_digits": "Введите массу с точностью до 0,1 г.",
            "max_decimal_places": "Введите массу с точностью до 0,1 г.",
        },
    )

    def __init__(
        self, *args: Any, manual_mass: bool = True, **kwargs: Any
    ) -> None:
        super().__init__(*args, **kwargs)
        self.manual_mass = manual_mass
        if not manual_mass:
            self.fields.pop("mass_grams")

    def save(
        self,
        owner: AbstractBaseUser,
        result: AnalysisResult,
        *,
        nutrition_mode: str,
    ) -> DiaryEntry:
        """Сохранить проверенные данные и убрать фото при сбое записи."""
        if result.status != "ok":
            raise ValueError("Сохранение требует успешного анализа фото.")
        photo = self.cleaned_data["photo"]
        annotation = annotate_photo(photo, result)
        fruits = recognized_fruits(result)
        masses, partial_fruits = (
            ({}, []) if self.manual_mass else estimate_masses(result, fruits)
        )
        overall = self.cleaned_data.get("mass_grams")
        if masses and len(masses) == len(fruits) and not partial_fruits:
            overall = sum(masses.values(), Decimal(0))
        snack = DiaryEntry(
            owner=owner,
            title=", ".join(FRUITS[fruit] for fruit in fruits) or "Перекус",
            fruits=fruits,
            composition_source=CompositionSource.MODEL,
            analysis_result={
                "status": result.status,
                "confidence_threshold": result.confidence_threshold,
                "weights_version": result.weights_version,
                "confirmed_counts": result.counts,
                "detections": [asdict(item) for item in result.detections],
                "supported_classes": list(result.supported_classes),
            },
            mass_grams=overall,
            fruit_masses={fruit: str(mass) for fruit, mass in masses.items()},
            partially_weighed_fruits=partial_fruits,
            nutrition_mode=nutrition_mode,
            nutrition_reference_source=(
                SOURCE_NAME
                if nutrition_mode == NutritionMode.REFERENCE
                else ""
            ),
            model_nutrition=model_nutrition_data(result),
        )
        name = uuid4().hex
        try:
            snack.photo.save(
                f"{name}{self.photo_extension}", photo, save=False
            )
            snack.annotation.save(
                f"{name}.png", ContentFile(annotation), save=False
            )
            with transaction.atomic():
                snack.save()
                if fruits:
                    record_reactions(snack)
        except Exception:
            snack.photo.delete(save=False)
            snack.annotation.delete(save=False)
            raise
        return snack
