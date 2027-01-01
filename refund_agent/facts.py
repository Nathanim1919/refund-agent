from datetime import timedelta

from refund_agent.policy import HISTORY_DAYS


def get_item(conn, unit_id):
    return conn.execute(
        """
        SELECT orders.customer_id,  order_units.price_cents, orders.delivered_at FROM order_units
        JOIN orders ON orders.id = order_units.order_id
        WHERE order_units.id = %s
        """,
        (unit_id,),
    ).fetchone()


def get_history(conn, customer_id, now):
    since = now - timedelta(days=HISTORY_DAYS)

    recent_claims = conn.execute(
        """
        SELECT count(*) FROM refund_requests
        WHERE claimed_by = %s AND created_at >=%s
        """,
        (customer_id, since),
    ).fetchone()[0]

    recent_refund_cents = conn.execute(
        """
        SELECT coalesce(SUM(refund_items.amount_cents), 0)
        FROM refund_items
        JOIN refund_requests ON refund_requests.id = refund_items.request_id
        WHERE refund_requests.claimed_by = %s
            AND refund_requests.created_at >= %s
            AND refund_items.active
        """,
        (customer_id, since),
    ).fetchone()[0]

    last_auto = conn.execute(
        """
            SELECT max(decided_at) FROM refund_requests
            WHERE claimed_by = %s AND decided_by = 'AUTO'
              AND status NOT IN ('DENIED', 'FAILED')
            """,
        (customer_id,),
    ).fetchone()[0]

    return {
        "recent_claims": recent_claims,
        "recent_refund_cents": recent_refund_cents,
        "days_since_last_auto_refund": (now - last_auto).days if last_auto else None,
    }


def get_refund_status(conn, unit_id):
    row = conn.execute(
        """
        SELECT refund_requests.status
        FROM refund_items
        JOIN refund_requests ON refund_requests.id = refund_items.request_id
        WHERE refund_items.order_unit_id = %s AND refund_items.active
        """,
        (unit_id,),
    ).fetchone()
    return row[0] if row else None


def is_refunded(conn, unit_id):
    return conn.execute(
        """
           SELECT EXISTS (
               SELECT 1 FROM refund_items
               WHERE order_unit_id = %s AND active
           )
           """,
        (unit_id,),
    ).fetchone()[0]


def get_links(conn, customer_id, now):
    since = now - timedelta(days=HISTORY_DAYS)
    card, address = conn.execute(
        """
        SELECT
            coalesce(bool_or(other.card_fingerprint = mine.card_fingerprint), false),
            coalesce(bool_or(other.shipping_address = mine.shipping_address), false)
        FROM orders AS mine
        JOIN orders AS other ON other.customer_id <> mine.customer_id
        JOIN refund_requests ON refund_requests.claimed_by = other.customer_id
        WHERE mine.customer_id = %s AND refund_requests.created_at >= %s
        """,
        (customer_id, since),
    ).fetchone()
    return {"shared_card": card, "shared_address": address}
