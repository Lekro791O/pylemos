"""Представления фруктового дневника и анализа фотографий."""

import re
from datetime import timedelta
from typing import cast

from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import AbstractBaseUser, User
from django.http import (
    FileResponse,
    Http404,
    HttpRequest,
    HttpResponse,
    HttpResponseBadRequest,
    JsonResponse,
)
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.translation import override
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from core.models import SiteSettings

from .analysis import (
    MASS_UNAVAILABLE,
    MODEL_UNAVAILABLE,
    analyze_photo,
    estimate_masses,
    recognized_fruits,
)
from .exports import export_diary
from .forms import PhotoForm, SnackForm
from .models import CompositionSource, DiaryEntry, DiaryEntryQuerySet
from .today_preview import (
    DEMO_SNACKS,
    PREVIEW_DATE,
    preview_context,
    week_context,
)


def preview_suffix(request: HttpRequest) -> str:
    """Сохранить пустое состояние при переходе между страницами."""
    return "?preview=empty" if request.GET.get("preview") == "empty" else ""


@never_cache
def today(request: HttpRequest) -> HttpResponse:
    """Показать личную неделю или явно помеченный пример."""
    suffix = preview_suffix(request)
    demo = bool(suffix) or not request.user.is_authenticated
    if demo:
        context = preview_context(empty=bool(suffix))
    else:
        day = timezone.localdate()
        start = day - timedelta(days=day.weekday())
        entries = list(
            DiaryEntry.objects.for_owner(request.user).filter(
                recorded_at__date__range=(start, start + timedelta(days=6))
            )
        )
        context = week_context(
            day,
            {entry.day for entry in entries},
            {
                fruit
                for entry in entries
                if entry.composition_source == CompositionSource.MODEL
                for fruit in entry.fruits
            },
        )
        context["today_snacks"] = [
            entry for entry in entries if entry.day == day
        ]
    context.update(preview_suffix=suffix, demo=demo)
    return render(request, "detections/today.html", context)


@require_http_methods(["GET", "HEAD", "POST"])
@never_cache
def analyze(request: HttpRequest) -> HttpResponse:
    """Проверить фото или сохранить перекус для текущего владельца."""
    if request.method == "POST" and request.POST.get("intent") == "save":
        return save_snack(request)
    form: PhotoForm = (
        SnackForm(manual_mass=SiteSettings.get_solo().manual_mass_enabled)
        if request.user.is_authenticated
        else PhotoForm()
    )
    errors: list[str] = []
    status = MODEL_UNAVAILABLE
    mass_status = MASS_UNAVAILABLE
    if request.method == "POST":
        preview = PhotoForm(request.POST, request.FILES)
        valid = preview.is_valid()
        if valid:
            result = analyze_photo(preview.cleaned_data["photo"])
            if result.status == "ok":
                status = "Анализ фото завершён"
                if isinstance(form, SnackForm) and not form.manual_mass:
                    estimates, _ = estimate_masses(
                        result, recognized_fruits(result)
                    )
                    if estimates:
                        mass_status = (
                            "В сохранённой записи будет оценка массы."
                        )
        errors = [
            item["message"] for item in preview["photo"].errors.get_json_data()
        ]
        if request.headers.get("Accept") == "application/json":
            return JsonResponse(
                {
                    "status": status if valid else "",
                    "mass_status": mass_status,
                    "errors": errors,
                },
                status=200 if valid else 400,
            )
    return render_analyze(
        request, form, errors, status=status, mass_status=mass_status
    )


@login_required
def save_snack(request: HttpRequest) -> HttpResponse:
    site_settings = SiteSettings.get_solo()
    form = SnackForm(
        request.POST,
        request.FILES,
        manual_mass=site_settings.manual_mass_enabled,
    )
    if form.is_valid():
        result = analyze_photo(form.cleaned_data["photo"])
        snack = form.save(
            cast(AbstractBaseUser, request.user),
            result,
            nutrition_mode=site_settings.nutrition_mode,
        )
        return redirect("detections:snack_detail", snack_id=snack.pk)
    errors = [item["message"] for item in form["photo"].errors.get_json_data()]
    return render_analyze(request, form, errors)


def render_analyze(
    request: HttpRequest,
    form: PhotoForm,
    photo_errors: list[str],
    *,
    status: str = MODEL_UNAVAILABLE,
    mass_status: str = MASS_UNAVAILABLE,
) -> HttpResponse:
    return render(
        request,
        "detections/analyze.html",
        {
            "form": form,
            "photo_errors": photo_errors,
            "status": status,
            "mass_status": mass_status,
            "preview_suffix": preview_suffix(request),
        },
        status=400 if photo_errors or form.errors else 200,
    )


