# 001: Refund policy

Status: draft, 2026-12-29

## Problem

A refund gives away money based on claims we often cannot verify. The model is
good at understanding customers, but it can be wrong and it can be persuaded.
The policy must be safe even when the model is fooled.

## Principles

1. The model proposes, code decides, and a human approves risky cases.
2. Honest customers come first: small first claims are paid immediately.
3. Suspicion leads to human review, never to automatic denial.
4. Only verifiable facts can cause an automatic denial.
5. A timeout is not a decision. It escalates; it never approves or rejects.

## Rules

Evaluated in order. The first match decides.

| # | Condition | Decision |
|---|---|---|
| 1 | Not the customer's order, already refunded, or more than 30 days after delivery | DENY |
| 2 | Amount is over $50 | HUMAN |
| 3 | Customer received an automatic refund in the last 14 days | HUMAN |
| 4 | This would be the customer's 4th or later claim in 90 days | HUMAN |
| 5 | Customer's 90-day refunds, including this one, exceed $100 | HUMAN |
| 6 | Refunds are a high share of purchases (only with enough orders to judge) | HUMAN |
| 7 | Same card as another account that made a claim in the last 90 days | HUMAN |
| 8 | Same address as another account that made a claim in the last 90 days | HUMAN |
| 9 | None of the above | AUTO-REFUND |

All numbers are starting guesses. They live in config and are tuned from outcomes.

## Details

- If some items in a request cannot be refunded (already refunded, too late, or not
  the customer's), drop them and apply the rules to the rest. Tell the customer
  which items were left out and why. If no items remain, deny the request.
- An item that does not exist gets the same answer as someone else's item, so nobody
  can discover which orders are real.
- If an item has not been delivered yet, a person decides. It may be lost.
- Claims are counted whether they were paid, denied, or are still pending.
- The 14-day gap removes automatic approval. It does not stop the customer asking.
- Code calculates the amount from the order. The model never supplies it.
- Customer identity comes from the login session. The model never supplies it.
- The reviewer sees every rule that matched, not only the first.
- The customer is told "a person is reviewing this". They are never told about a
  linked account, because that would reveal another customer's information.

## When nobody reviews

A pending refund stays pending until a person decides. No money moves meanwhile.

| Time waiting | Action |
|---|---|
| Immediately | Tell the customer a person will review it, with an honest timeframe |
| 24 hours | Remind the reviewer |
| 48 hours | Escalate to a backup reviewer or manager, and update the customer |
| After that | Keep it open, mark it overdue, and count it in a metric |

Alternatives rejected:

- Approve on timeout: an attacker could submit when nobody is working and wait.
- Reject on timeout: punishes honest customers for our delay, and records a
  decision that nobody made.

## Risks we accept

- A convincing liar with a small first claim gets paid. Rules 3 to 5 cap the loss.
- Someone using a different card and address for each account is not detected.
- Roommates and families sometimes wait for a review they did not deserve.

## Open questions

- What share of purchases, and how many orders, should rule 6 use?
- Rule 8 may flood reviewers for dorms and offices. Should it need a second signal?

## What we will measure

- Unauthorized refunds (target: 0)
- Share of claims sent to review, and how many of those are approved
- Money refunded automatically, per rule and in total
- Overdue reviews, and how long reviews take
