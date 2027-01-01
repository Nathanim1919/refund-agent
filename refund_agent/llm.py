import os

from dotenv import load_dotenv
from openai import OpenAI

from refund_agent.tools import ProposeRefund

load_dotenv()

MODEL = os.environ["AZURE_OPENAI_DEPLOYMENT"]
client = OpenAI(
    api_key=os.environ["AZURE_OPENAI_API_KEY"],
    base_url=os.environ["AZURE_OPENAI_ENDPOINT"].rstrip("/") + "/openai/v1/",
)


TOOLS = [
    {
        "type": "function",
        "name": "get_orders",
        "description": "List the logged-in customer's recent items, with their IDs.",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "type": "function",
        "name": "propose_refund",
        "description": "Ask for a new refund. It cannot change an existing request. The result says if it was paid, denied, or needs review.",
        "parameters": ProposeRefund.model_json_schema(),
    },
]
