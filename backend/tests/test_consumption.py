from datetime import date, datetime

import pytest

from meterbook.domain.consumption import daily_consumption
from meterbook.domain.model import Direction, Reading


def r(ts: str, value: float) -> Reading:
    return Reading(datetime.fromisoformat(ts), value)


def test_linear_spread_over_days():
    s = daily_consumption([r("2024-01-01T12:00", 0), r("2024-01-03T12:00", 20)])
    assert s.values[date(2024, 1, 1)] == pytest.approx(5)
    assert s.values[date(2024, 1, 2)] == pytest.approx(10)
    assert s.values[date(2024, 1, 3)] == pytest.approx(5)
    assert s.total(date(2024, 1, 1), date(2024, 1, 3)) == pytest.approx(20)


def test_unsorted_input_is_sorted():
    s = daily_consumption([r("2024-01-03T00:00", 30), r("2024-01-01T00:00", 10)])
    assert sum(s.values.values()) == pytest.approx(20)
    assert s.first == datetime(2024, 1, 1)


def test_meter_swap_with_same_timestamp_keeps_old_consumption():
    readings = [
        r("2023-06-10T12:00", 41200),
        r("2023-07-15T12:00", 0),
        r("2023-07-15T12:00", 41725),
        r("2023-07-19T12:00", 56),
    ]
    s = daily_consumption(readings)
    assert sum(s.values.values()) == pytest.approx(525 + 56)
    assert [a.kind for a in s.anomalies] == ["swap"]


def test_large_drop_is_reset_counted_from_zero():
    s = daily_consumption([r("2024-01-01T00:00", 400), r("2024-01-02T00:00", 410), r("2024-01-03T00:00", 5)])
    assert sum(s.values.values()) == pytest.approx(15)
    assert s.anomalies[0].kind == "reset"


def test_small_drop_is_correction_without_negative_consumption():
    s = daily_consumption(
        [r("2024-01-01T00:00", 213), r("2024-01-02T00:00", 211), r("2024-01-03T00:00", 215)]
    )
    assert sum(s.values.values()) == pytest.approx(2)  # only above the old maximum
    assert all(v >= 0 for v in s.values.values())
    assert s.anomalies[0].kind == "decrease"


def test_individual_values_and_share():
    s = daily_consumption(
        [r("2024-01-01T08:00", 3), r("2024-01-01T20:00", 2)], direction=Direction.INDIVIDUAL, share=0.5
    )
    assert s.values == {date(2024, 1, 1): pytest.approx(2.5)}


def test_falling_level_gauge_with_refill():
    s = daily_consumption(
        [r("2024-01-01T00:00", 1000), r("2024-01-02T00:00", 900), r("2024-01-03T00:00", 1500), r("2024-01-04T00:00", 1450)],
        direction=Direction.FALLING,
    )
    assert sum(s.values.values()) == pytest.approx(150)
    assert s.anomalies[0].kind == "refill"


def test_empty_readings():
    s = daily_consumption([])
    assert s.values == {} and s.first is None


def test_falling_refill_at_one_time_does_not_depend_on_the_input_order():
    # level before and after the refill entered at the same time, the higher value first
    s = daily_consumption(
        [r("2024-01-01T00:00", 1000), r("2024-02-01T00:00", 1500), r("2024-02-01T00:00", 400),
         r("2024-03-01T00:00", 1200)],
        direction=Direction.FALLING,
    )
    assert sum(s.values.values()) == pytest.approx(600 + 300)
    assert [a.kind for a in s.anomalies] == ["refill"]


def test_negative_readings_are_no_meter_reset():
    # a net meter that may run backwards and is below zero: -10 → -15 is 5 less, not a reset to -15
    s = daily_consumption([r("2024-01-01T00:00", -10), r("2024-01-02T00:00", -15), r("2024-01-03T00:00", -12)],
                          allow_negative=True)
    assert s.values[date(2024, 1, 1)] == pytest.approx(-5)
    assert s.values[date(2024, 1, 2)] == pytest.approx(3)
    assert not s.anomalies
    # without negative consumption a drop below zero is a decrease, never negative consumption
    s = daily_consumption([r("2024-01-01T00:00", 5), r("2024-01-02T00:00", -1)])
    assert all(v >= 0 for v in s.values.values())
    assert s.anomalies[0].kind == "decrease"
