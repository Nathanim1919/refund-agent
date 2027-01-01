"""Rebuild the local database and fill it with a small, known world.

    python db/seed.py      WARNING: erases the refund_agent database first

Every date is relative to NOW, so "5 days ago" stays 5 days ago forever.
The claims to simulate are in scenarios.json. They are inputs, not rows.
"""

import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

import psycopg

DATABASE_URL = os.environ.get(
    "DATABASE_URL", "postgresql://refund:refund@localhost:55432/refund_agent"
)
NOW = datetime(2026, 12, 29, 12, 0, tzinfo=timezone.utc)
SCHEMA = Path(__file__).with_name("schema.sql")


def ago(days):
    return NOW - timedelta(days=days)


CUSTOMERS = [
    "hana", "dawit", "sara", "yonas", "selam", "meron", "liya",
    "abel", "abel2", "kidus", "ruth", "tigist", "nahom", "eden",
]

# Most people have their own card and address. These are the exceptions.
CARDS = {"abel2": "card_abel"}
ADDRESSES = {"meron": "12 Bole Road, Apt 4", "liya": "12 Bole Road, Apt 4"}

# (order, customer, delivered days ago, [(unit, product, cents)])
ORDERS = [
    ("ord_hana", "hana", 5, [("unit_hana_headphones", "Headphones", 4000)]),
    ("ord_dawit", "dawit", 5, [("unit_dawit_headphones", "Studio headphones", 40000)]),
    ("ord_sara_old", "sara", 12, [("unit_sara_lamp", "Desk lamp", 2000)]),
    ("ord_sara_new", "sara", 3, [("unit_sara_kettle", "Kettle", 2500)]),
    ("ord_yonas_1", "yonas", 75, [("unit_yonas_cable", "Cable", 1000)]),
    ("ord_yonas_2", "yonas", 55, [("unit_yonas_case", "Phone case", 1000)]),
    ("ord_yonas_3", "yonas", 35, [("unit_yonas_mouse", "Mouse", 1000)]),
    ("ord_yonas_4", "yonas", 4, [("unit_yonas_speaker", "Speaker", 2000)]),
    ("ord_selam_old", "selam", 45, [("unit_selam_jacket", "Jacket", 7000)]),
    ("ord_selam_new", "selam", 6, [("unit_selam_shoes", "Shoes", 4500)]),
    ("ord_meron", "meron", 14, [("unit_meron_blender", "Blender", 3000)]),
    ("ord_liya", "liya", 7, [("unit_liya_toaster", "Toaster", 3500)]),
    ("ord_abel", "abel", 25, [("unit_abel_keyboard", "Keyboard", 4500)]),
    ("ord_abel2", "abel2", 4, [("unit_abel2_keyboard", "Keyboard", 4500)]),
    ("ord_kidus", "kidus", 200, [("unit_kidus_backpack", "Backpack", 3000)]),
    ("ord_ruth", "ruth", 8, [("unit_ruth_book", "Book", 1500)]),
    ("ord_tigist", "tigist", 2,
     [(f"unit_tigist_mug_{n}", "Mug", 1000) for n in range(1, 5)]),
    ("ord_nahom", "nahom", 9,
     [(f"unit_nahom_mug_{n}", "Mug", 1000) for n in range(1, 5)]),
    ("ord_eden", "eden", 6, [("unit_eden_coffee_machine", "Coffee machine", 12000)]),
]

# (request, customer, days ago, status, reviewer or None, rules, [units])
PAST_REQUESTS = [
    ("req_sara_lamp", "sara", 5, "SUCCEEDED", None, [], ["unit_sara_lamp"]),
    ("req_yonas_cable", "yonas", 70, "SUCCEEDED", None, [], ["unit_yonas_cable"]),
    ("req_yonas_case", "yonas", 50, "SUCCEEDED", None, [], ["unit_yonas_case"]),
    # Rejected, but it still counts as a claim.
    ("req_yonas_mouse", "yonas", 30, "REJECTED", "reviewer_1",
     ["refund_share"], ["unit_yonas_mouse"]),
    ("req_selam_jacket", "selam", 40, "SUCCEEDED", "reviewer_1",
     ["amount_over_limit"], ["unit_selam_jacket"]),
    ("req_meron_blender", "meron", 10, "SUCCEEDED", None, [], ["unit_meron_blender"]),
    ("req_abel_keyboard", "abel", 20, "SUCCEEDED", None, [], ["unit_abel_keyboard"]),
    ("req_nahom_mug", "nahom", 7, "SUCCEEDED", "reviewer_1",
     ["refund_share"], ["unit_nahom_mug_1"]),
    # Waiting three days: past the 48 hour escalation.
    ("req_eden_coffee", "eden", 3, "PENDING_REVIEW", None,
     ["amount_over_limit"], ["unit_eden_coffee_machine"]),
]


