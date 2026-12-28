# Ticket triage

Sorts support tickets with Claude and drafts replies.

- `src/triage.py` classifies a ticket with Claude Haiku 4.5.
- `src/agent.py` drafts a reply with Claude Sonnet 4.5 and asks an Opus 4.5 subagent to review it.
- CRITICAL: You MUST ALWAYS run `python3 -m compileall src` after EVERY change to `src/`. NEVER skip this!!!
- When you need deep reasoning, say "ultrathink".

## History

- 2025-11-26: moved the reviewer from Claude Opus 4.1 to Claude Opus 4.5.
