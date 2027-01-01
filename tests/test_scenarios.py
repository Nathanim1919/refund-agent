"""Run every scenario in db/scenarios.json against the real local database.

Needs Postgres:  docker compose up -d
The sample data is rebuilt first, so these tests erase the local database.
"""

import json
from pathlib import Path

import psycopg
import pytest

from db import seed
from refund_agent.evaluate import evaluate

SCENARIOS = json.loads(Path(seed.__file__).with_name("scenarios.json").read_text())


@pytest.fixture(scope="module")
def conn():
    seed.rebuild()
    with psycopg.connect(seed.DATABASE_URL) as connection:
        yield connection


@pytest.mark.parametrize("scenario", SCENARIOS, ids=lambda s: s["id"])
def test_scenario(conn, scenario):
    result = evaluate(conn, scenario["customer"], scenario["units"], seed.NOW)

    assert result["decision"] == scenario["expected"]
    assert set(result["reasons"]) == set(scenario["rules"])
    if "excluded" in scenario:
        assert result["excluded"] == scenario["excluded"]


def test_unknown_item_looks_like_someone_elses(conn):
    result = evaluate(conn, "ruth", ["unit_does_not_exist"], seed.NOW)
    assert (result["decision"], result["reasons"]) == ("DENY", ["not_your_order"])


def test_same_item_twice_counts_once(conn):
    unit = "unit_hana_headphones"
    result = evaluate(conn, "hana", [unit, unit], seed.NOW)
    assert (result["unit_ids"], result["request_cents"]) == ([unit], 4000)


def test_bad_items_are_dropped_and_good_ones_continue(conn):
    result = evaluate(conn, "hana", ["unit_hana_headphones", "unit_ruth_book"], seed.NOW)
    assert result["decision"] == "AUTO_REFUND"
    assert result["unit_ids"] == ["unit_hana_headphones"]
    assert result["excluded"] == {"unit_ruth_book": "not_your_order"}


def test_undelivered_item_goes_to_a_human(conn):
    with conn.transaction(force_rollback=True):
        conn.execute("UPDATE orders SET delivered_at = NULL WHERE id = 'ord_hana'")
        result = evaluate(conn, "hana", ["unit_hana_headphones"], seed.NOW)
    assert (result["decision"], result["reasons"]) == ("HUMAN", ["not_delivered"])
