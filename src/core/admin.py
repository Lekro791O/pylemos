"""Страница общих настроек в Django admin."""

from typing import TYPE_CHECKING, Any

from django import forms
from django.contrib import admin
from django.utils.html import format_html_join
from django.utils.safestring import SafeString
from solo.admin import SingletonModelAdmin

from pylemos.models.weights import TARGET_CLASSES

from .models import SiteSettings
from .weights import available_weights, configured_weights, validate_weights


if TYPE_CHECKING:
    SettingsModelForm = forms.ModelForm[SiteSettings]
else:
    SettingsModelForm = forms.ModelForm


class SiteSettingsForm(SettingsModelForm):
    class Meta:
        model = SiteSettings
        fields = "__all__"

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        field = self.fields["model_weights"]
        choices = available_weights()
        selected = self.instance.model_weights
        if selected and selected not in choices:
            choices.append(selected)
        self.fields["model_weights"] = forms.ChoiceField(
            label=field.label,
            help_text=(
                "Новый файл проверяется при сохранении. Для повторной "
                "проверки текущего файла нажмите «Проверить и активировать»."
            ),
            required=False,
            choices=[
                ("", "По умолчанию или из PYLEMOS_MODEL_WEIGHTS"),
                *((path, path) for path in choices),
            ],
        )

    def clean(self) -> dict[str, Any]:
        super().clean()
        cleaned = self.cleaned_data
        if self.errors:
            return cleaned
        if "model_weights" not in self.data:
            cleaned["model_weights"] = self.instance.model_weights
        selection = cleaned["model_weights"]
        if (
            selection != self.instance.model_weights
            or "_activate_weights" in self.data
        ):
            try:
                self.instance.active_weights = validate_weights(
                    configured_weights(selection),
                    cleaned["confidence_threshold"],
                )
            except ValueError as error:
                self.add_error("model_weights", str(error))
        return cleaned


@admin.register(SiteSettings)
class SiteSettingsAdmin(SingletonModelAdmin):
    form = SiteSettingsForm
    change_form_template = "admin/core/sitesettings/change_form.html"
    fields = (
        "manual_mass_enabled",
        "nutrition_mode",
        "confidence_threshold",
        "model_weights",
        "weights_details",
    )
    readonly_fields = ("weights_details",)

    @admin.display(description="Активный файл весов")
    def weights_details(self, obj: SiteSettings | None) -> str | SafeString:
        metadata = obj.active_weights if obj else {}
        if not metadata:
            selection = configured_weights(obj.model_weights if obj else "")
            if selection:
                return f"{selection} · проверка активации ещё не выполнялась."
            return "Файл весов не выбран."
        classes = metadata["classes"]
        rows = [
            ("Файл", metadata["source"]),
            ("SHA-256", metadata["sha256"]),
            ("Задача", metadata["task"]),
            ("Целевые классы", ", ".join(classes)),
        ]
        missing = TARGET_CLASSES.difference(classes)
        if missing:
            rows.append(("Классы вне покрытия", ", ".join(sorted(missing))))
        return format_html_join("", "<div>{}: {}</div>", rows)
