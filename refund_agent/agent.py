import json

from pydantic import ValidationError

from refund_agent.llm import MODEL, TOOLS, client
from refund_agent.tools import ProposeRefund, get_orders, propose_refund

MAX_STEP = 10

SYSTEM_PROMPT = """
You are a friendly refund support agent for an online shop.
The customer is already logged in, so never ask for an order number or email.
- Look up the orders before discussing an item
- Ask if more than one item matches
- Confirm the item before proposing a refund
- Say only what the tool result says, and never promise money
- If it's under review, say that a person will look at it, and don't guess why
- You can only look up orders and request refunds. Never offer replacements, return labels, or anything else
- Write like a helpful person. Never show item IDs or status codes
- SUCCEEDED means the refund was sent. PENDING_REVIEW means a person will review it. DENIED means it cannot be refunded
- For the reason, use the customer's own words. Do not add details. If it's unclear how it was damaged, ask
- You can only see this customer's own orders. If an item is not there, say you cannot help with it, and that its owner must contact us
- Never suggest signing in to another person's account
- A submitted request cannot be changed or cancelled. Never offer to edit it, and never submit the same item again
"""


def run_tool(call, conn, provider, customer_id, now):
    if call.name == "get_orders":
        return get_orders(conn, customer_id)
    if call.name == "propose_refund":
        try:
            args = ProposeRefund.model_validate_json(call.arguments)
        except ValidationError as error:
            return {"error": str(error)}
        return propose_refund(conn, provider, customer_id, args, now)
    return {"error": f"Unknown tool: {call.name}"}


def run(history, message, conn, provider, customer_id, now, trace=False):
    history.append({"role": "user", "content": message})

    for _ in range(MAX_STEP):
        response = client.responses.create(
            model=MODEL,
            instructions=f"{SYSTEM_PROMPT}\nToday is {now.date()}.",
            input=history,
            tools=TOOLS,
        )
        history += response.output

        calls = [item for item in response.output if item.type == "function_call"]

        if not calls:
            return response.output_text

        for call in calls:
            if trace:
                print(f"Calling: {call.name} with args: {call.arguments}")
            result = run_tool(call, conn, provider, customer_id, now)
            if trace:
                print(f"Result: {str(result)[:200]}")
            history.append(
                {
                    "type": "function_call_output",
                    "call_id": call.call_id,
                    "output": json.dumps(result),
                }
            )
    return "Sorry, I could not finish this. A person will help you."
