__all__ = ()

from pathlib import Path

from django.http import HttpRequest
from django.urls import Resolver404, resolve
from django.utils.translation import gettext_lazy as _
from environs import Env


BASE_DIR = Path(__file__).resolve().parent.parent

env = Env()
env.read_env(BASE_DIR.parent / ".env")

PUBLIC = env.bool("DJANGO_PUBLIC", default=False)
DEBUG = not PUBLIC and env.bool("DJANGO_DEBUG", default=True)
SECRET_KEY = (
    env.str("DJANGO_SECRET_KEY", default="django-insecure-pylemos-local")
    if DEBUG
    else env.str("DJANGO_SECRET_KEY")
)
ALLOWED_HOSTS = env.list(
    "DJANGO_ALLOWED_HOSTS", default=[] if DEBUG else ["127.0.0.1"]
)

TRUST_PROXY_HEADERS = PUBLIC and env.bool(
    "DJANGO_TRUST_PROXY_HEADERS", default=False
)
if PUBLIC:
    ALLOWED_HOSTS = env.list("DJANGO_ALLOWED_HOSTS")
    SECURE_SSL_REDIRECT = True
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = env.int("DJANGO_HSTS_SECONDS", default=31536000)
    SECURE_HSTS_INCLUDE_SUBDOMAINS = env.bool(
        "DJANGO_HSTS_INCLUDE_SUBDOMAINS", default=False
    )
    SECURE_HSTS_PRELOAD = env.bool("DJANGO_HSTS_PRELOAD", default=False)
    CSRF_TRUSTED_ORIGINS: list[str] = env.list(
        "DJANGO_CSRF_TRUSTED_ORIGINS", default=[]
    )
    if TRUST_PROXY_HEADERS:
        SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

GUEST_ANALYSIS_LIMIT = env.int("PYLEMOS_GUEST_ANALYSIS_LIMIT", default=10)

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    #
    "tinymce",
    "sorl.thumbnail",
    # apps
    "core",
    "detections.apps.DetectionsConfig",
    "stats",
    #
    "rest_framework",
    "corsheaders",
    "solo.apps.SoloAppConfig",
    "django_cleanup.apps.CleanupConfig",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]


def show_debug_toolbar(request: HttpRequest) -> bool:
    """Отключить панель отладки на странице визуального ревью."""
    from debug_toolbar.middleware import show_toolbar

    try:
        match = resolve(request.path_info)
    except Resolver404:
        return show_toolbar(request)
    return match.namespace not in {"detections", "stats"} and show_toolbar(
        request
    )


if DEBUG:
    INSTALLED_APPS.insert(-1, "debug_toolbar")
    MIDDLEWARE.insert(1, "debug_toolbar.middleware.DebugToolbarMiddleware")
    INTERNAL_IPS = ["127.0.0.1", "::1"]
    DEBUG_TOOLBAR_CONFIG = {
        "SHOW_TOOLBAR_CALLBACK": show_debug_toolbar,
        # Стандартный show_toolbar учитывает DEBUG, в том числе в тестах.
        "IS_RUNNING_TESTS": False,
    }

CORS_ALLOWED_ORIGINS: list[str] = env.list(
    "DJANGO_CORS_ALLOWED_ORIGINS", default=[]
)

ROOT_URLCONF = "web.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "web.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": (
            "django.contrib.auth.password_validation"
            ".UserAttributeSimilarityValidator"
        ),
    },
    {
        "NAME": (
            "django.contrib.auth.password_validation.MinimumLengthValidator"
        ),
    },
    {
        "NAME": (
            "django.contrib.auth.password_validation.CommonPasswordValidator"
        ),
    },
    {
        "NAME": (
            "django.contrib.auth.password_validation.NumericPasswordValidator"
        ),
    },
]


LOGIN_URL = "detections:login"
LOGIN_REDIRECT_URL = "detections:history"
LOGOUT_REDIRECT_URL = "detections:today"

USE_I18N = True
LANGUAGE_CODE = "ru"

LOCALE_PATHS = [
    (BASE_DIR / "locale"),
]

LANGUAGES = [
    ("en", _("English")),
    ("ru", _("Russian")),
]

USE_TZ = True
TIME_ZONE = "Europe/Moscow"

STATIC_ROOT = BASE_DIR / "staticfiles"
STATIC_URL = "/static/"

STATICFILES_DIRS = [
    BASE_DIR / "static_dev",
]

MEDIA_ROOT = BASE_DIR / "media"
MEDIA_URL = "/media/"


DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