@never_cache
def history(request: HttpRequest) -> HttpResponse:
    """Показать личный дневник или обозначенный пример."""
    period = "today" if request.GET.get("period") == "today" else "all"
    suffix = preview_suffix(request)
    demo = bool(suffix) or not request.user.is_authenticated
    if demo:
        snacks = () if suffix else DEMO_SNACKS
        entries = [
            snack
            for snack in snacks
            if period == "all" or snack.day == PREVIEW_DATE
        ]
    else:
        personal = DiaryEntry.objects.for_owner(request.user)
        if period == "today":
            personal = personal.filter(recorded_at__date=timezone.localdate())
    return render(
        request,
        "detections/history.html",
        {
            "snacks": entries if demo else personal,
            "period": period,
            "preview_suffix": suffix,
            "demo": demo,
            "selectable": not demo,
        },
    )


@login_required
@never_cache
@require_http_methods(["GET", "HEAD"])
def snack_detail(request: HttpRequest, snack_id: int) -> HttpResponse:
    """Открыть личную запись по идентификатору и владельцу."""
    snack = owned_snack(request, snack_id)
    return render(
        request,
        "detections/snack_detail.html",
        {"snack": snack, "nutrition": snack.nutrition},
    )


def owned_snack(request: HttpRequest, snack_id: int) -> DiaryEntry:
    owned: DiaryEntryQuerySet = DiaryEntry.objects.for_owner(request.user)
    return get_object_or_404(owned, **{DiaryEntry._meta.pk.name: snack_id})


@login_required
@never_cache
@require_http_methods(["GET", "HEAD"])
def snack_export(
    request: HttpRequest, snack_id: int, export_format: str = "json"
) -> HttpResponse:
    if request.GET:
        return HttpResponseBadRequest(
            "Используйте ссылку со страницы перекуса."
        )
    return export_diary(
        request, (owned_snack(request, snack_id),), export_format
    )


@login_required
@never_cache
@require_http_methods(["GET", "HEAD", "POST"])
def diary_export(
    request: HttpRequest, export_format: str = "json"
) -> HttpResponse:
    """Экспортировать все записи или выборку, целиком доступную владельцу."""
    if request.GET:
        return HttpResponseBadRequest("Передайте выбор записей через форму.")
    owned: DiaryEntryQuerySet = DiaryEntry.objects.for_owner(request.user)
    if request.method != "POST":
        return export_diary(request, owned, export_format)

    raw_ids = request.POST.getlist("ids")
    if not raw_ids or any(
        not re.fullmatch(r"[1-9][0-9]{0,18}", pk) for pk in raw_ids
    ):
        return HttpResponseBadRequest(
            "Выберите хотя бы одну запись из дневника."
        )
    ids = {int(pk) for pk in raw_ids}
    if max(ids) > 2**63 - 1:
        raise Http404
    pk_field = DiaryEntry._meta.pk.name
    entries = list(owned.filter(**{f"{pk_field}__in": ids}))
    if len(entries) != len(ids):
        raise Http404
    return export_diary(request, entries, export_format)


@login_required
@never_cache
@require_http_methods(["GET", "HEAD"])
def snack_photo(request: HttpRequest, snack_id: int) -> FileResponse:
    """Отдать сохранённое фото только владельцу записи."""
    snack = owned_snack(request, snack_id)
    photo_name = snack.photo.name
    if not photo_name:
        raise Http404
    try:
        photo = snack.photo.open("rb")
    except FileNotFoundError as error:
        raise Http404 from error
    content_type = "image/png" if photo_name.endswith(".png") else "image/jpeg"
    return FileResponse(photo, content_type=content_type)


@login_required
@never_cache
@require_http_methods(["GET", "HEAD", "POST"])
def snack_delete(request: HttpRequest, snack_id: int) -> HttpResponse:
    """Показать подтверждение и удалить запись только по POST."""
    snack = owned_snack(request, snack_id)
    if request.method == "POST":
        snack.delete()
        return redirect("detections:history")
    return render(
        request,
        "detections/snack_detail.html",
        {"snack": snack, "confirm_delete": True},
    )


def demo_snack_detail(request: HttpRequest, snack_id: int) -> HttpResponse:
    """Открыть пример перекуса из отдельного набора данных."""
    snack = next(
        (entry for entry in DEMO_SNACKS if entry.id == snack_id), None
    )
    if snack is None:
        raise Http404
    return render(
        request, "detections/snack_detail.html", {"snack": snack, "demo": True}
    )


@require_http_methods(["GET", "HEAD", "POST"])
@never_cache
def register(request: HttpRequest) -> HttpResponse:
    """Создать аккаунт через стандартную форму Django."""
    if request.user.is_authenticated:
        return redirect("detections:history")
    with override("ru"):
        form: UserCreationForm[User] = UserCreationForm(
            request.POST if request.method == "POST" else None
        )
        if form.is_valid():
            form.save()
            return redirect("detections:login")
        return render(
            request,
            "detections/account.html",
            {
                "form": form,
                "heading": "Регистрация",
                "action": "Создать аккаунт",
            },
        )
