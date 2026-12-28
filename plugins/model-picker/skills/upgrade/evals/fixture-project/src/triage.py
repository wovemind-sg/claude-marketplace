"""Classify a support ticket."""
import anthropic

client = anthropic.Anthropic()


def classify(ticket: str) -> str:
    response = client.messages.create(
        model="claude-haiku-4-5-20251001",
        max_tokens=20,
        temperature=0,
        system="Classify the ticket as billing, bug or other. Answer with one word.",
        messages=[{"role": "user", "content": ticket}],
    )
    return response.content[0].text


def explain(ticket: str) -> str:
    response = client.messages.create(
        model="claude-opus-4-5",
        max_tokens=12000,
        thinking={"type": "enabled", "budget_tokens": 8000},
        messages=[{"role": "user", "content": f"Find the likely root cause:\n{ticket}"}],
    )
    return next(b.text for b in response.content if b.type == "text")
