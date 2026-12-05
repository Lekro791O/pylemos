"""Пакетный запуск того же анализа, который использует сайт."""

import logging
from dataclasses import asdict
from pathlib import Path
from typing import Iterable

from pylemos import models

logger = logging.getLogger(__name__)


def analyze_files(
    paths: Iterable[Path],
    *,
    annotations: Path | None = None,
    weights: str | Path | None = None,
    confidence_threshold: float = models.DEFAULT_CONFIDENCE_THRESHOLD,
) -> list[dict[str, object]]:
    """Проанализировать JPEG/PNG по явным путям, сохраняя порядок входа."""
    if not 0 <= confidence_threshold <= 1:
        raise ValueError("Порог уверенности должен быть в диапазоне [0, 1].")
    results = []
    for index, path in enumerate(paths, start=1):
        output = (
            annotations / f"{index}-{path.stem}.png" if annotations else None
        )
        results.append(
            _analyze_file(path, output, weights, confidence_threshold)
        )
    return results


def _analyze_file(
    path: Path,
    output: Path | None,
    weights: Path | str | None,
    confidence: float,
) -> dict[str, object]:
    result: dict[str, object] = {
        "image": str(path),
        "detections": [],
        "counts": {},
    }
    try:
        photo = path.open("rb")
    except OSError as error:
        return {**result, "status": "invalid_image", "error": str(error)}
    with photo:
        try:
            analysis = models.analyze_image(
                photo, weights=weights, confidence_threshold=confidence
            )
        except models.ImageDecodeError as error:
            return {**result, "status": "invalid_image", "error": str(error)}
        except Exception:
            logger.exception("Сбой инференса для %s", path)
            return {
                **result,
                "status": "unavailable",
                "error": "Ошибка при обработке фото моделью.",
            }
        result.update(asdict(analysis), counts=analysis.counts)
        if output is not None and analysis.status == "ok":
            try:
                photo.seek(0)
                annotation = models.annotate_image(photo, analysis)
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_bytes(annotation)
            except Exception:
                logger.exception("Сбой записи аннотации для %s", path)
                result.update(
                    status="annotation_error",
                    error=f"Не удалось сохранить аннотацию: {output}",
                )
            else:
                result["annotated_image"] = str(output)
    return result
