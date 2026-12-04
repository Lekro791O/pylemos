"""Настройки, действующие для всего сайта."""

from __future__ import annotations

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from solo.models import SingletonModel

from pylemos.models import DEFAULT_CONFIDENCE_THRESHOLD


class NutritionMode(models.TextChoices):
    REFERENCE = "reference", "Справочный расчёт"
    MODEL = "model", "Расчёт моделью"


class SiteSettings(SingletonModel):
    manual_mass_enabled: models.BooleanField[bool, bool] = models.BooleanField(
        "Вводить массу вручную",
        default=True,
        help_text=(
            "Если выключено, сайт использует оценку модели при её наличии."
        ),
    )
    nutrition_mode: models.CharField[str, str] = models.CharField(
        "Способ получения КБЖУ",
        max_length=9,
        choices=NutritionMode,
        default=NutritionMode.REFERENCE,
        help_text=(
            "Применяется к новым записям. В режиме модели расчёт появится,"
            " когда подключённая модель сможет возвращать КБЖУ."
        ),
    )

    confidence_threshold: models.FloatField[float, float] = models.FloatField(
        "Порог уверенности детекции",
        default=DEFAULT_CONFIDENCE_THRESHOLD,
        validators=[MinValueValidator(0), MaxValueValidator(1)],
        help_text="От 0 до 1. Применяется при новых обработках фото.",
    )

    class Meta:
        verbose_name = "Настройки сайта"
        verbose_name_plural = "Настройки сайта"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(
                    confidence_threshold__gte=0, confidence_threshold__lte=1
                ),
                name="core_confidence_threshold_range",
            ),
            models.CheckConstraint(
                condition=models.Q(pk=1), name="core_site_settings_singleton"
            ),
        ]

    def __str__(self) -> str:
        return "Настройки сайта"
