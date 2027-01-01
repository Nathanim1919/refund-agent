from refund_agent.evaluate import evaluate

STATUS_FOR = {"AUTO_REFUND": "APPROVED", "HUMAN": "PENDING_REVIEW", "DENY": "DENIED"}


def create_request(conn, customer_id, unit_ids, reason, now):
    with conn.transaction():
        # Lock this customer so their requests are checked one at a time.
        conn.execute("SELECT 1 FROM customers WHERE id = %s FOR UPDATE", (customer_id,))

        result = evaluate(conn, customer_id, unit_ids, now)
        status = STATUS_FOR[result["decision"]]
        decided = status != "PENDING_REVIEW"

        request_id = conn.execute(
            """
                    INSERT INTO refund_requests
                        (claimed_by, reason, status, matched_rules, decided_by, decided_at, created_at)
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    RETURNING id
                    """,
            (
                customer_id,
                reason,
                status,
                result["reasons"],
                "AUTO" if decided else None,
                now if decided else None,
                now,
            ),
        ).fetchone()[0]

        for unit_id in result["unit_ids"]:
            conn.execute(
                """
                    INSERT INTO refund_items (request_id, order_unit_id, amount_cents)
                    SELECT %s, id, price_cents FROM order_units WHERE id = %s
                    """,
                (request_id, unit_id),
            )

        conn.execute(
            """
            INSERT INTO refund_events (request_id, to_status, actor, created_at)
            VALUES (%s, %s, 'policy', %s)
            """,
            (request_id, status, now),
        )

    return {**result, "request_id": request_id, "status": status}


def add_event(conn, request_id, from_status, to_status, actor, now):
    conn.execute(
        """
        INSERT INTO refund_events (request_id, from_status, to_status, actor, created_at)
        VALUES (%s, %s, %s, %s, %s)
        """,
        (request_id, from_status, to_status, actor, now),
    )


def pay(conn, provider, request_id, now):
    # Claim it. Only one caller can change APPROVED to EXECUTING.
    with conn.transaction():
        claimed = conn.execute(
            """
            UPDATE refund_requests SET status = 'EXECUTING'
            WHERE id = %s AND status = 'APPROVED'
            RETURNING id
            """,
            (request_id,),
        ).fetchone()
        if claimed is None:
            return False
        add_event(conn, request_id, "APPROVED", "EXECUTING", "worker", now)

    finish_payment(conn, provider, request_id, now)
    return True


def finish_payment(conn, provider, request_id, now):
    # The request ID is the key, so calling this again cannot pay twice.
    amount_cents = conn.execute(
        "SELECT sum(amount_cents) FROM refund_items WHERE request_id = %s",
        (request_id,),
    ).fetchone()[0]
    payment_id = provider.refund(request_id, amount_cents)

    with conn.transaction():
        saved = conn.execute(
            """
            UPDATE refund_requests
            SET status = 'SUCCEEDED', provider_refund_id = %s, paid_at = %s
            WHERE id = %s AND status = 'EXECUTING'
            RETURNING id
            """,
            (payment_id, now, request_id),
        ).fetchone()
        if saved:
            add_event(conn, request_id, "EXECUTING", "SUCCEEDED", "worker", now)


def retry_stuck(conn, provider, now):
    # Run when the program starts: finish payments that a crash interrupted.
    stuck = conn.execute(
        "SELECT id FROM refund_requests WHERE status = 'EXECUTING'"
    ).fetchall()
    for (request_id,) in stuck:
        finish_payment(conn, provider, request_id, now)
    return len(stuck)
