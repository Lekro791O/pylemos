"""Преобразование разметки Pascal VOC в формат детекции YOLO."""

from __future__ import annotations

import argparse
import json
import shutil
import xml.etree.ElementTree as ET
from pathlib import Path

from PIL import Image


CLASS_NAMES = ("apple", "banana", "pear", "orange")
CLASS_IDS = {name: index for index, name in enumerate(CLASS_NAMES)}
SOURCE_SPLITS = {"train": "train", "test": "val"}
IMAGE_SUFFIXES = (".jpg", ".jpeg", ".png")


def _find_image(annotation_path: Path, image_dir: Path) -> Path:
    """Находит фото по имени из XML или по имени XML-файла."""
    root = ET.parse(annotation_path).getroot()
    filename = root.findtext("filename")
    candidates = [image_dir / Path(filename).name] if filename else []
    candidates.extend(
        annotation_path.with_suffix(suffix) for suffix in IMAGE_SUFFIXES
    )
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    raise FileNotFoundError(f"Фото для разметки не найдено: {annotation_path}")


def _convert_annotation(annotation_path: Path, image_path: Path) -> list[str]:
    """Преобразует рамки VOC в нормализованные строки YOLO."""
    root = ET.parse(annotation_path).getroot()
    with Image.open(image_path) as image:
        image_width, image_height = image.size

    rows = []
    for object_node in root.findall("object"):
        class_name = (object_node.findtext("name") or "").strip().lower()
        if class_name not in CLASS_IDS:
            raise ValueError(
                f"Неизвестный класс {class_name!r} в {annotation_path}"
            )
        box = object_node.find("bndbox")
        if box is None:
            raise ValueError(f"У объекта нет рамки: {annotation_path}")
        x_min = float(box.findtext("xmin", "0"))
        y_min = float(box.findtext("ymin", "0"))
        x_max = float(box.findtext("xmax", "0"))
        y_max = float(box.findtext("ymax", "0"))
        x_min = min(max(x_min, 0), image_width)
        x_max = min(max(x_max, 0), image_width)
        y_min = min(max(y_min, 0), image_height)
        y_max = min(max(y_max, 0), image_height)
        if x_max <= x_min or y_max <= y_min:
            raise ValueError(f"Пустая рамка объекта: {annotation_path}")

        center_x = (x_min + x_max) / (2 * image_width)
        center_y = (y_min + y_max) / (2 * image_height)
        width = (x_max - x_min) / image_width
        height = (y_max - y_min) / image_height
        rows.append(
            f"{CLASS_IDS[class_name]} {center_x:.6f} {center_y:.6f} "
            f"{width:.6f} {height:.6f}"
        )
    return rows


def convert_voc_dataset(source_dir: Path, output_dir: Path) -> None:
    """Копирует фото и преобразует train/test из VOC в YOLO.

    Публичный test сохраняется как val для первичной проверки. Для отчёта
    хакатона проверочную выборку нужно заменить собственными фотографиями.
    """
    source_dir = source_dir.resolve()
    output_dir = output_dir.resolve()
    for source_split, output_split in SOURCE_SPLITS.items():
        image_dir = source_dir / source_split
        if not image_dir.is_dir():
            raise FileNotFoundError(f"Нет папки выборки: {image_dir}")
        output_images = output_dir / "images" / output_split
        output_labels = output_dir / "labels" / output_split
        output_images.mkdir(parents=True, exist_ok=True)
        output_labels.mkdir(parents=True, exist_ok=True)

        annotations = sorted(image_dir.glob("*.xml"))
        if not annotations:
            raise FileNotFoundError(f"XML-разметка не найдена: {image_dir}")
        for annotation_path in annotations:
            image_path = _find_image(annotation_path, image_dir)
            rows = _convert_annotation(annotation_path, image_path)
            output_image = output_images / image_path.name
            shutil.copy2(image_path, output_image)
            label_path = output_labels / f"{image_path.stem}.txt"
            label_path.write_text("\n".join(rows), encoding="utf-8")

    yaml_path = output_dir / "data.yaml"
    names = "\n".join(
        f"  {index}: {name}" for index, name in enumerate(CLASS_NAMES)
    )
    yaml_path.write_text(
        f"path: {json.dumps(str(output_dir), ensure_ascii=False)}\n"
        "train: images/train\n"
        "val: images/val\n\n"
        f"names:\n{names}\n",
        encoding="utf-8",
    )


def main() -> None:
    """Запускает преобразование через командную строку."""
    parser = argparse.ArgumentParser(
        description="Преобразовать Pascal VOC в набор данных YOLO."
    )
    parser.add_argument(
        "--source",
        type=Path,
        default=Path("data/raw/kaggle-fruits"),
        help="Папка с train/test и XML-файлами.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("data/fruits-kaggle"),
        help="Куда сохранить подготовленный набор.",
    )
    arguments = parser.parse_args()
    convert_voc_dataset(arguments.source, arguments.output)
    print(f"YOLO-датасет создан: {arguments.output.resolve()}")


if __name__ == "__main__":
    main()