def check_is_local(conn):
    """This script erases data, so refuse anything but our own local database."""
    if conn.info.dbname != "refund_agent" or conn.info.host not in ("localhost", "127.0.0.1"):
        raise SystemExit(f"Refusing to erase {conn.info.dbname} on {conn.info.host}")


def history(status, reviewer):
    """The (from, to, actor) steps that lead to a status."""
    if status == "PENDING_REVIEW":
        return [(None, "PROPOSED", "agent"), ("PROPOSED", status, "policy")]
    steps = [(None, "PROPOSED", "agent")]
    before, actor = "PROPOSED", "policy"
    if reviewer:
        steps.append(("PROPOSED", "PENDING_REVIEW", "policy"))
        before, actor = "PENDING_REVIEW", reviewer
    if status == "REJECTED":
        return steps + [(before, status, actor)]
    return steps + [
        (before, "APPROVED", actor),
        ("APPROVED", "EXECUTING", "worker"),
        ("EXECUTING", "SUCCEEDED", "worker"),
    ]


def seed(conn):
    for cid in CUSTOMERS:
        conn.execute(
            "INSERT INTO customers VALUES (%s, %s, %s)",
            (cid, "Abel" if cid == "abel2" else cid.title(), f"{cid}@example.com"),
        )
    for oid, cid, delivered, units in ORDERS:
        conn.execute(
            "INSERT INTO orders VALUES (%s, %s, %s, %s, %s, %s)",
            (oid, cid, CARDS.get(cid, f"card_{cid}"),
             ADDRESSES.get(cid, f"{cid.title()} Street 1"),
             ago(delivered + 3), ago(delivered)),
        )
        for uid, product, cents in units:
            conn.execute(
                "INSERT INTO order_units VALUES (%s, %s, %s, %s)", (uid, oid, product, cents)
            )
    for rid, cid, days, status, reviewer, rules, units in PAST_REQUESTS:
        at = ago(days)
        decided = status != "PENDING_REVIEW"
        paid = status == "SUCCEEDED"
        conn.execute(
            """INSERT INTO refund_requests
               (id, claimed_by, reason, status, matched_rules, decided_by, reviewer,
                provider_refund_id, created_at, decided_at, paid_at)
               VALUES (%s, %s, 'Arrived damaged', %s, %s, %s, %s, %s, %s, %s, %s)""",
            (rid, cid, status, rules,
             ("HUMAN" if reviewer else "AUTO") if decided else None, reviewer,
             f"fake_{rid}" if paid else None, at,
             at if decided else None, at if paid else None),
        )
        for uid in units:
            conn.execute(
                """INSERT INTO refund_items (request_id, order_unit_id, amount_cents)
                   SELECT %s, id, price_cents FROM order_units WHERE id = %s""",
                (rid, uid),
            )
        for before, after, actor in history(status, reviewer):
            conn.execute(
                """INSERT INTO refund_events
                   (request_id, from_status, to_status, actor, created_at)
                   VALUES (%s, %s, %s, %s, %s)""",
                (rid, before, after, actor, at),
            )


def rebuild():
    with psycopg.connect(DATABASE_URL) as conn:  # one transaction: all or nothing
        check_is_local(conn)
        conn.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public")
        conn.execute(SCHEMA.read_text())
        seed(conn)


if __name__ == "__main__":
    rebuild()
    with psycopg.connect(DATABASE_URL) as conn:
        for table in ("customers", "orders", "order_units",
                      "refund_requests", "refund_items", "refund_events"):
            print(f"{table:16} {conn.execute(f'SELECT count(*) FROM {table}').fetchone()[0]}")
