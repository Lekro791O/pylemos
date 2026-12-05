"""Представления фруктового дневника и анализа фотографий."""

import re
from dataclasses import asdict
from datetime import date, timedelta
from typing import cast
from urllib.parse import urlencode
from uuid import UUID, uuid4

from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import AbstractBaseUser, User
from django.contrib.auth.views import redirect_to_login
from django.core.paginator import Paginator
from django.http import (
    FileResponse,
    Http404,
    HttpRequest,
    HttpResponse,
    HttpResponseBadRequest,
    JsonResponse,
    StreamingHttpResponse,
)
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import override
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from core.models import SiteSettings
from core.weights import active_weights_selection, resolve_weights
from pylemos.models import AnalysisResult, Detection
from stats.queries import confirmed_days, fruit_types, monday
from stats.reactions import take_reactions

from .analysis import (
    MODEL_UNAVAILABLE,
    analyze_photo,
    detection_summary,
)
from .drafts import create_draft, draft_form, draft_scope, save_draft
from .exports import export_diary, export_fruits, export_nutrition
from .forms import PhotoForm, SnackForm
from .guest_limit import reserve_guest_analysis
from .models import AnalysisDraft, DiaryEntry, DiaryEntryQuerySet
from .photos import thumbnail
from .today_preview import (
    DEMO_SNACKS,
    PREVIEW_DATE,
    preview_context,
    week_context,
)


HISTORY_PAGE_SIZE = 20
TODAY_SNACK_LIMIT = 5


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
        context["today_snacks"] = DiaryEntry.objects.for_owner(
            request.user
        ).in_local_days(day, day)[:TODAY_SNACK_LIMIT]
    context.update(preview_suffix=suffix, demo=demo)
    return render(request, "detections/today.html", context)


@require_http_methods(["GET", "HEAD", "POST"])
@never_cache
def analyze(request: HttpRequest) -> HttpResponse:
    """Проверить фото или сохранить перекус для текущего владельца."""
    context: dict[str, object] = {
        "status": "Выберите фото для анализа",
        "preview_suffix": preview_suffix(request),
    }
    if request.method != "POST":
        return render(request, "detections/analyze.html", context)
    saving = request.POST.get("intent") == "save"
    if saving and not request.user.is_authenticated:
        return redirect_to_login(request.get_full_path())
    if saving or request.POST.get("intent") == "refresh":
        return update_draft(request, context, saving)

    if not request.user.is_authenticated:
        retry_after = reserve_guest_analysis(request)
        if retry_after:
            context["status"] = "Достигнут лимит гостевого анализа"
            context["photo_errors"] = [
                f"Повторите через {retry_after} с или войдите в аккаунт."
            ]
            response = analysis_response(request, context, 429)
            response["Retry-After"] = str(retry_after)
            return response

    photo_form = PhotoForm(request.POST, request.FILES)
    if not photo_form.is_valid():
        context.update(
            photo_errors=list(photo_form["photo"].errors), photo_invalid=True
        )
        return analysis_response(request, context, 400)

    site = SiteSettings.get_solo()
    selection = active_weights_selection(site)
    weights = resolve_weights(selection)
    photo = photo_form.cleaned_data["photo"]
    if selection and weights is None:
        result = AnalysisResult(
            "unavailable",
            error=(
                "Активный файл весов отсутствует или недоступен. "
                "Проверьте настройки сайта или PYLEMOS_MODEL_WEIGHTS."
            ),
        )
    else:
        result = analyze_photo(photo, site.confidence_threshold, weights or "")
    if result.status != "ok":
        context.update(
            status=MODEL_UNAVAILABLE,
            photo_errors=[result.error or MODEL_UNAVAILABLE],
        )
        return analysis_response(request, context, 503)

    form = SnackForm(
        request.POST if request.user.is_authenticated else {},
        result=result,
        site=site,
    )
    draft = create_draft(draft_scope(request), photo_form, result, site, form)
    return draft_response(request, context, draft, form)


