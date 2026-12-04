"""Отметки об уже показанных реакциях на достижения."""

from __future__ import annotations

from django.conf import settings
from django.contrib.auth.models import AbstractBaseUser
from django.db import models

from detections.models import DiaryEntry


class AchievementNotice(models.Model):
    owner: models.ForeignKey[AbstractBaseUser, AbstractBaseUser] = (
        models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    )
    snack: models.ForeignKey[DiaryEntry | None, DiaryEntry | None] = (
        models.ForeignKey(DiaryEntry, null=True, on_delete=models.SET_NULL)
    )
    reaction: models.CharField[str, str] = models.CharField(max_length=150)
    key: models.CharField[str, str] = models.CharField(max_length=40)

    def __str__(self) -> str:
        return self.key

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("owner", "key"), name="stats_notice_owner_key"
            )
        ]
