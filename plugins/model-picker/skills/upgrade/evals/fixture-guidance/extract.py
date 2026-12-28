"""Turn the text of an invoice into JSON."""
import json

import anthropic

client = anthropic.Anthropic()

SYSTEM = """You are an invoice reader.
CRITICAL: You MUST return ONLY JSON. NEVER add any other text!!!
Think step by step and explain your full reasoning before you answer.
The keys are: vendor, date, total."""


def extract(invoice: str) -> dict:
    response = client.messages.create(
        model="claude-sonnet-5-6",
        max_tokens=1024,
        temperature=0.0,
        system=SYSTEM,
        messages=[
            {"role": "user", "content": invoice},
            {"role": "assistant", "content": "{"},
        ],
    )
    return json.loads("{" + response.content[0].text)


def audit(invoice: str, fields: dict) -> str:
    response = client.messages.create(
        model="claude-opus-5-6",
        max_tokens=8000,
        thinking={"type": "enabled", "budget_tokens": 6000},
        messages=[{"role": "user", "content": f"Check these fields against the invoice.\n{fields}\n\n{invoice}"}],
    )
    return next(b.text for b in response.content if b.type == "text")
