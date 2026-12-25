---
name: check-guide
description: Check whether Anthropic's model guide behind the pick-model skill has changed in meaning, using a content hash for a fast no-change answer. Use when the user asks whether the model guidelines are still correct or up to date, or before relying on pick-model after a long time.
---

# check-guide

Checks three live pages against `${CLAUDE_SKILL_DIR}/../pick-model/references/guide.md`: Anthropic's model guide article, the docs' model selection page and the docs' models overview.

## Source order

The pages are updated at different times, so they can disagree. Use this order:

1. The overview decides model names, prices, default effort and thinking.
2. The selection page decides the default starting model and the escalation target.
3. The article supplies the task table rows, the rules and the measurements.
4. A page that names an older version than the overview is lagging. Its rules apply to the family, its numbers keep their version label, and its lag is not a change. Rows and levels that `guide.md` took from the newer pages named in its header stay as they are.

## Steps

1. Run `python3 ${CLAUDE_SKILL_DIR}/scripts/guide_hash.py`. It prints JSON `{status, sha256, stale_models}`, plus `text_file` only when `status` is `changed`. `stale_models` lists current models that the stored guide does not name.
   - Exit 2 / `status: "error"`: a page could not be fetched or read. Report the error and stop.
   - `status: "unchanged"`: report "guide unchanged" and stop. This is the fast path.
2. `status: "changed"`: read `text_file` (the live text of the three pages, each under a `== <url>` line) and `guide.md`. If `stale_models` is not empty, say that the installed guide is behind, name those models, and tell the user to update the plugin. Then compare by the source order. Compare meaning only: recommendations, task table rows, models, effort levels, prices, defaults, escalation rules. Ignore wording, layout, navigation, dates and related-post changes.
3. `stale_models` is empty and there is no meaningful difference: run `python3 ${CLAUDE_SKILL_DIR}/scripts/guide_hash.py --write-hash` (saves the new hash and date) and report "no meaningful change".
4. Otherwise: report each changed recommendation, price or rule (old vs new). Write nothing.

The hash is stored in `pick-model/references/guide.lock.json`. For installed users it lives in the plugin cache and is lost on plugin update.
