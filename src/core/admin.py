"""Страница общих настроек в Django admin."""

from django.contrib import admin
from solo.admin import SingletonModelAdmin

from .models import SiteSettings


@admin.register(SiteSettings)
class SiteSettingsAdmin(SingletonModelAdmin):
    fields = ("manual_mass_enabled", "nutrition_mode", "confidence_threshold")
