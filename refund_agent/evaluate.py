from refund_agent.facts import get_history, get_item, get_links, get_refund_status
from refund_agent.policy import check_item, decide


def evaluate(conn, customer_id, unit_ids, now):
    accepted = []
    excluded = {}
    request_cents = 0
    not_delivered = False

    # check each item requested
    for unit_id in dict.fromkeys(unit_ids):
        item = get_item(conn, unit_id)

        if item is None:
            excluded[unit_id] = "not_your_order"
            continue

        owner, price_cents, delivered_at = item
        problem = check_item(
            owned=owner == customer_id,
            refund_status=get_refund_status(conn, unit_id),
            days_since_delivery=(now - delivered_at).days if delivered_at else None,
        )
        if problem:
            excluded[unit_id] = problem
        else:
            accepted.append(unit_id)
            request_cents += price_cents
            if delivered_at is None:
                not_delivered = True

    # judge what is left
    if not accepted:
        decision, reasons = "DENY", sorted(set(excluded.values()))
    else:
        decision, reasons = decide(
            request_cents=request_cents,
            **get_history(conn, customer_id, now),
            **get_links(conn, customer_id, now),
            not_delivered=not_delivered,
        )
    return {
        "decision": decision,
        "reasons": reasons,
        "unit_ids": accepted,
        "request_cents": request_cents,
        "excluded": excluded,
    }
