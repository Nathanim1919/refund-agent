"""Saving and paying refunds. Rebuilds the local database before each test."""

from concurrent.futures import ThreadPoolExecutor

import psycopg
import pytest

from db import seed
from refund_agent.payments import FakeProvider
from refund_agent.refunds import create_request, pay, retry_stuck

HANA = ("hana", ["unit_hana_headphones"])
DAWIT = ("dawit", ["unit_dawit_headphones"])
MUGS = [f"unit_tigist_mug_{n}" for n in range(1, 5)]


def connect():
    # autocommit: each "with conn.transaction()" block is really saved at its end.
    return psycopg.connect(seed.DATABASE_URL, autocommit=True)


@pytest.fixture
def conn():
    seed.rebuild()
    with connect() as connection:
        yield connection


def create(conn, customer, units):
    return create_request(conn, customer, units, "Arrived broken", seed.NOW)


def history(conn, request_id):
    rows = conn.execute(
        "SELECT to_status FROM refund_events WHERE request_id = %s ORDER BY id", (request_id,)
    )
    return [row[0] for row in rows]


def test_decision_is_saved(conn):
    assert create(conn, *HANA)["status"] == "APPROVED"
    assert create(conn, *DAWIT)["status"] == "PENDING_REVIEW"
    assert create(conn, "ruth", ["unit_hana_headphones"])["status"] == "DENIED"


def test_one_request_has_one_first_event(conn):
    request = create(conn, "tigist", MUGS)
    assert history(conn, request["request_id"]) == ["APPROVED"]


def test_denied_attempt_is_kept_in_history(conn):
    request = create(conn, "ruth", ["unit_hana_headphones"])
    assert history(conn, request["request_id"]) == ["DENIED"]


def test_same_item_cannot_be_requested_twice(conn):
    create(conn, *HANA)
    second = create(conn, *HANA)
    assert (second["status"], second["reasons"]) == ("DENIED", ["refund_in_progress"])


def test_requests_at_the_same_moment_cannot_all_be_automatic(conn):
    def one(unit):
        with connect() as c:
            return create(c, "tigist", [unit])["status"]

    with ThreadPoolExecutor(4) as pool:
        statuses = sorted(pool.map(one, MUGS))
    assert statuses == ["APPROVED"] + ["PENDING_REVIEW"] * 3


def test_paying_records_every_step(conn):
    request_id = create(conn, *HANA)["request_id"]
    bank = FakeProvider()
    assert pay(conn, bank, request_id, seed.NOW) is True
    assert bank.refunds[request_id]["amount_cents"] == 4000
    assert history(conn, request_id) == ["APPROVED", "EXECUTING", "SUCCEEDED"]


def test_ten_clicks_pay_once(conn):
    request_id = create(conn, *HANA)["request_id"]
    bank = FakeProvider()

    def click(_):
        with connect() as c:
            return pay(c, bank, request_id, seed.NOW)

    with ThreadPoolExecutor(10) as pool:
        results = list(pool.map(click, range(10)))
    assert results.count(True) == 1
    assert len(bank.refunds) == 1


def test_pending_request_cannot_be_paid(conn):
    request_id = create(conn, *DAWIT)["request_id"]
    bank = FakeProvider()
    assert pay(conn, bank, request_id, seed.NOW) is False
    assert bank.refunds == {}


class CrashingProvider(FakeProvider):
    """Crashes before or after the money moves. Our code cannot tell which."""

    def __init__(self, *, paid_first):
        super().__init__()
        self.paid_first = paid_first
        self.broken = True

    def refund(self, key, amount_cents):
        if not self.broken:
            return super().refund(key, amount_cents)
        if self.paid_first:
            super().refund(key, amount_cents)
        raise ConnectionError("crashed")


@pytest.mark.parametrize("paid_first", [True, False])
def test_crash_during_payment_still_pays_exactly_once(conn, paid_first):
    request_id = create(conn, *HANA)["request_id"]
    bank = CrashingProvider(paid_first=paid_first)

    with pytest.raises(ConnectionError):
        pay(conn, bank, request_id, seed.NOW)
    assert history(conn, request_id) == ["APPROVED", "EXECUTING"]

    bank.broken = False
    assert retry_stuck(conn, bank, seed.NOW) == 1
    assert [r["amount_cents"] for r in bank.refunds.values()] == [4000]
    assert history(conn, request_id) == ["APPROVED", "EXECUTING", "SUCCEEDED"]
    assert retry_stuck(conn, bank, seed.NOW) == 0


def test_recovering_twice_at_once_records_one_result(conn):
    request_id = create(conn, *HANA)["request_id"]
    bank = CrashingProvider(paid_first=True)
    with pytest.raises(ConnectionError):
        pay(conn, bank, request_id, seed.NOW)
    bank.broken = False

    def recover(_):
        with connect() as c:
            retry_stuck(c, bank, seed.NOW)

    with ThreadPoolExecutor(5) as pool:
        list(pool.map(recover, range(5)))
    assert len(bank.refunds) == 1
    assert history(conn, request_id).count("SUCCEEDED") == 1
