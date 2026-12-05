"""Чтение метаданных локального чекпойнта без десериализации модели."""

from dataclasses import dataclass
from functools import lru_cache
from hashlib import file_digest
from pathlib import Path
from pickletools import genops
from zipfile import BadZipFile, ZipFile

TARGET_CLASSES = frozenset({"apple", "banana", "pear", "orange"})
FileSignature = tuple[int, int, int, int, int]
MAX_METADATA_BYTES = 16 * 1024 * 1024
STRING_OPS = {"BINUNICODE", "SHORT_BINUNICODE", "BINUNICODE8", "UNICODE"}
MEMO_WRITES = {"BINPUT", "LONG_BINPUT", "MEMOIZE", "PUT"}


@dataclass(frozen=True)
class WeightMetadata:
    sha256: str
    task: str | None
    target_classes: tuple[str, ...] | None


def file_signature(path: Path) -> FileSignature:
    info = path.stat()
    return (
        info.st_dev,
        info.st_ino,
        info.st_size,
        info.st_mtime_ns,
        info.st_ctime_ns,
    )


@lru_cache(maxsize=32)
def inspect_weights(path: Path, signature: FileSignature) -> WeightMetadata:
    """Извлечь литералы из ZIP-чекпойнта PyTorch без выполнения pickle."""
    with path.open("rb") as source:
        digest = file_digest(source, "sha256").hexdigest()
    task, classes = None, None
    try:
        with ZipFile(path) as archive:
            members = [
                info
                for info in archive.infolist()
                if info.filename.endswith("/data.pkl")
            ]
            if (
                len(members) == 1
                and members[0].file_size <= MAX_METADATA_BYTES
            ):
                with archive.open(members[0]) as source:
                    task, classes = _read_literals(
                        source.read(MAX_METADATA_BYTES + 1)
                    )
    except (BadZipFile, EOFError, ValueError, UnicodeError, RuntimeError):
        pass
    if file_signature(path) != signature:
        raise OSError("Файл весов изменился во время чтения.")
    return WeightMetadata(digest, task, classes)


def _read_literals(
    data: bytes,
) -> tuple[str | None, tuple[str, ...] | None]:
    # Читаем только словарь names и строку task штатного формата Ultralytics.
    # Если структура другая, админка сообщает, что метаданные неизвестны.
    tokens = [
        (opcode.name, value)
        for opcode, value, _ in genops(data)
        if opcode.name not in MEMO_WRITES
    ]
    names = []
    tasks = set()
    for index, (op, value) in enumerate(tokens[:-1]):
        if op not in STRING_OPS:
            continue
        next_op, next_value = tokens[index + 1]
        if value == "task" and next_op in STRING_OPS:
            tasks.add(next_value)
        if value == "names" and next_op == "EMPTY_DICT":
            start = index + 2
            multiple = tokens[start][0] == "MARK"
            start += multiple
            labels = []
            while start + 1 < len(tokens):
                key_op, key = tokens[start]
                label_op, label = tokens[start + 1]
                if key_op not in {"BININT", "BININT1", "BININT2", "INT"}:
                    break
                if not isinstance(key, int) or label_op not in STRING_OPS:
                    break
                labels.append(label)
                start += 2
            end = "SETITEMS" if multiple else "SETITEM"
            if labels and start < len(tokens) and tokens[start][0] == end:
                names.append(
                    tuple(sorted(TARGET_CLASSES.intersection(labels)))
                )
    task = tasks.pop() if len(tasks) == 1 else None
    return task, names[0] if len(names) == 1 else None
