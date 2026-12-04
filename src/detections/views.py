"""Представления фруктового дневника и анализа фотографий."""

import re
from base64 import b64encode
from dataclasses import asdict
from datetime import date, timedelta
from typing import cast

from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import AbstractBaseUser, User
from django.contrib.auth.views import redirect_to_login
from django.http import (
    FileResponse,
    Http404,
    HttpRequest,
    HttpResponse,
    HttpResponseBadRequest,
    JsonResponse,
)
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.utils import timezone
from django.utils.translation import override
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from core.models import SiteSettings
from pylemos.models import AnalysisResult, Detection
from stats.queries import confirmed_days, fruit_types, monday
from stats.reactions import take_reactions

from .analysis import (
    MASS_UNAVAILABLE,
    MODEL_UNAVAILABLE,
    analyze_photo,
    annotate_photo,
    detection_summary,
    estimate_masses,
    model_nutrition_data,
    recognized_fruits,
)
from .exports import export_diary
from .forms import PhotoForm, SnackForm
from .models import DiaryEntry, DiaryEntryQuerySet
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
        day = timezone.localdate(timezone=timezone.get_default_timezone())
        start = monday(day)
        days = confirmed_days(
            cast(AbstractBaseUser, request.user),
            start=start,
            end=start + timedelta(days=6),
        )
        context = week_context(
            day, {item.day for item in days}, fruit_types(days)
        )
        context["today_snacks"] = (
            DiaryEntry.objects.for_owner(request.user)
            .with_local_day()
            .filter(local_day=day)
        )
    context.update(preview_suffix=suffix, demo=demo)
    return render(request, "detections/today.html", context)


@require_http_methods(["GET", "HEAD", "POST"])
@never_cache
def analyze(request: HttpRequest) -> HttpResponse:
    """Проверить фото или сохранить перекус для текущего владельца."""
    if request.method == "POST" and request.POST.get("intent") == "save":
        return save_snack(request)
    site_settings = (
        SiteSettings.get_solo()
        if (request.method == "POST" or request.user.is_authenticated)
        else None
    )
    form: PhotoForm = (
        SnackForm(manual_mass=site_settings.manual_mass_enabled)
        if request.user.is_authenticated and site_settings is not None
        else PhotoForm()
    )
    errors: list[str] = []
    status = "Выберите фото для анализа"
    mass_status = MASS_UNAVAILABLE
    response_status = 200
    context: dict[str, object] = {}
    if request.method == "POST" and site_settings is not None:
        preview = PhotoForm(request.POST, request.FILES)
        if preview.is_valid():
            photo = preview.cleaned_data["photo"]
            result = analyze_photo(photo, site_settings.confidence_threshold)
            if result.status == "ok":
                status = "Анализ фото завершён"
                png = b64encode(annotate_photo(photo, result)).decode("ascii")
                context.update(
                    summary=detection_summary(result),
                    annotated_image=f"data:image/png;base64,{png}",
                    filename=photo.name,
                    nutrition_status=(
                        ""
                        if model_nutrition_data(result)
                        else "Оценка КБЖУ от модели недоступна"
                    ),
                )
                if isinstance(form, SnackForm) and not form.manual_mass:
                    estimates, _ = estimate_masses(
                        result, recognized_fruits(result)
                    )
                    if estimates:
                        mass_status = (
                            "В сохранённой записи будет оценка массы."
                        )
            else:
                status = MODEL_UNAVAILABLE
                errors = [result.error or MODEL_UNAVAILABLE]
                response_status = 503
        else:
            errors = [
                item["message"]
                for item in preview["photo"].errors.get_json_data()
            ]
            response_status = 400
        if request.headers.get("Accept") == "application/json":
            payload: dict[str, object] = {
                "status": status if response_status != 400 else "",
                "mass_status": mass_status,
                "errors": errors,
            }
            if context:
                payload.update(
                    detections=[asdict(item) for item in result.detections],
                    counts=result.counts,
                    supported_classes=result.supported_classes,
                    annotated_image=context["annotated_image"],
                    nutrition_status=context["nutrition_status"],
                    summary_html=render_to_string(
                        "detections/detection_summary.html", context
                    ),
                )
            return JsonResponse(payload, status=response_status)
    return render(
        request,
        "detections/analyze.html",
        dict(
            context,
            form=form,
            photo_errors=errors,
            status=status,
            mass_status=mass_status,
            preview_suffix=preview_suffix(request),
        ),
        status=response_status,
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
        result = analyze_photo(
            form.cleaned_data["photo"], site_settings.confidence_threshold
        )
        if result.status != "ok":
            form.add_error(None, result.error or MODEL_UNAVAILABLE)
            return render_failed_save(request, form, 503)
        snack = form.save(
            cast(AbstractBaseUser, request.user),
            result,
            nutrition_mode=site_settings.nutrition_mode,
        )
        return redirect("detections:snack_detail", snack_id=snack.pk)
    return render_failed_save(request, form, 400)


def render_failed_save(
    request: HttpRequest, form: SnackForm, response_status: int
) -> HttpResponse:
    return render(
        request,
        "detections/analyze.html",
        {
            "form": form,
            "photo_errors": [
                item["message"]
                for item in form["photo"].errors.get_json_data()
            ],
            "status": "Перекус не сохранён. Выберите фото ещё раз",
            "mass_status": MASS_UNAVAILABLE,
            "preview_suffix": preview_suffix(request),
        },
        status=response_status,
    )


@never_cache
def history(request: HttpRequest) -> HttpResponse:
    """Показать личный дневник или обозначенный пример."""
    period = "today" if request.GET.get("period") == "today" else "all"
    selected_day = None
    if "date" in request.GET:
        raw_day = request.GET["date"]
        try:
            selected_day = date.fromisoformat(raw_day)
        except ValueError:
            return HttpResponseBadRequest("Укажите дату в формате ГГГГ-ММ-ДД.")
        if selected_day.isoformat() != raw_day:
            return HttpResponseBadRequest("Укажите дату в формате ГГГГ-ММ-ДД.")
        if not request.user.is_authenticated:
            return redirect_to_login(request.get_full_path())
        period = "date"
    suffix = "" if selected_day else preview_suffix(request)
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
            selected_day = timezone.localdate(
                timezone=timezone.get_default_timezone()
            )
        if selected_day:
            personal = personal.with_local_day().filter(local_day=selected_day)
    return render(
        request,
        "detections/history.html",
        {
            "snacks": entries if demo else personal,
            "period": period,
            "selected_day": selected_day,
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
    summary = None
    if snack.analysis_result:
        summary = detection_summary(
            AnalysisResult(
                "ok",
                tuple(
                    Detection(**item)
                    for item in snack.analysis_result["detections"]
                ),
                supported_classes=tuple(
                    snack.analysis_result["supported_classes"]
                ),
            )
        )
    return render(
        request,
        "detections/snack_detail.html",
        {
            "snack": snack,
            "nutrition": snack.nutrition,
            "summary": summary,
            "reactions": take_reactions(snack)
            if request.method == "GET"
            else [],
        },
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
def snack_photo(
    request: HttpRequest, snack_id: int, annotated: bool = False
) -> FileResponse:
    """Отдать сохранённое фото только владельцу записи."""
    snack = owned_snack(request, snack_id)
    file = snack.annotation if annotated else snack.photo
    photo_name = file.name
    if not photo_name:
        raise Http404
    try:
        photo = file.open("rb")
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
