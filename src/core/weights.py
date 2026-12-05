"""Разрешённые пути к файлам весов для веб-приложения."""

from hashlib import file_digest
from io import BytesIO
from os import getenv
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory
from typing import Any

from django.conf import settings
from PIL import Image

from pylemos import models
from pylemos.models.weights import file_signature

from .models import SiteSettings

SNAPSHOTS = Path("artifacts/.active-weights")
DEFAULT_WEIGHTS = "artifacts/weights/best_v013.pt"


def project_root() -> Path:
    return Path(settings.BASE_DIR).parent.resolve()


def resolve_weights(value: str) -> Path | None:
    if not value:
        return None
    root = project_root()
    candidate = root / value
    try:
        path = candidate.resolve(strict=True)
        allowed = path.parent == root or path.is_relative_to(
            root / "artifacts"
        )
        if (
            allowed
            and candidate == path
            and path.suffix == ".pt"
            and path.is_file()
        ):
            return path
    except (OSError, RuntimeError, ValueError):
        pass
    return None


def available_weights() -> list[str]:
    root = project_root()
    candidates = [*root.glob("*.pt"), *(root / "artifacts").rglob("*.pt")]
    return sorted(
        path.relative_to(root).as_posix()
        for path in candidates
        if not path.is_relative_to(root / SNAPSHOTS)
        and resolve_weights(str(path)) is not None
    )


def configured_weights(selection: str) -> str:
    return selection or getenv("PYLEMOS_MODEL_WEIGHTS", DEFAULT_WEIGHTS)


def active_weights_selection(site: SiteSettings) -> str:
    snapshot = site.active_weights.get("path")
    return (
        str(snapshot) if snapshot else configured_weights(site.model_weights)
    )


def validate_weights(selection: str, confidence: float) -> dict[str, Any]:
    """Опубликовать проверенный снимок байтов для следующих анализов."""
    source = resolve_weights(selection)
    root = project_root()
    if source is None or source.is_relative_to(root / SNAPSHOTS):
        raise ValueError("Выберите доступный файл .pt в корне или artifacts/.")
    folder = root / SNAPSHOTS
    if folder.resolve() != folder:
        raise ValueError("Каталог активных весов должен быть локальным.")
    try:
        folder.mkdir(parents=True, exist_ok=True)
        signature = file_signature(source)
        with TemporaryDirectory(dir=folder) as directory:
            candidate = Path(directory) / source.name
            copyfile(source, candidate)
            if file_signature(source) != signature:
                raise ValueError("Файл изменился во время проверки.")
            with candidate.open("rb") as stream:
                digest = file_digest(stream, "sha256").hexdigest()
            with Image.new("RGB", (64, 64)) as image, BytesIO() as photo:
                image.save(photo, "PNG")
                photo.seek(0)
                result = models.analyze_image(
                    photo, confidence_threshold=confidence, weights=candidate
                )
            if result.status != "ok":
                raise ValueError(result.error or "Модель не прошла проверку.")
            if result.weights_version != f"sha256:{digest}":
                raise ValueError(
                    "Контрольная сумма загруженных весов изменилась."
                )
            snapshot = SNAPSHOTS / f"{digest}.pt"
            candidate.replace(root / snapshot)
    except OSError as error:
        raise ValueError("Не удалось прочитать или сохранить веса.") from error
    return {
        "path": snapshot.as_posix(),
        "source": source.relative_to(root).as_posix(),
        "sha256": digest,
        "task": "detect",
        "classes": list(result.supported_classes),
    }
