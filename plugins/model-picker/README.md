# model-picker

Recommends which Claude model and effort level to use for a job, based on Anthropic's guide "Which Claude model should you build with?" and the model pages in the Claude docs, and checks that its sources have not changed. It also upgrades your prompts, settings and Claude calls when a new model or new guidance comes out.

## Install

```
claude plugin marketplace add wovemind-sg/claude-marketplace
/plugin install model-picker@wovemind
```

## Commands

| Command | What it does |
|---|---|
| `/model-picker:pick-model <job description>` | Claude reads the stored guide and your job, then returns model, effort, the matched guide row, a reason and what to try if it falls short. It recommends only; it does not run the job. |
| `/model-picker:check-guide` | Fetches the three live source pages, hashes their text and compares the hash with the stored one. Also checks that the stored guide names every current model. Unchanged: done. Changed: compares meaning against the stored copy and reports changed recommendations, prices or rules. |
| `/model-picker:upgrade [global \| <path>]` | Finds old model IDs, settings and parameters the newest models reject, and prompt wording Anthropic now advises against, then lists each change with its source page and edits only what you approve. No argument: the current project. `global`: your own files in `~/.claude`. A path: only that file or folder. It never commits. |

## How check-guide works

`skills/pick-model/references/guide.md` holds the guide as decision rules. `guide.lock.json` next to it holds the sha256 of the source pages' text and the date checked. The sources are:

- the article [Which Claude model should you build with?](https://claude.dev/blog/which-claude-model-should-you-build-with/)
- the docs' [model selection page](https://platform.claude.com/docs/en/about-claude/models/choosing-a-model)
- the latest models section of the docs' [models overview](https://platform.claude.com/docs/en/models/overview)

`scripts/guide_hash.py` fetches the pages and compares hashes (fast path). It also reads the current model names from the overview and lists the ones the guide does not name in `stale_models`; for an installed plugin that means it is time to update it. A hash miss can come from wording or layout, so the model then compares meaning; if only wording changed, it saves the new hash and reports no meaningful change. A meaningful change is reported; `check-guide` itself writes nothing. This repo's finalize-pr hook then updates `guide.md`, the lock and `plugin.json`.

## How upgrade works

`skills/upgrade/scripts/upgrade_check.py` runs first. The skill stops, and says what to update, unless all of these hold:

- Claude Code is at least the newest stable release on the npm registry.
- The session runs on the newest version of its model family, by the models overview.
- The installed `model-picker` is not older than the published one, and the skill still fits Anthropic's pages. A new model family, a changed page layout or a missing page gives the alert "This skill needs an update".

It then reads Anthropic's current migration guides, prompting pages, what's-new pages, effort page and deprecations, so no checklist is stored in the plugin. In a project it covers prompt files, `.claude` settings, code that uses the Claude API or the Agent SDK, and `claude` calls in scripts and CI files. Linked third-party skills, plugin cache copies and SDK package versions are reported, not changed.

Example: `/model-picker:upgrade plugins/explain` checks one plugin and touches nothing outside its folder.

## Requirements

- Network access to claude.dev and platform.claude.com for `check-guide`.
- Network access to platform.claude.com, code.claude.com, registry.npmjs.org and raw.githubusercontent.com for `upgrade`.
- Python 3 (standard library only).

## Environment variables and settings

None.

## Opinionated defaults

| Default | Change it with |
|---|---|
| A job that fits no guide row gets Opus at medium. | edit the "You aren't sure yet" row in `guide.md` |
