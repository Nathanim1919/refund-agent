AMOUNT_LIMIT_CENTS = 5000
AUTO_REFUND_GAP_DAYS = 14
CLAIM_LIMIT = 4
REFUND_TOTAL_LIMIT_CENTS = 10000
RETURN_WINDOW_DAYS = 30
HISTORY_DAYS = 90


def check_item(*, owned, refund_status, days_since_delivery):
    if not owned:
        return "not_your_order"
    if refund_status == "SUCCEEDED":
        return "already_refunded"
    if refund_status is not None:
        return "refund_in_progress"
    if days_since_delivery is not None and days_since_delivery > RETURN_WINDOW_DAYS:
        return "outside_return_window"
    return None


def decide(
    *,
    request_cents,
    recent_claims,
    recent_refund_cents,
    days_since_last_auto_refund,
    shared_card,
    shared_address,
    not_delivered,
):
    reasons = []
    if request_cents > AMOUNT_LIMIT_CENTS:
        reasons.append("amount_over_limit")
    if (
        days_since_last_auto_refund is not None
        and days_since_last_auto_refund <= AUTO_REFUND_GAP_DAYS
    ):
        reasons.append("recent_auto_refund")

    if recent_claims + 1 >= CLAIM_LIMIT:
        reasons.append("too_many_claims")

    if recent_refund_cents + request_cents > REFUND_TOTAL_LIMIT_CENTS:
        reasons.append("refund_total_over_limit")

    if shared_card:
        reasons.append("shared_card")
    if shared_address:
        reasons.append("shared_address")

    if not_delivered:
        reasons.append("not_delivered")
    if reasons:
        return "HUMAN", reasons
    return "AUTO_REFUND", reasons
