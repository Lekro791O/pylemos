"""Маршруты фруктового дневника и анализа фотографий."""

from django.contrib.auth.views import LoginView, LogoutView
from django.urls import URLPattern, path

from . import views

app_name = "detections"
urlpatterns: list[URLPattern] = [
    path("", views.today, name="today"),
    path("analyze/", views.analyze, name="analyze"),
    path(
        "analyze/<uuid:draft_id>/annotation/",
        views.draft_annotation,
        name="draft_annotation",
    ),
    path("history/", views.history, name="history"),
    path("history/export/", views.diary_export, name="diary_export"),
    path(
        "history/export/csv/",
        views.diary_export,
        {"export_format": "csv"},
        name="diary_export_csv",
    ),
    path(
        "history/demo/<int:snack_id>/",
        views.demo_snack_detail,
        name="demo_snack_detail",
    ),
    path("accounts/register/", views.register, name="register"),
    path(
        "accounts/login/",
        LoginView.as_view(
            template_name="detections/account.html",
            extra_context={"heading": "Вход", "action": "Войти"},
        ),
        name="login",
    ),
    path("accounts/logout/", LogoutView.as_view(), name="logout"),
    path("history/<int:snack_id>/", views.snack_detail, name="snack_detail"),
    path(
        "history/<int:snack_id>/export/",
        views.snack_export,
        name="snack_export",
    ),
    path(
        "history/<int:snack_id>/export/csv/",
        views.snack_export,
        {"export_format": "csv"},
        name="snack_export_csv",
    ),
    path(
        "history/<int:snack_id>/photo/", views.snack_photo, name="snack_photo"
    ),
    path(
        "history/<int:snack_id>/thumbnail/",
        views.snack_thumbnail,
        name="snack_thumbnail",
    ),
    path(
        "history/<int:snack_id>/annotation/",
        views.snack_photo,
        {"annotated": True},
        name="snack_annotation",
    ),
    path(
        "history/<int:snack_id>/delete/",
        views.snack_delete,
        name="snack_delete",
    ),
]
