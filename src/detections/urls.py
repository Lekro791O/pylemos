"""Маршруты фруктового дневника и анализа фотографий."""

from django.urls import URLPattern, path

from . import views

app_name = "detections"
urlpatterns: list[URLPattern] = [path("", views.today, name="today")]
