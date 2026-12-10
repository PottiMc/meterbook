"""Water: a separate advance for the waste water, on the drinking water's dates or on its own."""

from datetime import date, datetime

import pytest
from fastapi.testclient import TestClient

from meterbook.domain.advances import advances_in_range, due_dates, payments_per_year
from meterbook.domain.model import Contract, Meter, MeterKind, PriceChange, Reading
from meterbook.domain.periods import Period
from meterbook.domain.service import MeterStatistics
from meterbook.main import create_app

W = MeterKind.WATER_COLD


def _water(**kw) -> Contract:
    return Contract(W, "Stadtwerke", key="w", start=date(2026, 1, 1), unit_price_ct=200, tax_rate=0.07,
                    base_price=60, waste_water_price_ct=300, waste_water_base_price=48,
                    advance_amount=20, **kw)


def test_waste_water_advance_shares_the_drinking_water_dates():
    c = _water(waste_water_advance_amount=30)
    assert due_dates(c, date(2026, 12, 31), "waste_water") == due_dates(c, date(2026, 12, 31))
    payments = advances_in_range([c], date(2026, 1, 1), date(2026, 12, 31), "waste_water")
    assert sum(a for _, a in payments) == pytest.approx(360)
    assert payments_per_year(c, "waste_water") == 12


def test_waste_water_advance_on_its_own_dates():
    # the municipality collects quarterly on the 15th
    c = _water(waste_water_advance_amount=90, waste_water_advance_period_months=3, waste_water_advance_day=15,
               waste_water_advance_first_due=date(2026, 2, 15), advance_skip_months=(12,))
    assert due_dates(c, date(2026, 12, 31), "waste_water") == [
        date(2026, 2, 15), date(2026, 5, 15), date(2026, 8, 15), date(2026, 11, 15)]
    assert payments_per_year(c, "waste_water") == 4
    assert len(due_dates(c, date(2026, 12, 31))) == 11  # the drinking water keeps its skipped month


def test_waste_water_advance_follows_price_changes():
    c = _water(waste_water_advance_amount=30,
               price_changes=(PriceChange(date(2026, 7, 1), waste_water_advance_amount=40),))
    payments = advances_in_range([c], date(2026, 1, 1), date(2026, 12, 31), "waste_water")
    assert sum(a for _, a in payments) == pytest.approx(6 * 30 + 6 * 40)


def test_contract_without_waste_water_advance_has_no_second_stream():
    c = _water()
    assert due_dates(c, date(2026, 12, 31), "waste_water") == []


def _stats(contract: Contract, today: date = date(2026, 12, 31)) -> MeterStatistics:
    # 100 m³ in the year
    m = Meter("1", W, "Kaltwasser", "m³",
              readings=[Reading(datetime(2026, 1, 1), 0), Reading(datetime(2026, 12, 31, 23, 59, 59), 100)])
    return MeterStatistics([m], [contract], "1", today=today)


def test_year_bucket_splits_advances_and_recommendations():
    st = _stats(_water(waste_water_advance_amount=30))
    year = st.bucket(date(2026, 1, 1), date(2026, 12, 31), "2026", period=Period.YEAR)
    assert year.advances_total == pytest.approx(12 * 20 + 12 * 30)
    assert year.waste_water_advances_total == pytest.approx(360)
    assert year.waste_water_advance_amount == 30
    waste = year.projected_waste_water_costs
    assert waste == pytest.approx(100 * 3 + 48, rel=0.01)
    assert year.recommended_waste_water_advance == pytest.approx(waste / 12)
    assert year.recommended_advance == pytest.approx((year.projected_costs - waste) / 12)
    assert year.balance == pytest.approx(600 - year.projected_costs)


def test_without_separate_advance_the_recommendation_covers_everything():
    st = _stats(_water())
    year = st.bucket(date(2026, 1, 1), date(2026, 12, 31), "2026", period=Period.YEAR)
    assert year.waste_water_advances_total == 0 and year.recommended_waste_water_advance is None
    assert year.recommended_advance == pytest.approx(year.projected_costs / 12)


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("METERBOOK_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("METERBOOK_STATIC_DIR", str(tmp_path / "no-frontend"))
    return TestClient(create_app(f"sqlite:///{tmp_path / 'test.sqlite'}"))


def test_contract_api_keeps_the_waste_water_advance(client):
    prop = client.post("/api/properties", json={"title": "Haus"}).json()["id"]
    body = {"kind": "water_cold", "name": "Wasser", "start": "2026-01-01", "advance_amount": 20,
            "waste_water_advance_amount": 90, "waste_water_advance_period_months": 3,
            "waste_water_advance_day": 15, "waste_water_advance_first_due": "2026-02-15",
            "price_changes": [{"valid_from": "2026-07-01", "waste_water_advance_amount": 100}]}
    created = client.post(f"/api/properties/{prop}/contracts", json=body)
    assert created.status_code == 201, created.text
    out = client.get(f"/api/contracts/{created.json()['id']}").json()
    assert out["waste_water_advance_amount"] == 90
    assert out["waste_water_advance_period_months"] == 3
    assert out["waste_water_advance_first_due"] == "2026-02-15"
    assert out["price_changes"][0]["waste_water_advance_amount"] == 100
