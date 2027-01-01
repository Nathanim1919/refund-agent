import sys

import psycopg

from db import seed
from refund_agent.agent import run
from refund_agent.payments import FakeProvider

customer_id = sys.argv[1]
provider = FakeProvider()
history = []

with psycopg.connect(seed.DATABASE_URL, autocommit=True) as conn:
    print(f"Logged in as {customer_id}. Press Ctrl+C to stop.")
    while True:
        message = input("\nYou: ")
        answer = run(history, message, conn, provider, customer_id, seed.NOW, trace=True)
        print("\nAgent:", answer)