def update_draft(
    request: HttpRequest,
    context: dict[str, object],
    saving: bool,
) -> HttpResponse:
    try:
        draft_id = UUID(request.POST.get("draft_id", ""))
        draft = AnalysisDraft.objects.get(
            pk=draft_id, scope=draft_scope(request)
        )
    except (ValueError, AnalysisDraft.DoesNotExist):
        context["photo_errors"] = ["Черновик анализа недоступен."]
        return analysis_response(request, context, 404)
    if draft.expires_at <= timezone.now():
        context["photo_errors"] = [
            "Срок черновика истёк. Загрузите фото снова."
        ]
        return analysis_response(request, context, 410)
    revision = request.POST.get("revision", "")
    if saving:
        snack = save_draft(
            draft, cast(AbstractBaseUser, request.user), revision
        )
        if snack is not None:
            return redirect("detections:snack_detail", snack_id=snack.pk)
    else:
        form = draft_form(draft, request.POST)
        if not form.is_valid():
            return draft_response(request, context, draft, form)
        new_revision = uuid4()
        reference = form.build_entry().reference_nutrition
        if AnalysisDraft.objects.filter(
            pk=draft.pk,
            revision=draft.revision,
            consumed=False,
            expires_at__gt=timezone.now(),
        ).update(
            masses=form.valid_masses(),
            revision=new_revision,
            reference_nutrition=reference,
        ):
            draft.reference_nutrition = reference
            draft.revision = new_revision
            return draft_response(request, context, draft, form)
    context["photo_errors"] = [
        "Черновик изменился. Проверьте фото ещё раз перед сохранением."
    ]
    return analysis_response(request, context, 409)


def draft_response(
    request: HttpRequest,
    context: dict[str, object],
    draft: AnalysisDraft,
    form: SnackForm,
) -> HttpResponse:
    valid = form.is_valid()
    snack = (form if valid else draft_form(draft)).build_entry()
    snack.reference_nutrition = draft.reference_nutrition
    context.update(
        status="Анализ фото завершён",
        summary=detection_summary(form.result),
        annotated_image=reverse(
            "detections:draft_annotation", kwargs={"draft_id": draft.pk}
        ),
        draft_id=str(draft.pk),
        revision=str(draft.revision),
        filename=draft.filename,
        snack=snack,
        nutrition=snack.nutrition,
        form=form,
        can_save=valid,
        photo_errors=[
            message for errors in form.errors.values() for message in errors
        ],
    )
    return analysis_response(
        request, context, 200 if valid else 400, form.result
    )


@never_cache
@require_http_methods(["GET", "HEAD"])
def draft_annotation(request: HttpRequest, draft_id: UUID) -> FileResponse:
    draft = get_object_or_404(
        AnalysisDraft,
        pk=draft_id,
        scope=draft_scope(request),
        expires_at__gt=timezone.now(),
    )
    try:
        return FileResponse(
            draft.annotation.open("rb"), content_type="image/png"
        )
    except FileNotFoundError as error:
        raise Http404 from error


def analysis_response(
    request: HttpRequest,
    context: dict[str, object],
    status: int,
    result: AnalysisResult | None = None,
) -> HttpResponse:
    if request.headers.get("Accept") != "application/json":
        return render(
            request, "detections/analyze.html", context, status=status
        )

    payload: dict[str, object] = {
        "status": ""
        if status == 400 and result is None
        else context["status"],
        "errors": context.get("photo_errors", []),
    }
    if result is not None:
        snack = cast(DiaryEntry, context["snack"])
        nutrition = snack.nutrition
        payload.update(
            detections=[asdict(item) for item in result.detections],
            counts=result.counts,
            supported_classes=result.supported_classes,
            confidence_threshold=result.confidence_threshold,
            weights_version=result.weights_version,
            model_nutrition=result.nutrition and asdict(result.nutrition),
            annotated_image=context["annotated_image"],
            draft_id=context["draft_id"],
            revision=context["revision"],
            mass_grams=(
                float(snack.mass_grams)
                if snack.mass_grams is not None
                else None
            ),
            mass_source=snack.overall_mass_source or None,
            fruits=export_fruits(nutrition),
            nutrition=export_nutrition(snack, nutrition),
            summary_html=render_to_string(
                "detections/detection_summary.html", context
            ),
            nutrition_html=render_to_string(
                "detections/nutrition_summary.html", context
            ),
            mass_fields_html=render_to_string(
                "detections/mass_fields.html", context
            ),
        )
    return JsonResponse(payload, status=status)


