"""Представления фруктового дневника и анализа фотографий."""

from django.http import HttpRequest, HttpResponse
from django.shortcuts import render

from .today_preview import preview_context


def today(request: HttpRequest) -> HttpResponse:
    """Показать прототип дневника с выбранным набором записей."""
    context = preview_context(empty=request.GET.get("preview") == "empty")
    return render(request, "detections/today.html", context)
