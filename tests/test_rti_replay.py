from dataclasses import replace
from datetime import timedelta

import pytest

from scripts.check_rti_replay import main, reference_deliveries, scenario_time
from src.fabric.rti_replay import Delivery, WindowResult, replay


def test_reference_replay(capsys):
    assert main() == 0
    assert "VALIDÉ" in capsys.readouterr().out


def test_snapshot_is_order_independent():
    deliveries = reference_deliveries()
    final = scenario_time("10:12:00")
    expected = [
        WindowResult(scenario_time("10:00:00"), 2, 5_000, 1, 1, 1, 1, True),
        WindowResult(scenario_time("10:05:00"), 1, 4_999, 0, 0, 0, 0, False),
    ]
    assert replay(iter(deliveries), as_of=final) == expected
    assert replay(reversed(deliveries), as_of=final) == expected


def test_future_delivery_does_not_create_a_window():
    delivery = reference_deliveries()[5]
    assert replay([delivery], as_of=scenario_time("10:05:04")) == []
    assert replay([delivery], as_of=delivery.received_at) == [
        WindowResult(scenario_time("10:05:00"), 1, 4_999, 0, 0, 0, 0, False),
    ]


def test_late_conflicting_delivery_at_exact_closure_cannot_change_total():
    original = reference_deliveries()[0]
    closing = scenario_time("10:07:00")
    original = replace(original, event=replace(original.event, amount_cents=5_000))
    late = Delivery(replace(original.event, amount_cents=6_000), closing)
    assert replay([original, late], as_of=closing) == [
        WindowResult(scenario_time("10:00:00"), 1, 5_000, 0, 0, 0, 1, True),
    ]


def test_window_seen_only_through_a_late_delivery():
    late = reference_deliveries()[-1]
    assert replay([late], as_of=late.received_at) == [
        WindowResult(scenario_time("10:00:00"), 0, 0, 0, 0, 0, 1, False),
    ]


@pytest.mark.parametrize("field,change", [
    ("seq", lambda event: event.seq + 10),
    ("sale_date", lambda event: event.sale_date + timedelta(days=1)),
    ("status", lambda event: "CANCELLED"),
    ("amount_cents", lambda event: event.amount_cents + 1),
    ("event_time", lambda event: event.event_time + timedelta(seconds=1)),
])
def test_conflicting_content_excludes_all_copies(field, change):
    original, duplicate, *_ = reference_deliveries()
    conflicting_event = replace(original.event, **{field: change(original.event)})
    conflicting = Delivery(conflicting_event, scenario_time("10:00:40"))
    expected = [WindowResult(scenario_time("10:00:00"), 0, 0, 0, 0, 1, 0, False)]
    assert replay([duplicate, conflicting, original], as_of=scenario_time("10:07:00")) == expected


def test_naive_instants_are_refused():
    original = reference_deliveries()[0]
    naive = original.received_at.replace(tzinfo=None)
    with pytest.raises(ValueError, match="UTC"):
        replace(original, received_at=naive)
    with pytest.raises(ValueError, match="UTC"):
        replace(original.event, event_time=naive)
    with pytest.raises(ValueError, match="UTC"):
        replay([original], as_of=naive)
