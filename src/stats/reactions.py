"""Однократные реакции на сохранение новых результатов."""

from detections.models import DiaryEntry

from .achievements import Achievement, achievements
from .models import AchievementNotice
from .queries import confirmed_days, monday


def earned(card: Achievement) -> bool:
    if card.weekly:
        return card.progress == card.target
    return card.opened is not None


def record_reactions(snack: DiaryEntry) -> None:
    """Зафиксировать реакции в транзакции сохранения перекуса.

    Галерея пересчитывается после удаления, а показанная реакция остаётся
    отмеченной. Для недельного правила отметка относится к одной неделе.
    """
    day = snack.day
    before = achievements(confirmed_days(snack.owner, exclude=snack), day)
    after = achievements(confirmed_days(snack.owner), day)
    for old, card in zip(before, after, strict=True):
        if not earned(old) and earned(card):
            key = f"{card.key}:{monday(day)}" if card.weekly else card.key
            AchievementNotice.objects.get_or_create(
                owner=snack.owner,
                key=key,
                defaults={"snack": snack, "reaction": card.reaction},
            )


def take_reactions(snack: DiaryEntry) -> list[str]:
    """Показать реакцию только один раз и только владельцу записи."""
    pending = AchievementNotice.objects.filter(
        owner=snack.owner, snack=snack
    ).order_by("pk")
    return [
        notice.reaction
        for notice in pending
        if pending.filter(pk=notice.pk).update(snack=None)
    ]
