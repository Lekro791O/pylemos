"""Личные записи фруктового дневника."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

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


class MassSource(models.TextChoices):
    MANUAL = "manual", "ручной ввод"
    MODEL = "model", "оценка модели"
    LEGACY = "legacy", "архивная масса"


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

    def in_local_days(
        self,
        start: date | None,
        end: date | None,
    ) -> "DiaryEntryQuerySet":
        field = self.model._meta.get_field("recorded_at").name
        zone = timezone.get_default_timezone()
        bounds = {}
        if start is not None:
            bounds[f"{field}__gte"] = datetime.combine(start, time.min, zone)
        if end is not None and end < date.max:
            bounds[f"{field}__lt"] = datetime.combine(
                end + timedelta(days=1), time.min, zone
            )
        return self.filter(**bounds)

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
    thumbnail = models.ImageField(upload_to="snacks/thumbnails/", blank=True)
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
    mass_source: models.CharField[str, str] = models.CharField(
        max_length=6, choices=MassSource, default="", blank=True
    )
    fruit_mass_sources: models.JSONField[dict[str, str], dict[str, str]] = (
        models.JSONField(default=dict, blank=True)
    )
    manual_mass_enabled: models.BooleanField[bool | None, bool | None] = (
        models.BooleanField(null=True, default=None)
    )
    reference_nutrition: models.JSONField[dict[str, Any], dict[str, Any]] = (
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
        indexes = [
            models.Index(
                fields=["owner", "recorded_at"], name="diary_owner_date_idx"
            )
        ]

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
    def overall_mass_source(self) -> str:
        if self.mass_grams is None:
            return ""
        if self.mass_source:
            return self.mass_source
        if self.analysis_result:
            return MassSource.MODEL if self.fruit_masses else MassSource.MANUAL
        return MassSource.LEGACY

    @property
    def mass_source_label(self) -> str:
        source = self.overall_mass_source
        return str(MassSource(source).label) if source else ""

    def source_for_fruit(self, fruit: str) -> str:
        if fruit in self.fruit_mass_sources:
            return self.fruit_mass_sources[fruit]
        if fruit in self.fruit_masses:
            return (
                MassSource.MODEL if self.analysis_result else MassSource.LEGACY
            )
        return self.overall_mass_source if len(self.fruits) == 1 else ""

    @property
    def nutrition(self) -> NutritionSummary:
        reference_mode = self.nutrition_mode == NutritionMode.REFERENCE
        summary = summarize_nutrition(
            self.fruits,
            self.mass_grams,
            self.fruit_masses,
            partially_weighed_fruits=self.partially_weighed_fruits,
            mass_sources={
                fruit: self.source_for_fruit(fruit) for fruit in self.fruits
            },
            mass_labels={key: str(label) for key, label in MassSource.choices},
            snapshot=self.reference_nutrition or None,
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


class AnalysisDraft(models.Model):
    """Временный серверный снимок анализа и последней проверенной массы."""

    id: models.UUIDField[UUID, UUID] = models.UUIDField(
        primary_key=True, default=uuid4, editable=False
    )
    scope: models.CharField[str, str] = models.CharField(max_length=80)
    expires_at: models.DateTimeField[datetime, datetime] = (
        models.DateTimeField(db_index=True)
    )
    filename: models.CharField[str, str] = models.CharField(max_length=255)
    photo = models.ImageField(upload_to="drafts/photos/")
    annotation = models.ImageField(upload_to="drafts/annotations/")
    result: models.JSONField[dict[str, Any], dict[str, Any]] = (
        models.JSONField()
    )
    masses: models.JSONField[dict[str, str], dict[str, str]] = (
        models.JSONField(default=dict)
    )
    reference_nutrition: models.JSONField[dict[str, Any], dict[str, Any]] = (
        models.JSONField(default=dict, blank=True)
    )
    manual_mass_enabled: models.BooleanField[bool, bool] = (
        models.BooleanField()
    )
    nutrition_mode: models.CharField[str, str] = models.CharField(
        max_length=9, choices=NutritionMode
    )
    revision: models.UUIDField[UUID, UUID] = models.UUIDField(default=uuid4)
    consumed: models.BooleanField[bool, bool] = models.BooleanField(
        default=False
    )
    entry: models.OneToOneField[DiaryEntry | None, DiaryEntry | None] = (
        models.OneToOneField(DiaryEntry, null=True, on_delete=models.SET_NULL)
    )

    def __str__(self) -> str:
        return self.filename


class GuestAnalysisWindow(models.Model):
    """Счётчик гостевых загрузок с ограниченным сроком хранения."""

    key: models.CharField[str, str] = models.CharField(
        primary_key=True, max_length=64
    )
    expires_at: models.DateTimeField[datetime, datetime] = (
        models.DateTimeField(db_index=True)
    )
    count: models.PositiveIntegerField[int, int] = models.PositiveIntegerField(
        default=0
    )

    def __str__(self) -> str:
        return self.key
