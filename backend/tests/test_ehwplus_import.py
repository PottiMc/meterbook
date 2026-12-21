from datetime import date
from pathlib import Path

import pytest

from meterbook.domain.model import MeterKind
from meterbook.domain.statistics import chain, chain_series, range_result
from meterbook.importers import ehwplus

SAMPLE = Path(__file__).parent / "fixtures" / "ehwplus_sample.json"


@pytest.fixture
def result():
    return ehwplus.parse(SAMPLE.read_text(encoding="utf-8"))


def meter(result, key):
    return next(m for m in result.meters if m.key == key)


def test_summary_and_duplicates(result):
    s = result.summary()
    assert s["meters"] == 5 and s["contracts"] == 4
    assert result.skipped_duplicates == 1
    assert result.property.title == "Testhaus"
    assert result.property.rooms == ["Keller"]


def test_water_and_gas_litres_converted_to_m3(result):
    water = meter(result, "water")
    assert water.unit == "m³"
    assert [r.value for r in water.readings] == [100.0, 103.0]
    gas = meter(result, "gas")
    assert gas.readings[0].value == 5000.0
    assert gas.energy_factor == pytest.approx(11 * 0.95)


def test_water_prices_converted_to_m3(result):
    c = next(c for c in result.contracts if c.key == "c-water")
    assert c.unit_price_ct == pytest.approx(500)
    assert c.waste_water_price_ct == pytest.approx(200)
    assert c.end is None


def test_gas_price_stays_per_kwh(result):
    c = next(c for c in result.contracts if c.key == "c-gas")
    assert c.unit_price_ct == pytest.approx(10)


def test_meter_chain_and_kinds(result):
    assert meter(result, "el-old").successor_key == "el-new"
    assert meter(result, "el-old").retired
    assert meter(result, "hp").kind == MeterKind.HEAT_PUMP
    assert [m.key for m in chain(result.meters, "el-new")] == ["el-old", "el-new"]


def test_price_cap_and_net_price(result):
    c = next(c for c in result.contracts if c.key == "c-el-2")
    assert c.price_cap is not None and c.price_cap.contingent == 3660
    assert c.unit_price_gross_ct == pytest.approx(30)


def test_warnings(result):
    text = "\n".join(result.warnings)
    assert "litres to m³" in text
    assert "Gas günstig" in text and "very low" in text
    assert "Wärmepumpe" in text and "submeter of “Strom neu”" in text


def test_heat_pump_without_own_tariff_becomes_submeter(result):
    hp = meter(result, "hp")
    assert hp.parent_key == "el-new" and hp.tariff == "parent"


def test_statistics_over_chain(result):
    meters = chain(result.meters, "el-new")
    series = chain_series(meters)
    r = range_result(series, meters[-1], result.contracts, date(2024, 1, 1), date(2024, 1, 30))
    assert r.consumption == pytest.approx(250)
    # Jan 1–19: A (30 ct, 120 €/a); Jan 20–25: B (25 ct net +20% = 30 ct, cap 10 kWh/day at 20 ct,
    # 120 €/a); from Jan 26 B keeps running
    assert r.costs.base == pytest.approx(30 * 120 / 366)


def test_rejects_other_files():
    with pytest.raises(ValueError):
        ehwplus.parse("{}")


def test_bonus_without_contract_start_is_named():
    warnings: list[str] = []
    ehwplus._contract({"name": "Neukunde", "contractType": "ELECTRICITY", "bonusFirstYear": 100}, False, warnings)
    assert any(getattr(w, "code", None) == "ehw.bonus_no_start" for w in warnings)


def _mutated(path, value):
    import copy
    import json as _json

    data = copy.deepcopy(_json.loads(SAMPLE_BYTES()))
    target = data
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    return _json.dumps(data).encode()


def SAMPLE_BYTES():
    return (Path(__file__).parent / "fixtures" / "ehwplus_sample.json").read_bytes()


@pytest.mark.parametrize(("path", "value"), [
    (("counters", 0, "entries", "entries", 0, "date"), "0001-01-01T00:00:00"),  # broke every statistic later
    (("counters", 0, "entries", "entries", 0, "date"), "9999-12-31T00:00:00"),
    (("counters", 0, "entries", "entries", 0, "value"), "NaN"),  # stored as NULL: the commit failed
    (("counters", 0, "entries", "entries", 0, "value"), "1e999"),
    (("counters", 0, "counterName"), -1),
    (("counters", 0, "uuid"), 17),
    (("counters", 0, "excludedContracts"), [{"a": 1}]),
    (("currency",), True),
    (("title",), 1000000),
    (("contracts", 0, "uuid"), 10**25),
    (("contracts", 0, "name"), ["x"]),
    (("contracts", 0, "contractStartTime"), "0001-01-01T00:00:00"),
    (("livingAreaInQm",), "big"),
    (("houseHoldSize",), 10**25),
    (("counters", 0, "uuid"), None),
    (("contracts", 0, "pricePerUnitInCentsRaw"), "NaN"),
    (("contracts", 0, "advancePaymentData"), {"amount": 50, "periodInMonths": 10**25}),
])
def test_damaged_files_are_refused_not_crashed(tmp_path, monkeypatch, path, value):
    from fastapi.testclient import TestClient

    from meterbook.main import create_app

    monkeypatch.setenv("METERBOOK_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("METERBOOK_STATIC_DIR", str(tmp_path / "none"))
    client = TestClient(create_app(f"sqlite:///{tmp_path / 't.sqlite'}", run_scheduler=False))
    r = client.post("/api/import/ehwplus/preview", files={"file": ("x.json", _mutated(path, value), "application/json")})
    assert r.status_code == 422 and r.json()["detail_code"] == "import.unreadable", r.text[:300]


def test_deeply_nested_file_is_refused():
    with pytest.raises(ValueError):
        ehwplus.parse(b'{"counters": ' + b"[" * 100_000 + b"]" * 100_000 + b"}")
