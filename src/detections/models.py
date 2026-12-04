"""Личные записи фруктового дневника."""

from __future__ import annotations

from datetime import date, datetime, time
from decimal import Decimal

from django.conf import settings
from django.contrib.auth.models import AbstractBaseUser
from django.db import models
from django.utils import timezone

from .fruits import fruit_icons


class DiaryEntryQuerySet(models.QuerySet["DiaryEntry"]):
    def for_owner(self, owner: AbstractBaseUser) -> "DiaryEntryQuerySet":
        """Ограничить выборку записями одного владельца."""
        owner_field = self.model._meta.get_field("owner").name
        return self.filter(**{owner_field: owner})


class DiaryEntry(models.Model):
    owner: models.ForeignKey[AbstractBaseUser, AbstractBaseUser] = (
        models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    )
    title: models.CharField[str, str] = models.CharField(max_length=150)
    recorded_at: models.DateTimeField[datetime, datetime] = (
        models.DateTimeField(default=timezone.now)
    )
    photo = models.ImageField(upload_to="snacks/", blank=True)
    fruits: models.JSONField[list[str], list[str]] = models.JSONField(
        default=list, blank=True
    )
    mass_grams: models.DecimalField[Decimal | None, Decimal | None] = (
        models.DecimalField(
            max_digits=7, decimal_places=1, null=True, blank=True
        )
    )

    objects = DiaryEntryQuerySet.as_manager()

    class Meta:
        ordering = ["-recorded_at", "-pk"]

    def __str__(self) -> str:
        return self.title

    @property
    def day(self) -> date:
        return timezone.localtime(self.recorded_at).date()

    @property
    def time(self) -> time:
        return timezone.localtime(self.recorded_at).time()

    @property
    def fruit_icons(self) -> list[dict[str, str]]:
        return fruit_icons(self.fruits)
