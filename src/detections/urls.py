"""Маршруты фруктового дневника и анализа фотографий."""

from django.contrib.auth.views import LoginView, LogoutView
from django.urls import URLPattern, path

from . import views

app_name = "detections"
urlpatterns: list[URLPattern] = [
    path("", views.today, name="today"),
    path("analyze/", views.analyze, name="analyze"),
    path("history/", views.history, name="history"),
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
        "history/<int:snack_id>/photo/", views.snack_photo, name="snack_photo"
    ),
    path(
        "history/<int:snack_id>/delete/",
        views.snack_delete,
        name="snack_delete",
    ),
]
