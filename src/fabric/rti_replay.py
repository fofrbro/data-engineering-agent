"""Calcule les fenêtres du scénario DE-07 avec une horloge explicite."""

from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta


_WINDOW_MINUTES = 5
_WINDOW = timedelta(minutes=_WINDOW_MINUTES)
_GRACE = timedelta(minutes=2)
_ALERT_THRESHOLD_CENTS = 5_000


def _require_utc(moment: datetime) -> None:
    if moment.utcoffset() != timedelta(0):
        raise ValueError("Les horodatages du rejeu doivent être en UTC.")


@dataclass(frozen=True)
class SaleEvent:
    event_id: str
    seq: int
    sale_date: date
    status: str
    amount_cents: int
    event_time: datetime

    def __post_init__(self) -> None:
        _require_utc(self.event_time)
        if self.status not in ("PAID", "CANCELLED"):
            raise ValueError("Statut de vente invalide pour le rejeu.")
        if type(self.amount_cents) is not int or not 0 <= self.amount_cents <= 1_000_000_000:
            raise ValueError("Montant de vente invalide pour le rejeu.")


@dataclass(frozen=True)
class Delivery:
    event: SaleEvent
    received_at: datetime

    def __post_init__(self) -> None:
        _require_utc(self.received_at)


@dataclass(frozen=True)
class WindowResult:
    window_start: datetime
    paid_count: int
    paid_cents: int
    cancelled_count: int
    duplicate_count: int
    conflict_count: int
    late_count: int
    alert: bool


@dataclass
class _WindowDeliveries:
    eligible: dict[str, Counter[SaleEvent]] = field(default_factory=lambda: defaultdict(Counter))
    late_count: int = 0

    def summarize(self, start: datetime, as_of: datetime) -> WindowResult:
        paid_count = paid_cents = cancelled = duplicates = conflicts = 0
        for copies in self.eligible.values():
            if len(copies) > 1:
                conflicts += 1
                continue
            event, occurrences = next(iter(copies.items()))
            duplicates += occurrences - 1
            if event.status == "PAID":
                paid_count += 1
                paid_cents += event.amount_cents
            else:
                cancelled += 1
        alert = as_of >= start + _WINDOW + _GRACE and paid_cents >= _ALERT_THRESHOLD_CENTS
        return WindowResult(start, paid_count, paid_cents, cancelled, duplicates, conflicts, self.late_count, alert)


def replay(deliveries: Iterable[Delivery], *, as_of: datetime) -> list[WindowResult]:
    """Évalue les livraisons connues à as_of pour un seul producteur synthétique."""

    _require_utc(as_of)
    windows: dict[datetime, _WindowDeliveries] = defaultdict(_WindowDeliveries)
    for delivery in deliveries:
        if delivery.received_at > as_of:
            continue
        event = delivery.event
        start = event.event_time.replace(
            minute=event.event_time.minute // _WINDOW_MINUTES * _WINDOW_MINUTES,
            second=0, microsecond=0,
        )
        window = windows[start]
        if delivery.received_at >= start + _WINDOW + _GRACE:
            window.late_count += 1
        else:
            window.eligible[event.event_id][event] += 1
    return [windows[start].summarize(start, as_of) for start in sorted(windows)]
