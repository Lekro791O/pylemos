"""Настройки, действующие для всего сайта."""

from __future__ import annotations

from typing import Any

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
            "Для новых обработок. Если выключено, используется оценка модели."
        ),
    )
    nutrition_mode: models.CharField[str, str] = models.CharField(
        "Способ получения КБЖУ",
        max_length=9,
        choices=NutritionMode,
        default=NutritionMode.REFERENCE,
        help_text=(
            "Применяется к новым обработкам. В режиме модели расчёт появится,"
            " когда подключённая модель сможет возвращать КБЖУ."
        ),
    )

    confidence_threshold: models.FloatField[float, float] = models.FloatField(
        "Порог уверенности детекции",
        default=DEFAULT_CONFIDENCE_THRESHOLD,
        validators=[MinValueValidator(0), MaxValueValidator(1)],
        help_text="От 0 до 1. Применяется при новых обработках фото.",
    )

    model_weights: models.CharField[str, str] = models.CharField(
        "Локальные веса модели",
        max_length=500,
        blank=True,
        default="",
        help_text="Для новых обработок. Файл в корне проекта или artifacts/.",
    )

    active_weights: models.JSONField[dict[str, Any], dict[str, Any]] = (
        models.JSONField(default=dict, blank=True, editable=False)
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
