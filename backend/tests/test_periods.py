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
