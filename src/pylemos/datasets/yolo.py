"""Чтение размеченной выборки YOLO для оценки детектора."""

from collections.abc import Iterator
from hashlib import file_digest
from math import isfinite
from pathlib import Path

from PIL import Image

from .voc import IMAGE_SUFFIXES

Box = tuple[float, float, float, float]


def labeled_images(dataset: Path) -> Iterator[tuple[Path, Path]]:
    images = dataset / "images"
    labels = dataset / "labels"
    if not images.is_dir() or not labels.is_dir():
        raise ValueError(f"Ожидались каталоги images и labels: {dataset}")
    paths = sorted(
        path
        for path in images.iterdir()
        if path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES
    )
    if not paths or len({path.stem for path in paths}) != len(paths):
        raise ValueError(
            "Нужны изображения с уникальными именами без расширения."
        )
    expected = {f"{path.stem}.txt" for path in paths}
    if {
        path.name for path in labels.glob("*.txt") if path.is_file()
    } != expected:
        raise ValueError(
            "Для каждого изображения нужен отдельный файл разметки."
        )
    for path in paths:
        yield path, labels / f"{path.stem}.txt"


def read_boxes(
    photo: Path,
    label: Path,
    classes: tuple[str, ...],
) -> dict[str, list[Box]]:
    """Перевести YOLO cx,cy,w,h из долей размера в пиксели xyxy."""
    with Image.open(photo, formats=("JPEG", "PNG")) as image:
        width, height = image.size
    boxes: dict[str, list[Box]] = {name: [] for name in classes}
    for number, line in enumerate(
        label.read_text(encoding="utf-8").splitlines(), 1
    ):
        if not line.strip():
            continue
        try:
            class_id, *coordinates = line.split()
            index = int(class_id)
            if not 0 <= index < len(classes):
                raise ValueError
            cx, cy, w, h = map(float, coordinates)
            left, right = cx - w / 2, cx + w / 2
            top, bottom = cy - h / 2, cy + h / 2
            # Округление нормализованных значений даёт погрешность до 1e-6.
            if (
                not all(map(isfinite, (cx, cy, w, h)))
                or not -1e-6 <= left < right <= 1 + 1e-6
                or not -1e-6 <= top < bottom <= 1 + 1e-6
            ):
                raise ValueError
        except ValueError as error:
            raise ValueError(
                f"Некорректная рамка YOLO в {label}:{number}"
            ) from error
        boxes[classes[index]].append(
            (
                max(0, left) * width,
                max(0, top) * height,
                min(1, right) * width,
                min(1, bottom) * height,
            )
        )
    return boxes


def file_sha256(path: Path) -> str:
    with path.open("rb") as source:
        return file_digest(source, "sha256").hexdigest()
