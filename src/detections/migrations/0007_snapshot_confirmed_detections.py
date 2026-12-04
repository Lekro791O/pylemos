"""Зафиксировать детекции, сохранённые при прежнем пороге YOLO."""

from collections import Counter

from django.db import migrations

FRUITS = frozenset({"apple", "banana", "pear", "orange"})
LEGACY_THRESHOLD = 0.25


def add_snapshots(apps, schema_editor):
    Entry = apps.get_model("detections", "DiaryEntry")
    entries = Entry.objects.using(schema_editor.connection.alias)
    batch = []
    source = entries.filter(composition_source="model").only("analysis_result")
    for entry in source.order_by("pk").iterator(chunk_size=500):
        result = entry.analysis_result
        if not isinstance(result, dict):
            continue
        detections = result.get("detections")
        if (
            not isinstance(detections, list)
            or result.get("status", "ok") != "ok"
            or "confirmed_counts" in result
        ):
            continue
        counts = Counter()
        for item in detections:
            if not isinstance(item, dict):
                continue
            fruit, confidence = item.get("class_name"), item.get("confidence")
            if (
                isinstance(fruit, str)
                and fruit in FRUITS
                and type(confidence) in {int, float}
                and LEGACY_THRESHOLD <= confidence <= 1
            ):
                counts[fruit] += 1
        entry.analysis_result = {
            **result,
            "status": "ok",
            "confidence_threshold": LEGACY_THRESHOLD,
            "weights_version": None,
            "confirmed_counts": dict(counts),
        }
        batch.append(entry)
        if len(batch) == 500:
            entries.bulk_update(batch, ["analysis_result"])
            batch.clear()
    if batch:
        entries.bulk_update(batch, ["analysis_result"])


class Migration(migrations.Migration):
    dependencies = [
        ("detections", "0006_diaryentry_analysis_result_diaryentry_annotation")
    ]
    operations = [migrations.RunPython(add_snapshots, migrations.RunPython.noop)]
