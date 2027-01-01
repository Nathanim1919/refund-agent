import pytest

from refund_agent.policy import check_item, decide

# A customer with nothing unusual. Each test changes only what it is about.
NORMAL_REQUEST = {
    "request_cents": 4000,
    "recent_claims": 0,
    "recent_refund_cents": 0,
    "days_since_last_auto_refund": None,
    "shared_card": False,
    "shared_address": False,
    "not_delivered": False,
}
NORMAL_ITEM = {"owned": True, "refund_status": None, "days_since_delivery": 5}


def test_normal_request_is_refunded_automatically():
    assert decide(**NORMAL_REQUEST) == ("AUTO_REFUND", [])


@pytest.mark.parametrize(
    "change",
    [
        {"request_cents": 5000},  # exactly $50
        {"days_since_last_auto_refund": 15},  # the gap has passed
        {"recent_claims": 2},  # this is the 3rd claim
        {"recent_refund_cents": 6000},  # exactly $100 with this request
    ],
)
def test_just_inside_the_limit_is_automatic(change):
    assert decide(**NORMAL_REQUEST | change) == ("AUTO_REFUND", [])


@pytest.mark.parametrize(
    "change, reason",
    [
        ({"request_cents": 5001}, "amount_over_limit"),
        ({"days_since_last_auto_refund": 14}, "recent_auto_refund"),
        ({"days_since_last_auto_refund": 0}, "recent_auto_refund"),  # today
        ({"recent_claims": 3}, "too_many_claims"),  # this is the 4th claim
        ({"recent_refund_cents": 6001}, "refund_total_over_limit"),
        ({"shared_card": True}, "shared_card"),
        ({"shared_address": True}, "shared_address"),
        ({"not_delivered": True}, "not_delivered"),
    ],
)
def test_each_rule_sends_the_request_to_a_human(change, reason):
    assert decide(**NORMAL_REQUEST | change) == ("HUMAN", [reason])


def test_reviewer_sees_every_reason():
    decision, reasons = decide(
        request_cents=40000,
        recent_claims=3,
        recent_refund_cents=7000,
        days_since_last_auto_refund=5,
        shared_card=True,
        shared_address=True,
        not_delivered=True,
    )
    assert decision == "HUMAN"
    assert set(reasons) == {
        "amount_over_limit",
        "recent_auto_refund",
        "too_many_claims",
        "refund_total_over_limit",
        "shared_card",
        "shared_address",
        "not_delivered",
    }


@pytest.mark.parametrize(
    "change, expected",
    [
        ({}, None),
        ({"days_since_delivery": 30}, None),
        ({"days_since_delivery": 31}, "outside_return_window"),
        ({"days_since_delivery": None}, None),  # not delivered: decide() handles it
        ({"refund_status": "SUCCEEDED"}, "already_refunded"),
        ({"refund_status": "PENDING_REVIEW"}, "refund_in_progress"),
        ({"refund_status": "UNKNOWN"}, "refund_in_progress"),
        ({"owned": False}, "not_your_order"),
    ],
)
def test_check_item(change, expected):
    assert check_item(**NORMAL_ITEM | change) == expected


def test_someone_elses_item_reveals_nothing_else():
    answer = check_item(owned=False, refund_status="SUCCEEDED", days_since_delivery=200)
    assert answer == "not_your_order"
