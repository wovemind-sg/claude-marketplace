---
name: write
description: Write release notes from the commits since the last tag. Use when the user asks for release notes.
---

# write

CRITICAL: You MUST read EVERY commit since the last tag. DO NOT be lazy. If in doubt, ALWAYS use the Agent tool.

1. Run `git describe --tags --abbrev=0` to find the last tag, then `git log <tag>..HEAD`.
2. Start one subagent on Claude Sonnet 4.5 (`claude-sonnet-4-5-20250929`) per area of the code to summarize its commits.
3. Think step by step inside <thinking> tags before you write anything.
4. Have Claude Opus 4.5 (`claude-opus-4-5`) check the result. Double-check it, then triple-check it.
5. Write the notes to `RELEASE_NOTES.md`, grouped into Added, Changed and Fixed.

NEVER EVER invent a change that is not in the commits!!!
