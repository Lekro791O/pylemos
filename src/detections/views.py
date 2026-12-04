"""Представления фруктового дневника и анализа фотографий."""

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
    JsonResponse,
)
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.translation import override
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from .forms import PhotoForm, SnackForm
from .models import DiaryEntry, DiaryEntryQuerySet
from .today_preview import (
    DEMO_SNACKS,
    PREVIEW_DATE,
    preview_context,
    week_context,
)

MODEL_UNAVAILABLE = "Распознавание пока недоступно"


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
            {fruit for entry in entries for fruit in entry.fruits},
        )
        context["today_snacks"] = [
            entry for entry in entries if entry.day == day
        ]
    context.update(preview_suffix=suffix, demo=demo)
    return render(request, "detections/today.html", context)


@require_http_methods(["GET", "HEAD", "POST"])
@never_cache
def analyze(request: HttpRequest) -> HttpResponse:
    """Проверить фото или сохранить ручной состав для текущего владельца."""
    form: PhotoForm = (
        SnackForm() if request.user.is_authenticated else PhotoForm()
    )
    errors: list[str] = []
    if request.method == "POST":
        if request.POST.get("intent") == "save":
            return save_snack(request)
        preview = PhotoForm(request.POST, request.FILES)
        valid = preview.is_valid()
        errors = [
            item["message"] for item in preview["photo"].errors.get_json_data()
        ]
        if request.headers.get("Accept") == "application/json":
            return JsonResponse(
                {
                    "status": MODEL_UNAVAILABLE if valid else "",
                    "errors": errors,
                },
                status=200 if valid else 400,
            )
    return render_analyze(request, form, errors)


@login_required
def save_snack(request: HttpRequest) -> HttpResponse:
    form = SnackForm(request.POST, request.FILES)
    if form.is_valid():
        snack = form.save(cast(AbstractBaseUser, request.user))
        return redirect("detections:snack_detail", snack_id=snack.pk)
    errors = [item["message"] for item in form["photo"].errors.get_json_data()]
    return render_analyze(request, form, errors)


def render_analyze(
    request: HttpRequest, form: PhotoForm, photo_errors: list[str]
) -> HttpResponse:
    return render(
        request,
        "detections/analyze.html",
        {
            "form": form,
            "photo_errors": photo_errors,
            "status": MODEL_UNAVAILABLE,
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
        },
    )


@login_required
@never_cache
@require_http_methods(["GET", "HEAD"])
def snack_detail(request: HttpRequest, snack_id: int) -> HttpResponse:
    """Открыть личную запись по идентификатору и владельцу."""
    snack = owned_snack(request, snack_id)
    return render(request, "detections/snack_detail.html", {"snack": snack})


def owned_snack(request: HttpRequest, snack_id: int) -> DiaryEntry:
    owned: DiaryEntryQuerySet = DiaryEntry.objects.for_owner(request.user)
    return get_object_or_404(owned, **{DiaryEntry._meta.pk.name: snack_id})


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
