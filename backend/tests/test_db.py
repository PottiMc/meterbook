import sqlite3

from meterbook.db import Database


def test_missing_columns_are_added(tmp_path):
    path = tmp_path / "old.sqlite"
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE meter (id INTEGER PRIMARY KEY, property_id INTEGER, kind VARCHAR, name VARCHAR, unit VARCHAR)")
    con.commit()
    con.close()
    Database(f"sqlite:///{path}").create_all()
    cols = {row[1] for row in sqlite3.connect(path).execute("PRAGMA table_info(meter)")}
    assert {"tariff", "parent_id", "successor_id"} <= cols
