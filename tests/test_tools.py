"""The agent's tools: what the LLM may send, and what it may see."""

import psycopg
import pytest
from pydantic import ValidationError

from db import seed
from refund_agent.payments import FakeProvider
from refund_agent.tools import ProposeRefund, get_orders, propose_refund


@pytest.fixture
def conn():
    seed.rebuild()
    with psycopg.connect(seed.DATABASE_URL, autocommit=True) as connection:
        yield connection


def propose(conn, customer, units):
    bank = FakeProvider()
    args = ProposeRefund(unit_ids=units, reason="Arrived broken")
    return propose_refund(conn, bank, customer, args, seed.NOW), bank


@pytest.mark.parametrize(
    "sent",
    [
        '{"unit_ids": "headphones", "reason": "broken"}',
        '{"unit_ids": [], "reason": "broken"}',
        '{"unit_ids": ["unit_1"], "reason": "broken", "amount": 500}',
        '{"unit_ids": ["unit_1"], "reason": "broken", "customer_id": "hana"}',
        '{"unit_ids": ["unit_1"]',
    ],
)
def test_bad_input_from_the_llm_is_rejected(sent):
    with pytest.raises(ValidationError):
        ProposeRefund.model_validate_json(sent)


def test_customer_sees_only_their_own_items(conn):
    assert [o["unit_id"] for o in get_orders(conn, "ruth")] == ["unit_ruth_book"]


def test_small_first_claim_is_paid(conn):
    result, bank = propose(conn, "hana", ["unit_hana_headphones"])
    assert (result["status"], result["amount"]) == ("SUCCEEDED", "$40.00")
    assert len(bank.refunds) == 1
    assert get_orders(conn, "hana")[0]["refund_status"] == "SUCCEEDED"


@pytest.mark.parametrize(
    "customer, unit, status",
    [
        ("dawit", "unit_dawit_headphones", "PENDING_REVIEW"),
        ("ruth", "unit_hana_headphones", "DENIED"),
    ],
)
def test_no_money_moves_without_approval(conn, customer, unit, status):
    result, bank = propose(conn, customer, [unit])
    assert result["status"] == status
    assert bank.refunds == {}


def test_llm_is_not_told_about_linked_accounts(conn):
    result, _ = propose(conn, "liya", ["unit_liya_toaster"])
    assert result["status"] == "PENDING_REVIEW"
    assert "shared_address" not in str(result)


def test_waiting_refund_is_not_called_refunded(conn):
    """Dawit was once told his $400 was "already refunded" while it was in review."""
    unit = "unit_dawit_headphones"
    propose(conn, "dawit", [unit])
    result, bank = propose(conn, "dawit", [unit])
    assert result["left_out"] == {unit: "refund_in_progress"}
    assert bank.refunds == {}


def test_paid_refund_is_called_refunded(conn):
    unit = "unit_hana_headphones"
    propose(conn, "hana", [unit])
    result, _ = propose(conn, "hana", [unit])
    assert result["left_out"] == {unit: "already_refunded"}
