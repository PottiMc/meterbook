"""Names of a second Meterbook instance in Home Assistant."""

from __future__ import annotations

from meterbook.ha import reminders, statistics_import
from meterbook.instance import display_name, ha_prefix


def test_default_instance_keeps_the_usual_names(monkeypatch):
    monkeypatch.delenv("METERBOOK_INSTANCE", raising=False)
    assert ha_prefix() == "meterbook"
    assert display_name() == "Meterbook"
    assert statistics_import.statistic_id(5, "costs") == "meterbook:meter_5_costs"
    assert reminders.tag(2) == "meterbook_reminder_2"


def test_beta_instance_gets_its_own_names(monkeypatch):
    monkeypatch.setenv("METERBOOK_INSTANCE", " Beta ")
    assert ha_prefix() == "meterbook_beta"
    assert display_name() == "Meterbook Beta"
    assert statistics_import.statistic_id(5, "consumption") == "meterbook_beta:meter_5_consumption"
    assert reminders.tag(2) == "meterbook_beta_reminder_2"


def test_odd_characters_are_normalized(monkeypatch):
    monkeypatch.setenv("METERBOOK_INSTANCE", "Test-2!")
    assert ha_prefix() == "meterbook_test_2"
