"""Серверная проверка фото и разрешённых данных перекуса."""

from dataclasses import asdict
from decimal import Decimal
from typing import Any

from django import forms
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import UploadedFile
from PIL import Image, UnidentifiedImageError

from core.models import NutritionMode, SiteSettings
from pylemos.models import AnalysisResult

from .analysis import (
    estimate_masses,
    model_nutrition_data,
    recognized_fruits,
)
from .fruits import FRUITS
from .models import CompositionSource, DiaryEntry, MassSource
from .nutrition import MAX_MASS, MIN_MASS, SOURCE_NAME, snapshot_nutrition

MAX_PHOTO_BYTES = 10 * 1024 * 1024
MAX_PHOTO_PIXELS = 25_000_000
PHOTO_EXTENSIONS = {"JPEG": ".jpg", "PNG": ".png"}
FRUIT_MASS_LABELS = {
    "apple": "Яблоки, всего, г",
    "banana": "Бананы, всего, г",
    "pear": "Груши, всего, г",
    "orange": "Апельсины, всего, г",
}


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


class SnackForm(forms.Form):
    """Проверить порцию в зависимости от состава подтверждённых детекций."""

    def __init__(
        self,
        data: Any,
        *,
        result: AnalysisResult,
        site: SiteSettings,
    ) -> None:
        super().__init__(data)
        self.result = result
        self.site = site
        self.fruits = recognized_fruits(result)
        if not site.manual_mass_enabled:
            return
        if len(self.fruits) <= 1:
            self.fields["mass_grams"] = self.mass_field(
                "Общая масса съедобной части, г (необязательно)"
            )
        else:
            for fruit in self.fruits:
                self.fields[f"mass_{fruit}"] = self.mass_field(
                    FRUIT_MASS_LABELS[fruit]
                )

    @staticmethod
    def mass_field(label: str) -> forms.DecimalField:
        return forms.DecimalField(
            label=label,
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

    def clean(self) -> dict[str, Any]:
        cleaned = self.cleaned_data
        if self.site.manual_mass_enabled:
            submitted = {"mass_grams", *(f"mass_{fruit}" for fruit in FRUITS)}
            if any(
                self.data.get(name) for name in submitted - self.fields.keys()
            ):
                self.add_error(None, "Укажите массу по распознанным видам.")
            if sum(value for value in cleaned.values() if value) > MAX_MASS:
                self.add_error(None, "Масса должна быть не больше 5000 г.")
        return cleaned

    def build_entry(self) -> DiaryEntry:
        result, fruits = self.result, self.fruits
        if result.status != "ok":
            raise ValueError("Для записи требуется успешный анализ фото.")
        manual = self.site.manual_mass_enabled
        if manual:
            data = (
                self.cleaned_data if self.is_bound and self.is_valid() else {}
            )
            masses = {
                fruit: data[f"mass_{fruit}"]
                for fruit in fruits
                if data.get(f"mass_{fruit}") is not None
            }
            overall = data.get("mass_grams")
            partial_fruits: list[str] = []
        else:
            masses, partial_fruits = estimate_masses(result, fruits)
            overall = None
        if masses and len(masses) == len(fruits) and not partial_fruits:
            overall = sum(masses.values(), Decimal(0))
        source = MassSource.MANUAL if manual else MassSource.MODEL
        fruit_sources = dict.fromkeys(masses, source.value)
        if overall is not None and len(fruits) == 1:
            fruit_sources[fruits[0]] = source.value
        nutrition_mode = self.site.nutrition_mode
        snack = DiaryEntry(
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
            mass_source=source if overall is not None else "",
            fruit_masses={fruit: str(mass) for fruit, mass in masses.items()},
            fruit_mass_sources=fruit_sources,
            manual_mass_enabled=manual,
            partially_weighed_fruits=partial_fruits,
            nutrition_mode=nutrition_mode,
            nutrition_reference_source=(
                SOURCE_NAME
                if nutrition_mode == NutritionMode.REFERENCE
                else ""
            ),
            model_nutrition=model_nutrition_data(result),
        )
        if nutrition_mode == NutritionMode.REFERENCE:
            snack.reference_nutrition = snapshot_nutrition(snack.nutrition)
        return snack

    def valid_masses(self) -> dict[str, str]:
        if not self.is_valid():
            return {}
        return {
            name: str(value)
            for name, value in self.cleaned_data.items()
            if value is not None
        }
