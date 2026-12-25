---
name: plan-implement-complete
description: Take the current implementation plan all the way to a PR — implement it with subagents (via plan-split-implment when the plan was split into .planning/ sessions), fold any related problems found along the way into the plan instead of filing follow-up issues, run finalize-pr once, open the PR, and optionally monitor it until it auto-merges. Use whenever the user says "implement the plan end to end", "implement and raise a PR", "finish this plan", "take the plan to a PR", "implement it all and merge", or otherwise wants a plan implemented and shipped in one go rather than session by session.
argument-hint: [optional path to the plan file] [--branch <name>]
---

Ship the current plan end to end: implement → finalize → PR → (optionally) merge. You orchestrate; subagents do the implementation work so this session's context stays free for coordination.

## 1. Find the plan

- `.planning/progress.md` + `.planning/sessions/` exist (output of `/plan-tools:split-plan`) → **split plan**.
- Otherwise the plan is `$ARGUMENTS` if given, else the plan in this conversation (e.g. just approved from plan mode), else the most recent file in `~/.claude/plans/`. Confirm the file with the user if you had to guess → **single plan**.
- No plan found → tell the user and stop.
- `--branch <name>` in `$ARGUMENTS` is a flag for step 3, not the plan path; remove it before looking for a path.

## 2. Ask everything up front

The run is long and unattended, so collect every decision now in **one** `AskUserQuestion` call (4-question maximum), then don't interrupt the user again except for real blockers:

1. **Implementer model** — model for implementation subagents. Options: Sonnet (Recommended), Opus, Haiku, Auto (pick-model chooses per session). If a split plan's `progress.md` has a `Target model:` line, list that model first as (Recommended); if it is not among the options (Fable), it replaces Haiku as the first option. When Auto is chosen here or for the finalize model, ask "Highest model auto may pick?" (No cap, Opus, Sonnet) once, in a short follow-up question right after (the main call is already at the 4-question maximum), unless a cap is already stated in the arguments or conversation. One cap covers both models. Model order: Haiku < Sonnet < Opus < Fable; no cap means Fable is allowed.
2. **Finalize model** — model for `finalize-pr`'s subagents. Options: Sonnet (Recommended), Opus, Haiku, Auto (pick-model chooses per finalize subagent).
3. **Git & merge** — "Do you give permission in advance for the commits, the push and opening the PR, and should the PR auto-merge once checks pass?" Options (label → what it sets): `Yes, auto-merge (Recommended)` → git permission = Yes, auto-merge = Yes; `Yes, stop at open PR` → git permission = Yes, auto-merge = No; `No, stop before pushing` → git permission = No, auto-merge = No. Keep each label short and put the explanation in the option description.
4. **UI audit** — only when the `ui-audit` plugin is installed (`/ui-audit:capture` is in the skill list); ask it in the same call. "If the implementation changes UI, run the UI audit?" Options: Yes, config defaults (Recommended), No.

If git permission is **No**, still implement and commit locally (commits stay on the branch, nothing leaves the machine) but stop before the push (finalize-pr's step 5, run from step 4 below) and hand back to the user. Auto-merge is moot then.

## 3. Implement

Make sure you're on a feature branch first; if on `main`/`master`, create one (`plan/<feature-name>`).
With `--branch <name>`, use that name instead, and pass `--branch <name>` to `/plan-tools:plan-split-implment`.
Pass `--model auto --max-model <cap>` (`fable` for No cap, so it asks no cap question; or `--model <name>`) to `/plan-tools:plan-split-implment` so it asks no model question.

Every implementing subagent gets the chosen model and this instruction block verbatim in its prompt — it is what keeps the plan self-contained:

> **Problems you discover along the way.** For related problems, this overrides any rule in the plan (such as its `## Implementation rules`) that says to change only what the plan lists. If you hit a bug, gap or loose end that is related to this plan, fix it as part of the plan — do not open a GitHub issue for follow-up and do not leave a TODO for later. If it is too big to fit in your session without crowding your context, add a new session for it instead of cramming it in: write `.planning/sessions/session-<NN>-<slug>.md` in the same format as the others (including the plan's `## Implementation rules` block, its question level, and the Decisions, Assumed decisions and requirement-map rows that apply, if the other session files have them) and add it to `.planning/progress.md` right after the current session. Problems unrelated to this plan: leave them alone and mention them in your final report. Do not create, comment on, edit or close any pre-existing GitHub issue.

- **Split plan** → invoke `/plan-tools:plan-split-implment` and follow it, with two additions: pass the chosen model (or the Auto flags) to it, and append the instruction block above to each session subagent's prompt. Re-read `progress.md` after each session — sessions added mid-run are picked up by its loop like any other.
- **Single plan** → spawn one subagent (chosen model; for Auto, first invoke `/model-picker:pick-model` once with the plan file, apply the cap rule from plan-split-implment's "Auto only" paragraph, spawn with the picked `model` and `effort`, and print `Plan: <model> <effort>[, capped from <model>]`; if pick-model is unavailable, stop and tell the user) with the plan file, the instruction block, and: implement the whole plan, commit as it goes (semantic commit messages), and report by this text: "In your report, list every change you made and anything important that failed, that you assumed, or that you did not run, read or test. State as fact only what your tool results show. Leave out routine steps." If the plan is clearly too big for one context, run `/plan-tools:split-plan` on it first and treat it as a split plan instead. If the subagent ends with a question for the user instead of finishing, ask the user with AskUserQuestion in plain English, then send the answer to that same subagent with SendMessage so it continues.

If implementation stops in a broken state, stop and report — don't push a half-implemented plan.

## 4. Finalize

Invoke `/plan-tools:finalize-pr` and follow it, with these overrides (tell its subagents too):

- Pass `--model <name>` for the chosen finalize model, or `--model auto --max-model <cap>` (`fable` for No cap) for Auto, so it picks per subagent and asks no cap question.
- Name the plan file (for a split plan, the `SPEC.md` that `plan-split-implment` archived), so its step 5 carries the plan's Assumed decisions into the PR body.
- **Run the test plan once.** Don't offer to re-run it, e.g. in a headed browser — one pass, fix what it finds, move on.
- **No follow-up issues.** Its residual-work step would file issues; instead hand each unresolved item that relates to this plan to a subagent (implementer model; on Auto, pick per item with `/model-picker:pick-model`, apply the same cap rule as the single-plan case, and spawn with the picked `model` and `effort`) with the instruction block above and the report text from the single-plan case, commit the fixes, and only then open the PR. Unrelated items go into the PR body under "Notes", not into issues.
- Its push/PR confirmation and UI-audit question are already answered by step 2 — pass both answers (git permission, UI audit yes/no with config defaults) so its step 0b asks nothing. Always state the git permission explicitly, Yes or No; on No, finalize-pr stops after its step 4 and does not push or open the PR.

## 5. Merge (if auto-merge = Yes and git permission = Yes)

Skip this step when git permission is No: no PR exists.

1. Enable auto-merge: `gh pr merge <pr> --auto` with the repo's allowed method (`gh repo view --json squashMergeAllowed,mergeCommitAllowed,rebaseMergeAllowed`; prefer squash if allowed).
2. Invoke `/plan-tools:monitor-pr <pr>` and follow it until the PR merges. Auto-merge is already on, so skip its auto-merge question.

## 6. Report

A few lines: PR URL and state (merged / open), sessions run (and any added mid-run), what finalize-pr fixed, anything important that failed, was assumed or was not tested, anything unrelated noted in the PR body.
