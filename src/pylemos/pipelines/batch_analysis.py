"""Пакетный запуск того же анализа, который использует сайт."""

from dataclasses import asdict
from pathlib import Path
from typing import Iterable

from PIL import Image

from pylemos import models


def analyze_files(paths: Iterable[Path]) -> list[dict[str, object]]:
    """Проанализировать JPEG/PNG по явным путям, сохраняя порядок входа."""
    results: list[dict[str, object]] = []
    for path in paths:
        result: dict[str, object] = {"image": str(path)}
        try:
            with path.open("rb") as photo:
                result.update(asdict(models.analyze_image(photo)))
        except (OSError, ValueError, Image.DecompressionBombError):
            result.update(status="invalid_image", detections=[])
        results.append(result)
    return results
