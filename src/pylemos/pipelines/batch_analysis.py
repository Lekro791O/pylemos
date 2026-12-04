"""Пакетный запуск того же анализа, который использует сайт."""

from dataclasses import asdict
from pathlib import Path
from typing import Iterable

from PIL import Image

from pylemos import models


def analyze_files(
    paths: Iterable[Path], *, annotations: Path | None = None
) -> list[dict[str, object]]:
    """Проанализировать JPEG/PNG по явным путям, сохраняя порядок входа."""
    results: list[dict[str, object]] = []
    if annotations is not None:
        annotations.mkdir(parents=True, exist_ok=True)
    for index, path in enumerate(paths, start=1):
        result: dict[str, object] = {"image": str(path)}
        try:
            with path.open("rb") as photo:
                analysis = models.analyze_image(photo)
                if annotations is not None and analysis.status == "ok":
                    photo.seek(0)
                    png = models.annotate_image(photo, analysis)
        except (OSError, ValueError, Image.DecompressionBombError):
            result.update(status="invalid_image", detections=[], counts={})
        else:
            result.update(asdict(analysis), counts=analysis.counts)
            if annotations is not None and analysis.status == "ok":
                output = annotations / f"{index}-{path.stem}.png"
                output.write_bytes(png)
                result["annotated_image"] = str(output)
        results.append(result)
    return results
