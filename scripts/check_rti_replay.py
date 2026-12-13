"""Rejoue le jeu de référence DE-07 et vérifie les décisions aux bornes."""

from dataclasses import replace
from datetime import UTC, date, datetime, time

from src.fabric.rti_replay import Delivery, SaleEvent, WindowResult, replay


_SCENARIO_DATE = date(2026, 1, 3)


def scenario_time(clock: str) -> datetime:
    return datetime.combine(_SCENARIO_DATE, time.fromisoformat(clock), UTC)


def reference_deliveries() -> tuple[Delivery, ...]:
    return tuple(
        Delivery(
            SaleEvent(f"e{seq:02}", seq, _SCENARIO_DATE, status, cents, scenario_time(occurred)),
            scenario_time(received),
        )
        for seq, occurred, received, status, cents in (
            (1, "10:00:10", "10:00:20", "PAID", 2_000),
            (1, "10:00:10", "10:00:30", "PAID", 2_000),
            (5, "10:03:00", "10:03:10", "PAID", 8_000),
            (5, "10:03:00", "10:03:15", "PAID", 8_001),
            (3, "10:04:59", "10:05:00", "CANCELLED", 9_000),
            (6, "10:05:00", "10:05:05", "PAID", 4_999),
            (2, "10:01:00", "10:05:40", "PAID", 3_000),
            (4, "10:02:00", "10:07:01", "PAID", 10_000),
        )
    )


def main() -> int:
    deliveries = reference_deliveries()
    first = WindowResult(scenario_time("10:00:00"), 2, 5_000, 1, 1, 1, 0, False)
    second = WindowResult(scenario_time("10:05:00"), 1, 4_999, 0, 0, 0, 0, False)
    closed = replace(first, alert=True)
    final = replace(closed, late_count=1)
    for clock, expected in (
        ("10:06:59", [first, second]),
        ("10:07:00", [closed, second]),
        ("10:07:01", [final, second]),
        ("10:12:00", [final, second]),
    ):
        results = replay(deliveries, as_of=scenario_time(clock))
        if results != expected:
            raise SystemExit(f"Résultat du rejeu inattendu à {clock} UTC.")
        for window in results:
            print(
                f"À {clock} UTC · fenêtre {window.window_start:%H:%M} "
                f"· {window.paid_count} ventes payées · {window.paid_cents} centimes "
                f"· annulations {window.cancelled_count} · doublons {window.duplicate_count} "
                f"· conflits {window.conflict_count} · retards {window.late_count} "
                f"· alerte {'oui' if window.alert else 'non'}"
            )
    print("VALIDÉ · fenêtres et décisions du rejeu DE-07")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
