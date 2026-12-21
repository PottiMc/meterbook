from datetime import date

from meterbook.domain.model import Contract, MeterKind
from meterbook.domain.periods import Period, buckets


def test_year_buckets_cover_whole_years():
    b = buckets(Period.YEAR, date(2022, 5, 3), date(2024, 1, 2))
    assert [x[2] for x in b] == ["2022", "2023", "2024"]
    assert b[0][0] == date(2022, 1, 1) and b[-1][1] == date(2024, 12, 31)


def test_month_buckets_handle_month_lengths():
    b = buckets(Period.MONTH, date(2024, 1, 15), date(2024, 3, 1))
    assert [(x[0], x[1]) for x in b] == [
        (date(2024, 1, 1), date(2024, 1, 31)),
        (date(2024, 2, 1), date(2024, 2, 29)),
        (date(2024, 3, 1), date(2024, 3, 31)),
    ]
    assert b[-1][2] == "03/2024"


def test_week_buckets_start_on_monday():
    b = buckets(Period.WEEK, date(2024, 1, 3), date(2024, 1, 10))
    assert b[0][0] == date(2024, 1, 1) and b[0][2] == "CW 01/2024"
    assert len(b) == 2


def test_day_and_custom_buckets():
    assert len(buckets(Period.DAY, date(2024, 2, 27), date(2024, 3, 1))) == 4
    assert buckets(Period.CUSTOM, date(2024, 1, 1), date(2024, 6, 30)) == [
        (date(2024, 1, 1), date(2024, 6, 30), "2024-01-01 – 2024-06-30")
    ]


def test_contract_buckets_in_range():
    contracts = [
        Contract(MeterKind.ELECTRICITY, "B", start=date(2024, 1, 1), end=date(2024, 12, 31)),
        Contract(MeterKind.ELECTRICITY, "A", start=date(2023, 1, 1), end=date(2023, 12, 31)),
        Contract(MeterKind.ELECTRICITY, "Alt", start=date(2020, 1, 1), end=date(2020, 12, 31)),
    ]
    b = buckets(Period.CONTRACT, date(2023, 3, 1), date(2024, 5, 1), contracts)
    assert [x[2].split(" ")[0] for x in b] == ["A", "B"]


def test_contract_with_only_an_end_renews_by_years():
    # minimum term until 31.12.2025, start unknown: it renews for a year, whatever range is asked for
    c = Contract(MeterKind.ELECTRICITY, "A", end=date(2025, 12, 31))
    for range_start in (date(2023, 4, 10), date(2025, 6, 1)):
        b = buckets(Period.CONTRACT, range_start, date(2027, 6, 30), [c])
        assert [(x[0], x[1]) for x in b] == [
            (range_start, date(2025, 12, 31)),
            (date(2026, 1, 1), date(2026, 12, 31)),
            (date(2027, 1, 1), date(2027, 12, 31)),
        ]


def test_open_ended_contract_is_split_into_contract_years():
    # from 01.03.2019 without an end: one period per contract year, the current one runs to its end
    c = Contract(MeterKind.ELECTRICITY, "A", start=date(2019, 3, 1))
    b = buckets(Period.CONTRACT, date(2019, 3, 1), date(2026, 12, 31), [c])
    assert [(x[0], x[1]) for x in b] == [
        (date(2019 + k, 3, 1), date(2020 + k, 2, 28 if (2020 + k) % 4 else 29)) for k in range(8)
    ]
    assert b[0][2].code == "period.contract"


def test_open_ended_contract_is_cut_by_its_successor():
    a = Contract(MeterKind.ELECTRICITY, "A", start=date(2020, 7, 1))
    b = Contract(MeterKind.ELECTRICITY, "B", start=date(2022, 10, 1), end=date(2023, 9, 30))
    result = buckets(Period.CONTRACT, date(2020, 7, 1), date(2023, 6, 30), [a, b])
    assert [(x[0], x[1]) for x in result] == [
        (date(2020, 7, 1), date(2021, 6, 30)),
        (date(2021, 7, 1), date(2022, 6, 30)),
        (date(2022, 7, 1), date(2022, 9, 30)),
        (date(2022, 10, 1), date(2023, 9, 30)),
    ]


def test_open_ended_contract_years_only_inside_the_range():
    c = Contract(MeterKind.ELECTRICITY, "A", start=date(2018, 1, 15))
    # the range of one day (e.g. the first reading) gives the contract year around it
    assert [(x[0], x[1]) for x in buckets(Period.CONTRACT, date(2024, 5, 3), date(2024, 5, 3), [c])] == [
        (date(2024, 1, 15), date(2025, 1, 14))
    ]


def test_open_ended_contract_from_29_february_keeps_its_years():
    c = Contract(MeterKind.ELECTRICITY, "A", start=date(2024, 2, 29))
    b = buckets(Period.CONTRACT, date(2024, 2, 29), date(2026, 3, 1), [c])
    assert [(x[0], x[1]) for x in b] == [
        (date(2024, 2, 29), date(2025, 2, 27)),
        (date(2025, 2, 28), date(2026, 2, 27)),
        (date(2026, 2, 28), date(2027, 2, 27)),
    ]


def test_meter_with_open_ended_contract_shows_contract_years():
    from datetime import datetime, timedelta

    from meterbook.domain.model import Meter, Reading
    from meterbook.domain.service import MeterStatistics

    start = datetime(2021, 4, 1)
    readings = [Reading(start + timedelta(days=d), d * 10.0) for d in range(0, 2000, 30)]
    m = Meter("m", MeterKind.ELECTRICITY, "Strom", "kWh", readings=readings)
    c = Contract(MeterKind.ELECTRICITY, "A", start=date(2021, 4, 1), unit_price_ct=30, tax_rate=0,
                 advance_amount=90, advance_day=1)
    stats = MeterStatistics([m], [c], "m", today=date(2026, 9, 20))
    result = stats.buckets(Period.CONTRACT)
    assert [(b.start, b.end) for b in result] == [
        (date(2021 + k, 4, 1), date(2022 + k, 3, 31)) for k in range(6)
    ]
    # every contract year counts its twelve advances, the current one is projected to its end
    assert all(b.advances_total == 12 * 90 for b in result)
    current = result[-1]
    assert current.start <= date(2026, 9, 20) <= current.end and current.forecast_consumption > 0
