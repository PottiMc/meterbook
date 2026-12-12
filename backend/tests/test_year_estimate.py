"""Year estimate for meters with less than a year of readings (set up in December: the calendar
year's projection is then only the rest of December)."""

from datetime import date, datetime

import pytest

from fastapi.testclient import TestClient

from meterbook.domain.model import Meter, MeterKind, Reading
from meterbook.domain.service import MeterStatistics
from meterbook.domain.setup import Setup
from meterbook.main import create_app

TODAY = date(2026, 12, 10)


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("METERBOOK_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("METERBOOK_STATIC_DIR", str(tmp_path / "no-frontend"))
    return TestClient(create_app(f"sqlite:///{tmp_path / 'test.sqlite'}"))


def _stats(*readings: tuple[datetime, float]) -> MeterStatistics:
    meter = Meter("1", MeterKind.HEAT_PUMP, "Wärmepumpe", "kWh", readings=[Reading(at, v) for at, v in readings])
    # 100 m², 2 persons, hot water by the heat pump: 100 * 15 + 2 * 400 = 2300 kWh a year
    return MeterStatistics([meter], [], "1", today=TODAY, setup=Setup(living_area=100, persons=2))


def test_single_reading_in_december_gets_a_whole_year():
    stats = _stats((datetime(2026, 12, 10, 13, 38), 2592))
    year = stats.bucket(date(2026, 1, 1), date(2026, 12, 31), "2026")
    assert year is not None and year.covered_from == date(2026, 12, 10)
    # the calendar year holds only 10.–31.12.
    assert year.consumption == 0
    # a heat pump uses more than an average day in December (typical year, no weather data here)
    assert 2300 / 365 * 22 < year.projected_consumption < 2300 / 365 * 22 * 2.2
    est = stats.year_estimate()
    assert est is not None
    assert est.start == date(2026, 12, 11) and est.end == date(2027, 12, 10)
    assert est.consumption == pytest.approx(2300)
    assert est.low < est.consumption < est.high


def test_overview_and_statistics_carry_the_year_estimate(client):
    today = date.today()
    if today.month == 1 and today.day == 1:
        pytest.skip("a reading on 1 January covers the whole year")
    prop = client.post("/api/properties", json={"title": "Neu", "living_area": 100, "household_size": 2}).json()["id"]
    meter = client.post(f"/api/properties/{prop}/meters",
                        json={"kind": "heat_pump", "name": "Wärmepumpe", "unit": "kWh"}).json()["id"]
    assert client.post(f"/api/meters/{meter}/readings",
                       json={"at": f"{today.isoformat()}T08:00:00", "value": 2592}).status_code == 201
    o = next(m for m in client.get(f"/api/properties/{prop}/overview").json() if m["meter_id"] == meter)
    assert o["covered_from"] == today.isoformat()
    est = o["year_estimate"]
    assert est is not None and est["consumption"] > o["projected_consumption"]
    stats = client.get(f"/api/meters/{meter}/statistics").json()
    assert stats["year_estimate"] == est


def test_no_year_estimate_with_a_year_of_readings():
    stats = _stats((datetime(2025, 11, 1), 1000), (datetime(2026, 12, 10), 4000))
    assert stats.year_estimate() is None
