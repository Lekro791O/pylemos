"""Жизненный цикл проверенного фото до сохранения перекуса."""

from dataclasses import asdict
from datetime import timedelta
from pathlib import Path
from uuid import uuid4

from django.contrib.auth.models import AbstractBaseUser
from django.core.files.base import ContentFile
from django.db import transaction
from django.db.models import F
from django.http import HttpRequest
from django.utils import timezone

from core.models import SiteSettings
from pylemos.models import AnalysisResult, Detection, ModelNutrition
from stats.reactions import record_reactions

from .analysis import annotate_photo
from .forms import PhotoForm, SnackForm
from .models import AnalysisDraft, DiaryEntry
from .photos import thumbnail

DRAFT_LIFETIME = timedelta(minutes=30)


def draft_scope(request: HttpRequest) -> str:
    if request.user.is_authenticated:
        return f"user:{request.user.pk}"
    if "analysis_guest" not in request.session:
        request.session["analysis_guest"] = uuid4().hex
    return f"guest:{request.session['analysis_guest']}"


def create_draft(
    scope: str,
    photo_form: PhotoForm,
    result: AnalysisResult,
    site: SiteSettings,
    form: SnackForm,
) -> AnalysisDraft:
    photo = photo_form.cleaned_data["photo"]
    annotation = annotate_photo(photo, result)
    draft = AnalysisDraft(
        scope=scope,
        expires_at=timezone.now() + DRAFT_LIFETIME,
        filename=Path(photo.name).name,
        result=asdict(result),
        manual_mass_enabled=site.manual_mass_enabled,
        nutrition_mode=site.nutrition_mode,
        masses=form.valid_masses(),
        reference_nutrition=form.build_entry().reference_nutrition,
    )
    try:
        draft.photo.save(
            f"{draft.pk}{photo_form.photo_extension}", photo, save=False
        )
        draft.annotation.save(
            f"{draft.pk}.png", ContentFile(annotation), save=False
        )
        draft.save(force_insert=True)
    except Exception:
        draft.photo.delete(save=False)
        draft.annotation.delete(save=False)
        raise
    return draft


def draft_form(draft: AnalysisDraft, data: object = None) -> SnackForm:
    result = dict(draft.result)
    result["detections"] = tuple(
        Detection(**{**item, "box_xyxy": tuple(item["box_xyxy"])})
        for item in result["detections"]
    )
    result["supported_classes"] = tuple(result["supported_classes"])
    if result["nutrition"] is not None:
        result["nutrition"] = ModelNutrition(**result["nutrition"])
    return SnackForm(
        draft.masses if data is None else data,
        result=AnalysisResult(**result),
        site=SiteSettings(
            manual_mass_enabled=draft.manual_mass_enabled,
            nutrition_mode=draft.nutrition_mode,
        ),
    )


def save_draft(
    draft: AnalysisDraft,
    owner: AbstractBaseUser,
    revision: str,
) -> DiaryEntry | None:
    snack = None
    try:
        with transaction.atomic():
            # Сначала берём блокировку записи, в том числе в SQLite.
            locked = AnalysisDraft.objects.filter(
                pk=draft.pk, expires_at__gt=timezone.now()
            )
            if not locked.update(revision=F("revision")):
                return None
            draft = locked.get()
            if draft.entry_id:
                return draft.entry
            if draft.consumed or str(draft.revision) != revision:
                return None
            form = draft_form(draft)
            snack = form.build_entry()
            snack.reference_nutrition = draft.reference_nutrition
            snack.owner = owner
            with draft.photo.open("rb") as photo:
                snack.photo.save(
                    Path(str(draft.photo.name)).name, photo, save=False
                )
            with draft.annotation.open("rb") as annotation:
                snack.annotation.save(
                    Path(str(draft.annotation.name)).name,
                    annotation,
                    save=False,
                )
            with draft.photo.open("rb") as photo:
                snack.thumbnail.save(
                    f"{draft.pk}.jpg", thumbnail(photo), save=False
                )
            snack.save()
            if snack.fruits:
                record_reactions(snack)
            locked.update(entry=snack, consumed=True)
    except Exception:
        if snack is not None:
            snack.photo.delete(save=False)
            snack.annotation.delete(save=False)
            snack.thumbnail.delete(save=False)
        raise
    return snack
