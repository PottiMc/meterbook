from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from meterbook.main import create_app

SAMPLE = Path(__file__).parent / "fixtures" / "ehwplus_sample.json"


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("METERBOOK_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("METERBOOK_STATIC_DIR", str(tmp_path / "no-frontend"))
    app = create_app(f"sqlite:///{tmp_path / 'test.sqlite'}")
    return TestClient(app)


@pytest.fixture
def imported(client):
    with SAMPLE.open("rb") as f:
        preview = client.post("/api/import/ehwplus/preview", files={"file": ("sample.json", f, "application/json")})
    assert preview.status_code == 200
    body = preview.json()
    assert body["summary"]["readings"] == 10  # one duplicate skipped
    commit = client.post("/api/import/ehwplus/commit", json={"token": body["token"]})
    assert commit.status_code == 200
    return commit.json()["property_id"]


def test_health(client):
    assert client.get("/api/health").json()["status"] == "ok"


def test_import_creates_meters_with_chain(client, imported):
    meters = client.get(f"/api/properties/{imported}/meters").json()
    assert len(meters) == 5
    new = next(m for m in meters if m["name"] == "Strom neu")
    old = next(m for m in meters if m["name"] == "Strom alt")
    assert old["successor_id"] == new["id"] and new["predecessor_id"] == old["id"]
    assert old["retired"] and not new["retired"]
    # retired meters are listed last
    assert meters[-1]["retired"]


def test_statistics_year_and_custom(client, imported):
    meters = client.get(f"/api/properties/{imported}/meters").json()
    new = next(m for m in meters if m["name"] == "Strom neu")
    stats = client.get(f"/api/meters/{new['id']}/statistics", params={"period": "year"}).json()
    assert len(stats["chain"]) == 2
    year = stats["buckets"][0]
    assert year["label"] == "2024" and year["consumption"] == pytest.approx(250)
    assert year["complete"] is False
    custom = client.get(
        f"/api/meters/{new['id']}/statistics",
        params={"period": "custom", "start": "2024-01-01", "end": "2024-01-10"},
    ).json()
    assert custom["buckets"][0]["consumption"] == pytest.approx(100)


def test_reading_crud(client, imported):
    meter_id = client.get(f"/api/properties/{imported}/meters").json()[0]["id"]
    created = client.post(f"/api/meters/{meter_id}/readings", json={"at": "2024-02-10T08:00:00", "value": 80})
    assert created.status_code == 201 and created.json()["source"] == "manual"
    rid = created.json()["id"]
    patched = client.patch(f"/api/readings/{rid}", json={"status": "review", "comment": "unsicher"})
    assert patched.json()["status"] == "review"
    assert client.delete(f"/api/readings/{rid}").status_code == 204


def test_contract_crud(client, imported):
    contracts = client.get(f"/api/properties/{imported}/contracts", params={"kind": "electricity"}).json()
    assert [c["name"] for c in contracts] == ["Versorger A", "Versorger B"]
    new = client.post(
        f"/api/properties/{imported}/contracts",
        json={"kind": "electricity", "name": "Versorger C", "start": "2024-02-01", "unit_price_ct": 28.5},
    )
    assert new.status_code == 201
    cid = new.json()["id"]
    body = new.json() | {"base_price": 150}
    assert client.put(f"/api/contracts/{cid}", json=body).json()["base_price"] == 150
    assert client.delete(f"/api/contracts/{cid}").status_code == 204



def test_contract_bonus_needs_a_start(client, imported):
    # without a start the contract runs since ever: a first-year or one-off bonus would never be credited
    url = f"/api/properties/{imported}/contracts"
    base = {"kind": "heat_pump", "name": "WP", "unit_price_ct": 19.49, "advance_amount": 170}
    assert client.post(url, json=base).status_code == 201  # without a term and bonus: fine
    for bonus in ({"bonus_first_year": 50}, {"bonus_percent": 5}, {"bonus_once": 50}):
        r = client.post(url, json=base | bonus)
        assert r.status_code == 422
        assert r.json()["detail_code"] in ("contract.bonus_needs_start", "contract.bonus_once_needs_date")
        assert client.post(url, json=base | bonus | {"start": "2026-12-01"}).status_code == 201
    assert client.post(url, json=base | {"bonus_once": 50, "bonus_once_date": "2027-01-15"}).status_code == 201

def test_commit_rejects_bad_token(client):
    assert client.post("/api/import/ehwplus/commit", json={"token": "../../etc"}).status_code == 400


def test_overview_and_heatmap(client, imported):
    overview = client.get(f"/api/properties/{imported}/overview").json()
    kinds = {m["meter_id"] for m in overview}
    meters = {m["id"]: m for m in client.get(f"/api/properties/{imported}/meters").json()}
    assert all(not meters[k]["retired"] for k in kinds)
    new = next(m for m in meters.values() if m["name"] == "Strom neu")
    heat = client.get(f"/api/meters/{new['id']}/heatmap").json()
    assert heat["years"][0]["year"] == 2024 and len(heat["years"][0]["months"]) == 12
    assert heat["years"][0]["months"][0]["state"] in ("actual", "partial")


def test_statistics_has_forecast_fields(client, imported):
    meters = client.get(f"/api/properties/{imported}/meters").json()
    new = next(m for m in meters if m["name"] == "Strom neu")
    stats = client.get(f"/api/meters/{new['id']}/statistics", params={"period": "contract"}).json()
    assert stats["forecast_enabled"] is True
    first = stats["buckets"][0]
    assert first["name"] == "Versorger A"
    for key in ("projected_costs", "advances_total", "forecast_costs", "days"):
        assert key in first


def test_heat_pump_submeter_settings(client, imported):
    meters = client.get(f"/api/properties/{imported}/meters").json()
    hp = next(m for m in meters if m["kind"] == "heat_pump")
    new = next(m for m in meters if m["name"] == "Strom neu")
    assert hp["parent_id"] == new["id"] and hp["tariff"] == "parent"
    stats = client.get(f"/api/meters/{hp['id']}/statistics").json()
    assert stats["billed_via_parent"] is True
    patched = client.patch(f"/api/meters/{hp['id']}", json={"tariff": "own", "parent_id": None}).json()
    assert patched["tariff"] == "own" and patched["parent_id"] is None
    assert client.patch(f"/api/meters/{hp['id']}", json={"tariff": "weird"}).status_code == 422


def test_excluded_contracts(client, imported):
    meters = client.get(f"/api/properties/{imported}/meters").json()
    new = next(m for m in meters if m["name"] == "Strom neu")
    contracts = client.get(f"/api/properties/{imported}/contracts", params={"kind": "electricity"}).json()
    patched = client.patch(f"/api/meters/{new['id']}", json={"excluded_contract_ids": [contracts[0]["id"]]}).json()
    assert patched["excluded_contract_ids"] == [contracts[0]["id"]]


def test_reimport_merges_instead_of_duplicating(client, imported):
    with SAMPLE.open("rb") as f:
        preview = client.post("/api/import/ehwplus/preview", files={"file": ("sample.json", f, "application/json")}).json()
    assert preview["existing_property_id"] == imported
    assert preview["merge"] == {"new_meters": 0, "new_readings": 0, "new_contracts": 0}
    commit = client.post("/api/import/ehwplus/commit", json={"token": preview["token"]}).json()
    assert commit["mode"] == "merge" and commit["property_id"] == imported and commit["readings"] == 0
    assert len(client.get("/api/properties").json()) == 1
    # explicit "new" still creates a second property
    with SAMPLE.open("rb") as f:
        preview = client.post("/api/import/ehwplus/preview", files={"file": ("sample.json", f, "application/json")}).json()
    assert client.post("/api/import/ehwplus/commit", json={"token": preview["token"], "mode": "new"}).json()["mode"] == "new"
    assert len(client.get("/api/properties").json()) == 2


def test_property_create_and_update(client):
    created = client.post("/api/properties", json={"title": "Wohnung", "household_size": 2})
    assert created.status_code == 201
    pid = created.json()["id"]
    body = created.json() | {"title": "Wohnung Stadt", "living_area": 80}
    updated = client.put(f"/api/properties/{pid}", json=body).json()
    assert updated["title"] == "Wohnung Stadt" and updated["living_area"] == 80


def test_delete_imported_property_and_import_again(client, imported):
    from meterbook import models

    db = client.app.state.db
    client.post(f"/api/properties/{imported}/exceptions",
                json={"start": "2024-07-01", "end": "2024-07-14", "label": "Urlaub", "kind": "holiday"})
    with db.sessionmaker() as session:
        session.add(models.Setting(key=f"weather.dwd_checked.{imported}", value="2024-01-01/2024-12-31"))
        session.commit()
    assert client.delete(f"/api/properties/{imported}").status_code == 204
    assert client.get("/api/properties").json() == []
    with db.sessionmaker() as session:
        assert session.get(models.Setting, f"weather.dwd_checked.{imported}") is None
        assert session.query(models.Meter).count() == 0
        assert session.query(models.Reading).count() == 0
        assert session.query(models.Contract).count() == 0
        assert session.query(models.ExceptionPeriod).count() == 0
    # the same EHW+ file can be imported again as a fresh property
    with SAMPLE.open("rb") as f:
        preview = client.post("/api/import/ehwplus/preview", files={"file": ("sample.json", f, "application/json")})
    commit = client.post("/api/import/ehwplus/commit", json={"token": preview.json()["token"]})
    assert commit.status_code == 200
    assert len(client.get(f"/api/properties/{commit.json()['property_id']}/meters").json()) == 5


def test_meter_links_are_validated(client, imported):
    meters = client.get(f"/api/properties/{imported}/meters").json()
    # a submeter needs the kind and unit of its main meter
    a = client.post(f"/api/properties/{imported}/meters", json={"kind": "electricity", "name": "Sub", "unit": "kWh"}).json()["id"]
    b = client.post(f"/api/properties/{imported}/meters", json={"kind": "electricity", "name": "Main", "unit": "kWh"}).json()["id"]
    water = next(m["id"] for m in meters if m["kind"] == "water_cold")
    assert client.patch(f"/api/meters/{a}", json={"parent_id": water}).status_code == 422
    other = client.post("/api/properties", json={"title": "Anderes"}).json()["id"]
    foreign = client.post(f"/api/properties/{other}/meters", json={"kind": "other", "name": "X", "unit": "km"}).json()["id"]
    assert client.patch(f"/api/meters/{a}", json={"parent_id": foreign}).status_code == 422
    assert client.patch(f"/api/meters/{a}", json={"parent_id": b}).status_code == 200
    assert client.patch(f"/api/meters/{b}", json={"parent_id": a}).status_code == 422  # cycle
    created = client.post(f"/api/properties/{imported}/meters",
                          json={"kind": "other", "name": "Y", "unit": "km", "parent_id": foreign})
    assert created.status_code == 422


def _meter(client, pid, name):
    return next(m for m in client.get(f"/api/properties/{pid}/meters").json() if m["name"] == name)


def test_virtual_meter_api(client, imported):
    new, hp = _meter(client, imported, "Strom neu"), _meter(client, imported, "Wärmepumpe")
    created = client.post(f"/api/properties/{imported}/meters",
                          json={"kind": "electricity", "name": "Haus ohne WP", "unit": "kWh",
                                "formula": f"[{new['id']}] - [{hp['id']}]"})
    assert created.status_code == 201
    stats = client.get(f"/api/meters/{created.json()['id']}/statistics").json()
    assert stats["is_ratio"] is False and stats["buckets"]
    bad = client.post(f"/api/properties/{imported}/meters",
                      json={"kind": "other", "name": "X", "unit": "", "formula": "[99999] / 2"})
    assert bad.status_code == 422
    self_ref = client.patch(f"/api/meters/{created.json()['id']}", json={"formula": f"[{created.json()['id']}]"})
    assert self_ref.status_code == 422


def test_reading_from_consumption(client, imported):
    new = _meter(client, imported, "Strom neu")
    r = client.post(f"/api/meters/{new['id']}/readings", json={"at": "2024-02-05T08:00:00", "consumption": 12.5})
    assert r.status_code == 201 and r.json()["value"] == pytest.approx(62.5)
    assert "consumption" in r.json()["comment"]
    assert client.post(f"/api/meters/{new['id']}/readings", json={"at": "2020-01-01T00:00:00", "consumption": 1}).status_code == 422
    assert client.post(f"/api/meters/{new['id']}/readings", json={"at": "2024-02-06T00:00:00"}).status_code == 422


def test_rooms_and_room_statistics(client, imported):
    rooms = client.get(f"/api/properties/{imported}/rooms").json()
    assert [r["name"] for r in rooms] == ["Keller"]
    room = client.post(f"/api/properties/{imported}/rooms", json={"name": "Garten", "area": 300}).json()
    water = _meter(client, imported, "Wasser")
    assert client.patch(f"/api/meters/{water['id']}", json={"room_id": room["id"]}).json()["room_id"] == room["id"]
    stats = client.get(f"/api/properties/{imported}/rooms/statistics",
                       params={"start": "2024-01-01", "end": "2024-01-31"}).json()
    garden = next(r for r in stats if r["name"] == "Garten")
    assert garden["kinds"][0]["kind"] == "water_cold" and garden["kinds"][0]["consumption"] == pytest.approx(3)
    assert any(r["name"] == "No room" for r in stats)


def test_exception_periods_show_in_buckets(client, imported):
    new = _meter(client, imported, "Strom neu")
    e = client.post(f"/api/properties/{imported}/exceptions",
                    json={"start": "2024-01-05", "end": "2024-01-08", "label": "Urlaub", "kind": "holiday"})
    assert e.status_code == 201
    stats = client.get(f"/api/meters/{new['id']}/statistics", params={"period": "month"}).json()
    assert stats["buckets"][0]["exceptions"] == [
        {"label": "Urlaub", "kind": "holiday", "start": "2024-01-05", "end": "2024-01-08"}]
    assert client.post(f"/api/properties/{imported}/exceptions",
                       json={"start": "2024-02-05", "end": "2024-01-08", "label": "x"}).status_code == 422
    assert client.delete(f"/api/exceptions/{e.json()['id']}").status_code == 204


def test_contract_price_changes_roundtrip(client, imported):
    body = {"kind": "electricity", "name": "Mit Änderung", "start": "2024-03-01", "unit_price_ct": 30,
            "advance_skip_months": [12], "price_changes": [{"valid_from": "2024-06-01", "unit_price_ct": 33}]}
    created = client.post(f"/api/properties/{imported}/contracts", json=body).json()
    assert created["price_changes"] == [{"valid_from": "2024-06-01", "unit_price_ct": 33.0, "unit_price_nt_ct": None,
                                         "base_price": None, "waste_water_price_ct": None,
                                         "waste_water_base_price": None, "advance_amount": None,
                                         "tax_rate": None, "waste_water_advance_amount": None,
                                         "power_price": None, "credit_yearly": None, "register_prices": None}]
    assert created["advance_skip_months"] == [12]
    updated = client.put(f"/api/contracts/{created['id']}", json=created | {"price_changes": []}).json()
    assert updated["price_changes"] == []


def test_water_price_change_with_waste_water_and_advance(client, imported):
    body = {"kind": "water_cold", "name": "Wasser", "start": "2024-01-01", "unit_price_ct": 200,
            "waste_water_price_ct": 355, "advance_amount": 100, "advance_period_months": 2,
            "price_changes": [{"valid_from": "2025-01-01", "waste_water_price_ct": 410, "waste_water_base_price": 120,
                               "advance_amount": 130}]}
    created = client.post(f"/api/properties/{imported}/contracts", json=body)
    assert created.status_code == 201
    change = created.json()["price_changes"][0]
    assert (change["waste_water_price_ct"], change["waste_water_base_price"], change["advance_amount"]) == (410, 120, 130)
    only_advance = body | {"price_changes": [{"valid_from": "2025-03-01", "advance_amount": 90}]}
    assert client.post(f"/api/properties/{imported}/contracts", json=only_advance).status_code == 201


def test_overview_has_cost_details(client, imported):
    overview = client.get(f"/api/properties/{imported}/overview").json()
    assert overview and "costs_detail" in overview[0] and overview[0]["per_m2"] is not None


def test_virtual_meter_has_no_advances_or_readings(client, imported):
    new, hp = _meter(client, imported, "Strom neu"), _meter(client, imported, "Wärmepumpe")
    v = client.post(f"/api/properties/{imported}/meters",
                    json={"kind": "electricity", "name": "Haus", "unit": "kWh",
                          "formula": f"[{new['id']}] - [{hp['id']}]"}).json()
    stats = client.get(f"/api/meters/{v['id']}/statistics").json()
    assert all(b["advances_total"] == 0 and b["costs"]["base"] == 0 for b in stats["buckets"])
    assert client.post(f"/api/meters/{v['id']}/readings", json={"at": "2024-01-02T00:00:00", "value": 1}).status_code == 422


def test_garden_meter_and_contract_checks(client, imported):
    new = _meter(client, imported, "Strom neu")
    assert client.patch(f"/api/meters/{new['id']}", json={"waste_water_exempt": True}).status_code == 422
    bad = {"kind": "electricity", "name": "X", "start": "2024-03-01", "price_changes": [{"valid_from": "2024-02-01", "unit_price_ct": 1}]}
    assert client.post(f"/api/properties/{imported}/contracts", json=bad).status_code == 422
    empty = bad | {"price_changes": [{"valid_from": "2024-05-01"}]}
    assert client.post(f"/api/properties/{imported}/contracts", json=empty).status_code == 422


def test_reading_batch_and_plausibility_hints(client, imported):
    new = _meter(client, imported, "Strom neu")
    water = _meter(client, imported, "Wasser")
    out = client.post("/api/readings/batch", json={"at": "2024-02-01T08:00:00", "items": [
        {"meter_id": new["id"], "consumption": 5},
        {"meter_id": water["id"], "value": 50},  # lower than 103 m³
        {"meter_id": 99999, "value": 1},
    ]}).json()
    assert out[0]["ok"] and out[0]["reading"]["value"] == pytest.approx(55)
    assert out[1]["ok"] and any("drops" in w for w in out[1]["reading"]["warnings"])
    assert out[2]["ok"] is False


def test_overview_months(client, imported):
    overview = client.get(f"/api/properties/{imported}/overview").json()
    assert all(len(m["months"]) == 12 and len(m["months_previous"]) == 12 for m in overview)


@pytest.mark.parametrize("params", [
    {"period": "custom", "start": "1900-01-01", "end": "9999-12-31"},
    {"period": "year", "start": "0001-01-01", "end": "2024-12-31"},
])
def test_statistics_refuse_dates_outside_the_possible_range(client, imported, params):
    """Years like 9999 ran the day-by-day series for half a minute and then failed with 500."""
    meter = client.get(f"/api/properties/{imported}/meters").json()[0]["id"]
    for url, query in [(f"/api/meters/{meter}/statistics", params),
                       (f"/api/properties/{imported}/rooms/statistics", {"start": params["start"], "end": params["end"]}),
                       (f"/api/properties/{imported}/weather", {"start": params["start"], "end": params["end"]})]:
        r = client.get(url, params=query)
        assert r.status_code == 422 and r.json()["detail_code"] == "error.date_out_of_range", (url, r.text[:200])


def test_numbers_too_large_for_the_database_are_refused(client, imported):
    """Whole numbers past 64 bits failed with 500 when they reached SQLite."""
    huge = 2**63
    assert client.get(f"/api/properties/{huge}").status_code == 422
    assert client.put(f"/api/properties/{imported}", json={"title": "H", "household_size": huge}).status_code == 422
    r = client.post("/api/readings/batch", json={"at": "2024-01-01T00:00:00", "items": [{"meter_id": huge, "value": 1}]})
    assert r.status_code == 422
    assert client.get(f"/api/properties/{imported}").json()["household_size"] != huge


@pytest.mark.parametrize("extra", [
    {"advance_period_months": 1e6},  # the advance schedule overflowed: statistics answered 500 for good
    {"waste_water_advance_amount": 5, "waste_water_advance_period_months": 1e6},
    {"advance_day": -3},
    {"waste_water_advance_amount": 5, "waste_water_advance_day": 40},
])
def test_contracts_with_impossible_advance_schedules_are_refused(client, extra):
    prop = client.post("/api/properties", json={"title": "H"}).json()["id"]
    meter = client.post(f"/api/properties/{prop}/meters", json={"kind": "water_cold", "name": "W", "unit": "m³"}).json()["id"]
    client.post(f"/api/meters/{meter}/readings", json={"at": "2024-01-01T00:00:00", "value": 1})
    client.post(f"/api/meters/{meter}/readings", json={"at": "2025-06-01T00:00:00", "value": 100})
    body = {"kind": "water_cold", "name": "C", "start": "2024-01-01", "unit_price_ct": 300, "advance_amount": 50, **extra}
    assert client.post(f"/api/properties/{prop}/contracts", json=body).status_code == 422
    assert client.get(f"/api/meters/{meter}/statistics").status_code == 200
