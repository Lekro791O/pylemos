"""Личные записи фруктового дневника."""

from __future__ import annotations

from datetime import date, datetime, time
from decimal import Decimal
from typing import Any

from django.conf import settings
from django.contrib.auth.models import AbstractBaseUser
from django.db import models
from django.db.models.functions import TruncDate
from django.utils import timezone

from core.models import NutritionMode

from .fruits import FRUITS, fruit_icons
from .nutrition import (
    MODEL_SOURCE,
    SOURCE_NAME,
    SOURCE_URL,
    NutritionSummary,
    summarize_model_nutrition,
    summarize_nutrition,
)


class CompositionSource(models.TextChoices):
    LEGACY = "legacy", "Ранее введённый"
    MODEL = "model", "Модель распознавания"
    UNAVAILABLE = "unavailable", "Распознавание недоступно"


class DiaryEntryQuerySet(models.QuerySet["DiaryEntry"]):
    def for_owner(self, owner: AbstractBaseUser) -> "DiaryEntryQuerySet":
        """Ограничить выборку записями одного владельца."""
        owner_field = self.model._meta.get_field("owner").name
        return self.filter(**{owner_field: owner})

    def with_local_day(self) -> "DiaryEntryQuerySet":
        recorded_field = self.model._meta.get_field("recorded_at").name
        return self.annotate(
            local_day=TruncDate(
                recorded_field, tzinfo=timezone.get_default_timezone()
            )
        )

    def confirmed(self) -> "DiaryEntryQuerySet":
        source = self.model._meta.get_field("composition_source").name
        analysis = self.model._meta.get_field("analysis_result").name
        return self.filter(
            **{
                source: CompositionSource.MODEL,
                f"{analysis}__status": "ok",
                f"{analysis}__confirmed_counts__has_any_keys": list(FRUITS),
            }
        )


class DiaryEntry(models.Model):
    owner: models.ForeignKey[AbstractBaseUser, AbstractBaseUser] = (
        models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    )
    title: models.CharField[str, str] = models.CharField(max_length=150)
    recorded_at: models.DateTimeField[datetime, datetime] = (
        models.DateTimeField(default=timezone.now)
    )
    photo = models.ImageField(upload_to="snacks/", blank=True)
    annotation = models.ImageField(upload_to="snacks/annotations/", blank=True)
    # Подтверждённые количества фиксируются вместе с порогом инференса.
    analysis_result: models.JSONField[dict[str, Any], dict[str, Any]] = (
        models.JSONField(default=dict, blank=True)
    )
    fruits: models.JSONField[list[str], list[str]] = models.JSONField(
        default=list, blank=True
    )
    mass_grams: models.DecimalField[Decimal | None, Decimal | None] = (
        models.DecimalField(
            max_digits=7, decimal_places=1, null=True, blank=True
        )
    )
    # Десятичные строки сохраняют точность граммов при записи в JSON.
    fruit_masses: models.JSONField[dict[str, str], dict[str, str]] = (
        models.JSONField(default=dict, blank=True)
    )
    partially_weighed_fruits: models.JSONField[list[str], list[str]] = (
        models.JSONField(default=list, blank=True)
    )
    composition_source: models.CharField[str, str] = models.CharField(
        max_length=12,
        choices=CompositionSource,
        default=CompositionSource.LEGACY,
    )
    nutrition_mode: models.CharField[str, str] = models.CharField(
        max_length=9,
        choices=NutritionMode,
        default=NutritionMode.REFERENCE,
    )
    nutrition_reference_source: models.CharField[str, str] = models.CharField(
        max_length=150, blank=True, default=SOURCE_NAME
    )
    model_nutrition: models.JSONField[dict[str, Any], dict[str, Any]] = (
        models.JSONField(default=dict, blank=True)
    )

    objects = DiaryEntryQuerySet.as_manager()

    class Meta:
        ordering = ["-recorded_at", "-pk"]

    def __str__(self) -> str:
        return self.title

    @property
    def day(self) -> date:
        local = timezone.localtime(
            self.recorded_at, timezone.get_default_timezone()
        )
        return local.date()

    @property
    def time(self) -> time:
        local = timezone.localtime(
            self.recorded_at, timezone.get_default_timezone()
        )
        return local.time()

    @property
    def fruit_icons(self) -> list[dict[str, str]]:
        return fruit_icons(self.fruits)

    @property
    def composition_label(self) -> str:
        if self.composition_source == CompositionSource.UNAVAILABLE:
            return "Распознавание пока недоступно"
        if self.composition_source == CompositionSource.MODEL:
            return (
                "Состав определён моделью"
                if self.fruits
                else "Фрукты не обнаружены"
            )
        return (
            "Архивный состав, введённый вручную"
            if self.fruits
            else "Состав неизвестен"
        )

    @property
    def nutrition(self) -> NutritionSummary:
        reference_mode = self.nutrition_mode == NutritionMode.REFERENCE
        summary = summarize_nutrition(
            self.fruits,
            self.mass_grams,
            self.fruit_masses,
            partially_weighed_fruits=self.partially_weighed_fruits,
            trusted=(
                reference_mode
                and self.composition_source == CompositionSource.MODEL
            ),
        )
        if reference_mode:
            return summary
        return summarize_model_nutrition(summary.fruits, self.model_nutrition)

    @property
    def nutrition_source(self) -> str:
        if self.nutrition_mode == NutritionMode.MODEL:
            return MODEL_SOURCE
        return self.nutrition_reference_source

    @property
    def nutrition_source_url(self) -> str | None:
        if self.nutrition_mode == NutritionMode.REFERENCE:
            return SOURCE_URL
        return None
