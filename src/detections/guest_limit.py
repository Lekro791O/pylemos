"""Лимит гостевого анализа в общей для веб-процессов базе."""

from datetime import UTC, datetime
from ipaddress import ip_address

from django.conf import settings
from django.db.models import F
from django.http import HttpRequest
from django.utils import timezone
from django.utils.crypto import salted_hmac

from .models import GuestAnalysisWindow

WINDOW_SECONDS = 600


def reserve_guest_analysis(request: HttpRequest) -> int:
    """Вернуть 0 при допуске или число секунд до следующего окна."""
    remote = request.META.get("REMOTE_ADDR", "")
    if settings.TRUST_PROXY_HEADERS:
        remote = request.META.get("HTTP_X_REAL_IP", remote)
    try:
        address = str(ip_address(remote))
    except ValueError:
        address = "unknown"
    now = int(timezone.now().timestamp())
    start = now - now % WINDOW_SECONDS
    end = start + WINDOW_SECONDS
    key = salted_hmac(
        "guest-analysis-window", f"{start}:{address}", algorithm="sha256"
    ).hexdigest()
    GuestAnalysisWindow.objects.get_or_create(
        key=key, defaults={"expires_at": datetime.fromtimestamp(end, UTC)}
    )
    allowed = GuestAnalysisWindow.objects.filter(
        key=key,
        count__lt=settings.GUEST_ANALYSIS_LIMIT,
    ).update(count=F("count") + 1)
    return 0 if allowed else end - now
