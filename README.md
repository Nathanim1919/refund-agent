# Refund Agent

An AI support agent that handles refund requests, built so that the AI can never
move money on its own authority.

> **The AI proposes. Code decides. A person approves risky cases.**

![System design](docs/system-design.png)

*Editable version: [system-design.excalidraw](docs/system-design.excalidraw)*

## Why it is built this way

A refund gives away money based on claims that often cannot be verified. A language
model is good at understanding customers, but it can be wrong and it can be tricked.
So the system has to stay safe even when the model is fooled.

- **The model has no authority.** It can look up orders and propose a refund. It
  cannot set the amount, choose the customer, or approve anything.
- **The policy is plain code.** The same facts always give the same decision.
- **Unclear cases go to a person.** Suspicion never causes an automatic denial.

## What it decides

| Request | Decision |
|---|---|
| First claim, $40 | Refunded automatically |
| First claim, $400 | A person reviews it |
| Second claim within 14 days of an automatic refund | A person reviews it |
| Fourth claim in 90 days | A person reviews it |
| New account with the same card as a recent claimer | A person reviews it |
| Delivered 200 days ago | Denied |
| Someone else's order | Denied |
| Four mugs, one already refunded | The other three are refunded |

The full rules, the reasons behind them, and the risks we accept are in
[docs/001-refund-policy.md](docs/001-refund-policy.md).

## What happens when things go wrong

| Problem | Protection |
|---|---|
| The customer tricks the AI | The tools accept no amount and no customer ID, and the policy checks every item |
| Two clicks at the same moment | Only one can change `APPROVED` to `EXECUTING` |
| A crash in the middle of a payment | The refund is saved first, and a retry uses the same ID, so the provider pays once |
| The same item requested twice | The database allows one active refund per item |
| Several requests sent at once to get around the limits | Requests from one customer are checked one at a time |
| The AI repeats private information | It is never told about linked accounts |

Each of these is covered by an automatic test.

## Run it

You need Docker, Python 3.12 or later, and a model deployment on Azure OpenAI.

```bash
docker compose up -d
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python db/seed.py      # erases and refills the local database
```

Create a `.env` file:

```
AZURE_OPENAI_ENDPOINT=https://YOUR-NAME.openai.azure.com
AZURE_OPENAI_API_KEY=your-key
AZURE_OPENAI_DEPLOYMENT=your-deployment-name
```

Chat as one of the sample customers, such as `hana`, `dawit`, or `ruth`:

```bash
.venv/bin/python chat.py hana
```

Run the tests. They need the database but no API key, and they reset the sample data:

```bash
.venv/bin/pytest
```

## Code

| File | Job |
|---|---|
| `refund_agent/policy.py` | The rules and every limit |
| `refund_agent/facts.py` | Reads the facts from Postgres |
| `refund_agent/evaluate.py` | Joins the facts and the rules |
| `refund_agent/refunds.py` | Saves requests, pays once, recovers from crashes |
| `refund_agent/payments.py` | A fake payment provider |
| `refund_agent/tools.py` | What the AI may ask for, and what it may see |
| `refund_agent/llm.py` | The model connection and tool descriptions |
| `refund_agent/agent.py` | The agent loop |
| `db/` | Tables, sample data, and test scenarios |

## Status

The diagram shows the full design. Not all of it is built yet.

- [x] Policy engine
- [x] Safe payments, with a fake provider
- [x] AI agent in the terminal
- [ ] Human approval: risky requests are saved and wait, but nobody can approve them yet
- [ ] API server, login, and notifications
- [ ] Evals that score the agent's conversations

**Known gaps**

- A crash after a refund is approved but before payment starts leaves it unpaid.
- Payment retries have no limit, so a long outage does not alert anyone yet.
- Asking again about a refund in progress counts as another claim.
