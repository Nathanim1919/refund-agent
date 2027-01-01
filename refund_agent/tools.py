from pydantic import BaseModel, ConfigDict, Field

from refund_agent.refunds import create_request, pay


class ProposeRefund(BaseModel):
    model_config = ConfigDict(extra="forbid")

    unit_ids: list[str] = Field(min_length=1, max_length=20)
    reason: str = Field(min_length=1, max_length=500)


def get_orders(conn, customer_id):
    rows = conn.execute(
        """
               SELECT order_units.id, order_units.product, order_units.price_cents,
                      orders.delivered_at, refund_requests.status
               FROM orders
               JOIN order_units ON order_units.order_id = orders.id
               LEFT JOIN refund_items
                   ON refund_items.order_unit_id = order_units.id AND refund_items.active
               LEFT JOIN refund_requests ON refund_requests.id = refund_items.request_id
               WHERE orders.customer_id = %s
               ORDER BY orders.placed_at DESC, order_units.id
               LIMIT 20
               """,
        (customer_id,),
    ).fetchall()
    return [
        {
            "unit_id": unit_id,
            "product": product,
            "price": f"${price_cents / 100:.2f}",
            "delivered": str(delivered_at.date()) if delivered_at else None,
            "refund_status": refund_status,
        }
        for unit_id, product, price_cents, delivered_at, refund_status in rows
    ]


def propose_refund(conn, provider, customer_id, args, now):
    request = create_request(conn, customer_id, args.unit_ids, args.reason, now)
    status = request["status"]

    if status == "APPROVED":
        pay(conn, provider, request["request_id"], now)
        status = "SUCCEEDED"

    # The LLM gets only what the customer may know. Never add "reasons" here.
    return {
        "status": status,
        "amount": f"${request['request_cents'] / 100:.2f}",
        "included": request["unit_ids"],
        "left_out": request["excluded"],
    }
