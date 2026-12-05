"""Адаптер локальных весов Ultralytics для детекции фруктов."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from functools import lru_cache
from hashlib import file_digest
from math import isfinite
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory
from threading import Lock
from typing import TYPE_CHECKING

from PIL import Image

from .inference import AnalysisResult, Detection
from .weights import TARGET_CLASSES, FileSignature, file_signature

if TYPE_CHECKING:
    from ultralytics import YOLO

IMAGE_SIZE = 640
IOU = 0.7
DEVICE = "cpu"
RECT = False

logger = logging.getLogger(__name__)
inference_lock = Lock()


class ModelConfigurationError(ValueError):
    """Локальный файл или метаданные модели не подходят для анализа."""


@dataclass(frozen=True)
class FruitDetector:
    model: YOLO
    classes: dict[int, str]
    weights_version: str

    def predict(
        self, image: Image.Image, confidence_threshold: float
    ) -> AnalysisResult:
        import numpy as np
        from ultralytics.engine.results import Results

        # Для массива Ultralytics ждёт BGR и не читает ориентацию EXIF.
        pixels = np.ascontiguousarray(np.asarray(image)[:, :, ::-1])
        (result,) = self.model.predict(
            pixels,
            classes=list(self.classes),
            imgsz=IMAGE_SIZE,
            conf=confidence_threshold,
            iou=IOU,
            device=DEVICE,
            rect=RECT,
            verbose=False,
        )
        if not isinstance(result, Results):
            raise ValueError("Модель вернула несовместимый формат результата.")
        boxes = result.boxes
        if boxes is None or tuple(result.orig_shape) != (
            image.height,
            image.width,
        ):
            raise ValueError(
                "Модель вернула несовместимый результат детекции."
            )

        detections = []
        for class_id, confidence, coords in zip(
            boxes.cls.tolist(),
            boxes.conf.tolist(),
            boxes.xyxy.tolist(),
            strict=True,
        ):
            if not all(map(isfinite, (class_id, confidence, *coords))):
                raise ValueError("Модель вернула некорректные числа.")
            if class_id not in self.classes or not 0 <= confidence <= 1:
                raise ValueError(
                    "Модель вернула неожиданный класс или оценку."
                )
            left, top, right, bottom = coords
            if not (
                0 <= left <= right <= image.width
                and 0 <= top <= bottom <= image.height
            ):
                raise ValueError("Рамка выходит за координаты исходного фото.")
            if (
                confidence >= confidence_threshold
                and left < right
                and top < bottom
            ):
                detections.append(
                    Detection(
                        self.classes[int(class_id)],
                        confidence,
                        (left, top, right, bottom),
                    )
                )
        return AnalysisResult(
            "ok",
            tuple(detections),
            supported_classes=tuple(sorted(self.classes.values())),
            confidence_threshold=confidence_threshold,
            weights_version=self.weights_version,
        )


def load_detector(weights: Path) -> FruitDetector:
    """Загрузить локальный .pt и проверить словарь классов и тип задачи."""
    if weights.suffix != ".pt" or not weights.is_file():
        raise ModelConfigurationError(
            "Укажите существующий локальный файл .pt в PYLEMOS_MODEL_WEIGHTS."
        )

    return _load_detector(weights, file_signature(weights))


@lru_cache(maxsize=1)
def _load_detector(weights: Path, signature: FileSignature) -> FruitDetector:
    try:
        from ultralytics import YOLO
    except ImportError as error:
        raise ModelConfigurationError(
            "Установите зависимости инференса из группы ml."
        ) from error

    try:
        # Снимок удерживает байты, соответствующие SHA-256, и даёт
        # Ultralytics существующий файл даже при замене исходного пути.
        with TemporaryDirectory(prefix="pylemos-weights-") as directory:
            local = Path(directory) / "checkpoint.pt"
            copyfile(weights, local)
            if file_signature(weights) != signature:
                raise OSError("Файл весов изменился во время загрузки.")
            with local.open("rb") as source:
                digest = file_digest(source, "sha256").hexdigest()
            model = YOLO(str(local))
        weights_version = f"sha256:{digest}"
        names = model.names
    except Exception as error:
        raise ModelConfigurationError(
            "Не удалось загрузить локальные веса Ultralytics."
        ) from error
    if model.task != "detect":
        raise ModelConfigurationError("Для анализа нужны веса задачи detect.")
    if not isinstance(names, dict) or any(
        not isinstance(index, int)
        or index < 0
        or not isinstance(name, str)
        or not name
        for index, name in names.items()
    ):
        raise ModelConfigurationError(
            "Веса содержат неверный словарь классов."
        )
    classes = {
        index: name for index, name in names.items() if name in TARGET_CLASSES
    }
    if not classes or len(set(classes.values())) != len(classes):
        raise ModelConfigurationError(
            "В весах отсутствуют однозначные метки целевых фруктов."
        )
    logger.info(
        "Веса %s, целевые классы %s", weights, sorted(classes.values())
    )
    missing = TARGET_CLASSES.difference(classes.values())
    if missing:
        logger.warning(
            "Веса %s не содержат классы %s", weights, sorted(missing)
        )
    return FruitDetector(model, classes, weights_version)


def analyze_rgb(
    image: Image.Image, confidence_threshold: float, weights: str | Path
) -> AnalysisResult:
    if not weights:
        return AnalysisResult(
            "unavailable",
            error=(
                "Выберите локальный файл весов или задайте "
                "PYLEMOS_MODEL_WEIGHTS."
            ),
            confidence_threshold=confidence_threshold,
        )
    try:
        # Ultralytics меняет внутреннее состояние предиктора на каждом вызове.
        with inference_lock:
            detector = load_detector(Path(weights).expanduser().resolve())
            return detector.predict(image, confidence_threshold)
    except ModelConfigurationError as error:
        logger.warning(
            "Ошибка конфигурации модели %s: %s",
            weights,
            error,
            exc_info=error.__cause__ is not None,
        )
        return AnalysisResult(
            "unavailable",
            error=str(error),
            confidence_threshold=confidence_threshold,
        )
    except Exception:
        logger.exception("Сбой инференса для весов %s", weights)
        return AnalysisResult(
            "unavailable",
            error="Ошибка при обработке фото моделью.",
            confidence_threshold=confidence_threshold,
        )
