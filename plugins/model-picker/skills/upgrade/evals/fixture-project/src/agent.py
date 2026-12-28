"""Draft a reply to a ticket with the Claude Agent SDK."""
import asyncio
import sys

from claude_agent_sdk import AgentDefinition, ClaudeAgentOptions, query

OPTIONS = ClaudeAgentOptions(
    model="claude-sonnet-4-5-20250929",
    fallback_model="claude-haiku-4-5",
    max_thinking_tokens=8000,
    system_prompt="You draft replies to support tickets. Be polite and brief.",
    agents={
        "reviewer": AgentDefinition(
            description="Reviews a drafted reply for tone and accuracy.",
            prompt="Review the draft. List every problem you find.",
            model="opus",
        )
    },
)


async def main(ticket: str) -> None:
    async for message in query(prompt=f"Draft a reply to this ticket:\n{ticket}", options=OPTIONS):
        print(message)


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1]))