def history_query(
    period: str = "",
    day: date | None = None,
    page: int = 1,
) -> str:
    params = {}
    if period == "date" and day is not None:
        params["date"] = day.isoformat()
    elif period == "today":
        params["period"] = "today"
    if page > 1:
        params["page"] = str(page)
    return f"?{urlencode(params)}" if params else ""


def diary_return_query(request: HttpRequest) -> str:
    raw_date = request.GET.get("date", "")
    try:
        day = date.fromisoformat(raw_date)
    except ValueError:
        day = None
    raw_page = request.GET.get("page", "")
    page = int(raw_page) if re.fullmatch(r"[0-9]{1,19}", raw_page) else 1
    if day is not None and raw_date == day.isoformat():
        return history_query("date", day, page)
    return history_query(request.GET.get("period", ""), page=page)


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
        entries = tuple(
            snack
            for snack in snacks
            if period == "all" or snack.day == PREVIEW_DATE
        )
    else:
        personal = DiaryEntry.objects.for_owner(request.user)
        if period == "today":
            selected_day = timezone.localdate(
                timezone=timezone.get_default_timezone()
            )
        if selected_day:
            personal = personal.in_local_days(selected_day, selected_day)
    paginator = Paginator(entries if demo else personal, HISTORY_PAGE_SIZE)
    raw_page = request.GET.get("page", "")
    page_number = 1
    if raw_page.isascii() and raw_page.isdecimal():
        digits = raw_page.lstrip("0") or "1"
        last_page = paginator.num_pages
        # Слишком длинный номер не нужно преобразовывать в целое число.
        page_number = (
            last_page if len(digits) > len(str(last_page)) else int(digits)
        )
    page = paginator.get_page(page_number)
    return render(
        request,
        "detections/history.html",
        {
            "snacks": page.object_list,
            "page_obj": page,
            "period": period,
            "selected_day": selected_day,
            "preview_suffix": suffix,
            "demo": demo,
            "selectable": not demo,
            "return_query": history_query(period, selected_day, page.number),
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
                    for item in snack.analysis_result.get("detections", [])
                ),
                supported_classes=tuple(
                    snack.analysis_result.get("supported_classes", [])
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
            "return_query": diary_return_query(request),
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
) -> HttpResponse | StreamingHttpResponse:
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
) -> HttpResponse | StreamingHttpResponse:
    """Экспортировать все записи или выборку, целиком доступную владельцу."""
    if request.GET:
        return HttpResponseBadRequest("Передайте выбор записей через форму.")
    owned: DiaryEntryQuerySet = DiaryEntry.objects.for_owner(request.user)
    if request.method != "POST":
        return export_diary(
            request, owned.iterator(chunk_size=256), export_format
        )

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
@require_http_methods(["GET", "HEAD"])
def snack_thumbnail(request: HttpRequest, snack_id: int) -> FileResponse:
    """Для старых записей уменьшить исходник при обращении к карточке."""
    snack = owned_snack(request, snack_id)
    try:
        if snack.thumbnail:
            try:
                return FileResponse(
                    snack.thumbnail.open("rb"), content_type="image/jpeg"
                )
            except FileNotFoundError:
                pass
        if not snack.photo:
            raise Http404
        with snack.photo.open("rb") as photo:
            image = thumbnail(photo)
    except (OSError, ValueError) as error:
        raise Http404 from error
    return FileResponse(image, content_type="image/jpeg")


@login_required
@never_cache
@require_http_methods(["GET", "HEAD", "POST"])
def snack_delete(request: HttpRequest, snack_id: int) -> HttpResponse:
    """Показать подтверждение и удалить запись только по POST."""
    snack = owned_snack(request, snack_id)
    return_query = diary_return_query(request)
    if request.method == "POST":
        snack.delete()
        return redirect(reverse("detections:history") + return_query)
    return render(
        request,
        "detections/snack_detail.html",
        {"snack": snack, "confirm_delete": True, "return_query": return_query},
    )


def demo_snack_detail(request: HttpRequest, snack_id: int) -> HttpResponse:
    """Открыть пример перекуса из отдельного набора данных."""
    snack = next(
        (entry for entry in DEMO_SNACKS if entry.id == snack_id), None
    )
    if snack is None:
        raise Http404
    return render(
        request,
        "detections/snack_detail.html",
        {
            "snack": snack,
            "demo": True,
            "return_query": diary_return_query(request),
        },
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
