"""Удаление просроченных черновиков и связанных файлов."""

from django.core.management.base import BaseCommand
from django.utils import timezone

from detections.models import AnalysisDraft, GuestAnalysisWindow


class Command(BaseCommand):
    help = "Удалить просроченные черновики анализа и их фотографии."

    def handle(self, *args: object, **options: object) -> None:
        now = timezone.now()
        expired = AnalysisDraft.objects.filter(expires_at__lte=now)
        GuestAnalysisWindow.objects.filter(expires_at__lte=now).delete()
        while draft_ids := list(expired.values_list("pk", flat=True)[:100]):
            expired.filter(pk__in=draft_ids).delete()
