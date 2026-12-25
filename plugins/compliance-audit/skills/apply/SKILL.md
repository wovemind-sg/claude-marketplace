---
name: apply
description: Implement the fixes from a published compliance-audit Artifact report, card by card, end to end — reads every card not marked Done or Won't fix plus the planning answers saved on the page, orders the cards by dependency (legal documents last), then for each card plans with an Opus subagent, splits the plan, implements with Sonnet subagents, finalizes and raises a PR against the base branch, sets squash auto-merge and waits for the merge before starting the next card. Asks technical questions only (legal points are decided by the minimal-compliance, most-lenient-defensible-stance rules and recorded in each PR), and finishes with a private "<product> Legal Review" Artifact for a lawyer. Use whenever the user wants to apply, implement, fix, execute or work through the compliance audit findings, cards or report — "apply the audit", "fix the compliance cards", "implement the legal changes", "I answered the questions, go" — even if they do not say "apply". Not for running the audit itself (use audit).
argument-hint: "[artifact url] [--planner opus] [--implementer sonnet] [--base <branch>] [--branch-prefix <prefix>]"
---

Implement every open card of a compliance-audit report, one card per PR, in dependency order, without supervision.

The user has already answered the technical planning questions on the report page. Legal points are never asked: you and your subagents decide them by the rules below and record each decision. Your job is to turn each card into a merged PR. You are the orchestrator: subagents plan and write code; you sequence, ask, ship and wait. Work autonomously. The only things you bring to the user are (a) technical planning questions their saved answers do not cover, and (b) being stuck (see **Stuck**).

## Decision rules

The user is not a lawyer and wants "the minimal effort work that will make us compliant". Apply these rules to every card and every judgment call:

1. If something is not required - don't do it. Leave it out of the plan.
2. If something is required - make sure we are compliant.
3. If something can be interpreted - take the most lenient defensible stance. "Defensible" means a reading a regulator or court could reasonably accept, grounded in the rule's text or official guidance; cite it. Record each stance under "Legal decisions" in the card's PR.
4. If a rule applies only because of where a user is (EU/EEA, UK, a US state, Israel, Singapore) - check whether it adds a screen, step or restriction for users. If it does (cookie consent, age gates, consent prompts, marketing opt-in), switch it on only for users in that location. If it adds no friction for other users (a notice, a privacy-policy section, a rights flow, an opt-out link), apply it to everyone as one shared implementation; no location gate is needed. Determine location from the request IP (Cloudflare `CF-IPCountry` / `cf-region` headers when the app sits behind Cloudflare, otherwise an IP-geolocation lookup) and the client timezone (`Intl.DateTimeFormat().resolvedOptions().timeZone`, or the device timezone in a native app). When neither gives a location, or they disagree, assume the worst: apply the strictest rule set that could apply. Company-level duties (registrations, representatives, records, vendor contracts) still follow the markets.
5. If a technical fact can be found or a technical step can be run with a CLI, skill or MCP tool - do it yourself instead of asking the user (see **Infrastructure steps**).
6. Data retention is fixed by the company, never asked: anonymous analytics is kept indefinitely; user data is kept while the account is active and erased when the account is deleted (backups expire on their own schedule). Check the analytics really is anonymous — no user ID, device ID, persistent cookie ID or full IP stored. If it stores any of these it is personal data, so the forever rule does not cover it: report that gap. A saved answer on the report that says otherwise wins for that card.

Never ask the user a legal, business or market question. The one company fact you may ask is a fact a fix cannot be written without and that no page, git history or store metadata shows (for example the legal name); it is a fact, not a judgment.

## Arguments

Parse `$ARGUMENTS`:

| Argument | Default | Meaning |
|---|---|---|
| artifact URL | found via Artifact `action: "list"`: the newest "… Compliance Audit" artifact whose `data-repo` matches this repo; ask if none or several match | the report to apply |
| `--planner <model>` | `opus` | model for planning subagents |
| `--implementer <model>` | `sonnet` | model for implementing, review, test and merge-conflict subagents |
| `--base <branch>` | the plugin setting `default_base_branch` (`${user_config.default_base_branch}`); when that is empty or still contains the text `user_config`, the repository's default branch (`gh repo view --json defaultBranchRef -q .defaultBranchRef.name`) | PR base branch; every card branches from it and merges into it |
| `--branch-prefix <prefix>` | `compliance/` | prefix of each card's branch; replaces `compliance/` in Step 1.4 and Step 3 |

Run from the root of the audited repo. All paths below are relative to `${CLAUDE_PLUGIN_ROOT}/skills/apply/`.

## Standing permissions and overrides

The user who invokes this skill grants, for its whole run: creating branches, committing, pushing, opening PRs against `--base`, editing PR bodies, enabling auto-merge, merging `--base` into the card branch, and updating card statuses on the report. Do not stop to confirm these, even where a called skill (e.g. `finalize-pr` step 5) would normally ask.

It also grants infrastructure steps a card needs (see **Infrastructure steps**).

Two rules override the skills you call:

1. **No follow-up issues.** Anything unresolved that a review, test plan or implementer surfaces about this card's change gets fixed on this card's branch — spawn another implementer subagent, add sessions if needed. Never run `write-issue`, never open a GitHub issue, never leave a "Follow-ups" section.
2. **Leave pre-existing issues alone.** Do not implement, close, comment on, or reference (`Closes #…`) any GitHub issue that existed before this run, even if related. Problems that predate this card and are not caused or touched by it stay out of the PR.

## Infrastructure steps

Run every technical step yourself when a CLI, skill or MCP tool can do it — never ask the user "who will do X" for something you can do. On Railway load the `use-railway` skill; for Cloudflare (R2 is the usual off-Railway backup target, plus DNS and the `CF-IPCountry` header) load the Cloudflare skills (`cloudflare:wrangler`, `cloudflare:cloudflare`). Examples: enable or check volume backups, add a Railway cron service that `pg_dump`s to R2, create the R2 bucket and its lifecycle rule, set new service variables, read settings to answer a planning question, and run and record a restore test.

- **Restore test:** restore the latest backup (Railway volume backup or the newest R2 dump) into a throwaway target — a temporary Postgres service in a temporary Railway environment — never into a production database or volume. Check that it starts and that row counts of the main tables match production, then delete the temporary target. Record the date, backup used, checks and result in the repo (e.g. `docs/restore-tests.md`) on the card's branch, so the PR carries the evidence.
- **Never destructive:** do not delete, overwrite or restore over production data, volumes, services or buckets, and do not change existing production variables. A fix that needs one of these is **Stuck**.
- **Not logged in:** ask the user to run `! railway login` or `! wrangler login`, then continue. Only when they cannot, the step is **Stuck**.
- Never print or copy secret values; read variable names only.

## Step 1 — Load the cards

1. Read the artifact (`Artifact action: "read"`). Save the HTML to your scratchpad and run:
   ```bash
   python3 ${CLAUDE_PLUGIN_ROOT}/skills/apply/scripts/parse_cards.py <scratch>/report.html > <scratch>/cards.json
   ```
   Each card has `id` (the #N shown on the page), `sid` (title slug, the db key), `severity`, `risk`, `title`, `sections` (Rule, What the rule says, What we found, What to do, Owner), `questions` and `suggestions` (same length as `questions`; the audit's prefilled answer for a question, with its evidence, or `""` when it had none).
2. Read the page's shared state with `ArtifactData` (load it via ToolSearch if deferred): `list` the `status` collection (doc id = `sid`, field `s`: `prog` / `done` / `wont`) and the `answers` collection (doc id = `<sid>--<question index>`, field `t`).
3. Keep every card whose status is not `done` or `wont`. Attach each card's answers to its questions by index; a question with no saved answer is **open**. A suggestion the user has not confirmed is not an answer: its question stays open, but the suggestion is kept with it.
4. Cards already `prog`: check for an existing branch or PR named `compliance/<id>-*` (`gh pr list --head …`, `git branch -a`). If a PR is open, resume that card at Step 3.7; if merged, mark it `done` and drop it; otherwise restart it from Step 3.1.

## Step 2 — Order the cards

Build a dependency graph and topologically sort it. A card depends on another when its fix needs the other's result to exist or to be described truthfully. Typical edges:

- **Legal documents last.** Privacy policy, terms/EULA, cookie policy, DPA, sub-processor list, imprint, accessibility statement and store privacy labels describe what the product does, so they depend on every card that changes data collection, retention, consent, deletion, vendors, AI or payments.
- Data-model, auth and security foundations before features built on them (e.g. account-deletion backend before the in-app delete button, consent storage before gating analytics on consent).
- Store-console and registration cards (owner founder only) after the code they declare.

- Location detection (IP via `CF-IPCountry` or geolocation, plus client timezone, strictest rules when unknown — decision rule 4) before every card that gates a duty on the user's location.

Ties break by risk (high first), then card id. A card whose fix lies outside the repo but can be done with Railway, Cloudflare, `gh` or another CLI/MCP tool is implemented by you (see **Infrastructure steps**); record what you did in a PR when the card also changes the repo, otherwise in the card's final-report line, and mark it `done`. Only owner-only cards no tool can reach (a store console setting, a registration, signing a contract) are set aside for the final report; do not plan or mark them. Cards with a mixed owner: implement the repo part, list the rest in the PR body.

Print the order as one line per card (`#id title — depends on #x, #y`), then start without waiting.

## Step 3 — For each card, in order

Before each card: working tree clean (if not and the changes are not yours, that is **Stuck**), then
```bash
git fetch origin <base> && git switch -c compliance/<id>-<sid> origin/<base>
```
Set the card's status to `prog` (ArtifactData `set`, collection `status`, doc `sid`, data `{"s":"prog"}`).

### 3.1 Plan — `--planner` subagent

Spawn one Agent (`model: <planner>`, general-purpose). You decide nothing about the fix yourself; the planner reads the code and writes the plan; the user's answers decide every choice. Give the planner:

- the full card (all sections), the answered questions with their answers, and the open questions (each with its unconfirmed suggestion, if any);
- the repo path and base branch;
- the Decision rules above and this instruction: *"Write a concrete implementation plan for this compliance fix in this repo: files to change, data/migration steps, UI copy, tests, and how to verify. Base every decision on the card and the user's answers. Decide every legal choice (what the law requires, wording, which reading to follow) by decision rules 1-3 and never ask it: do the minimal work that makes us compliant, and where the law can be read more than one way take the most lenient defensible reading. Duties that apply only to users in one location and add a screen, step or restriction are gated on the user's location; duties that add no friction are applied to everyone (decision rule 4). Answer technical facts yourself with the repo, the Railway and Cloudflare skills and other CLIs before asking, and plan infrastructure steps (backups, restore tests, buckets, cron services) as steps Claude runs, not as tasks for the user. Ask a technical question only where the chosen legal stance can be implemented in several ways (UX choice, vendor, which accounts are affected), as a question with 2–4 concrete options; also ask a fact only the user knows that the fix cannot be written without (for example the company's legal name when no page, git history or store metadata shows it). That is a fact, not a legal question. Return: (1) the plan (with placeholders where a question is pending); (2) the list of technical questions; (3) a "Legal decisions" list, one entry per legal choice: the question the law leaves open, the decision taken, why it is defensible (rule and article with a source link), the facts about this product it rests on (data, users, markets, vendors, code behaviour, file or PR refs), and what a lawyer should confirm."*

If technical questions come back (plus any open card questions the plan actually depends on), ask the user with AskUserQuestion — up to 4 per call, concrete options. When the question has an unconfirmed suggestion, offer it as the first option, marked recommended, and say what evidence it came from; otherwise put a recommended option first only when the code or answers point to one. Send the answers back to the same planner (SendMessage) and repeat until it returns a plan with no open questions. Never fill a gap with your own judgment to keep moving; waiting for the user here is expected.

Write the final plan to `.planning/SPEC.md`. Check that `.planning/` is gitignored; if not, keep it out of commits (`git add` explicit paths only).

### 3.2 Split — `/plan-tools:split-plan`

Invoke `plan-tools:split-plan` on `.planning/SPEC.md`. Do not wait for the user to review the session list. If it reports the plan fits one session, it writes no session files — go to 3.3 single-session.

### 3.3 Implement — `--implementer` subagents

- **Split:** invoke `plan-tools:plan-split-implment`, telling it to use `model: <implementer>` for each session subagent and that the branch already exists. If its blocker check returns a checklist that needs the user's own credentials or console access, that is **Stuck**.
- **Single session:** spawn one Agent (`model: <implementer>`) with the plan: implement it exactly, run the relevant tests, commit, and report what it did and anything unresolved, plus this instruction: *"In your report, list every change you made and anything important that failed, that you assumed, or that you did not run, read or test. State as fact only what your tool results show. Leave out routine steps."*

### 3.4 Absorb discovered work

Whatever the implementers report as unresolved, broken, or "should also be fixed" for this change: fix it now on this branch with another implementer subagent (append a session to `.planning/sessions/` if the plan was split). This is rule 1 — nothing becomes a follow-up. Pre-existing, unrelated issues stay untouched (rule 2).

### 3.5 Finalize and raise the PR — `/plan-tools:finalize-pr`

Invoke `plan-tools:finalize-pr` with args: `base: <base>; use model <implementer> for subagents; no follow-up issues — fix every residual item on this branch (skip step 4, loop back to an implementer instead); permission to push and create the PR is already granted; PR body must include the test plan and its results`.

- The test plan runs **once**, inside finalize-pr. Do not run it again later (not after residual fixes, not after base merges).
- After the PR exists, make sure its body has a **Test plan** section listing each check and its result (pass / fixed / not run + why). If finalize-pr's body lacks it, add it with `gh pr edit <pr> --body-file <file>`. Also include: `Compliance audit card #<id>: <title>`, the rule, any part of the card left to the founder or lawyer, and a **Legal decisions** section holding the planner's "Legal decisions" list (plus any the implementers added). This is the durable record: it survives a resume or restart, and the lawyer review page is built from it.
- PR base must be `<base>` (`gh pr create --base <base>`); fix with `gh pr edit --base <base>` if wrong.

### 3.6 Auto-merge

```bash
gh pr merge <pr> --auto --squash
```
If the repo does not allow auto-merge, that is **Stuck**.

### 3.7 Wait for the merge

Run the bundled poller in the background (Bash `run_in_background: true`) and act on its exit code when it finishes:

```bash
bash ${CLAUDE_PLUGIN_ROOT}/skills/apply/scripts/wait_pr.sh <pr> 60 6
```

| Exit | Meaning | Action |
|---|---|---|
| 0 | merged | go to 3.8 |
| 10 | `BEHIND` or `DIRTY` — other collaborators moved `<base>` | `git fetch origin <base> && git merge origin/<base>`; on conflicts spawn an implementer subagent to resolve them keeping both sides' intent and report how each was resolved, anything dropped and what was not tested; push; rerun the poller. Expect this several times per PR. |
| 30 | a check failed | read the failing job log (`gh run view --log-failed`), spawn an implementer subagent to fix and to report every change, assumption and anything not tested; push, rerun the poller. Third failure on the same check → **Stuck**. |
| 20 | closed without merging | **Stuck** |
| 40 | still open after 6 h (usually a required review) | **Stuck**; wait |

### 3.8 Close out the card

Set the card's status to `done` (`{"s":"done"}`), archive `.planning/` as plan-split-implment describes (if it did not already), `git switch <base> && git pull`, delete the local card branch, and continue with the next card in the order.

## Stuck

Stuck means you cannot make progress without the user and it is not a planning question: auto-merge disabled, PR closed, the same check failing three times, a conflict you cannot resolve without a product decision, credentials or console access needed, a dirty working tree that is not yours, a tool erroring repeatedly. Then:

1. Invoke `ntfy:notify-me` with `now — compliance apply stuck on card #<id>: <one-line reason> (priority 4)`.
2. Tell the user in chat what is blocked and what you need, and wait. Do not skip ahead to the next card — later cards may depend on this one.

## Lawyer review page

After the last card (also when every remaining card is set aside), publish a private Artifact "<product> Legal Review" so a lawyer can go over every legal decision made and every question only a lawyer can answer. Skip it only when there are none of either.

Collect:

1. The report's "Legal stances taken" section, read from the report HTML saved in Step 1.
2. The "Legal decisions" section of every merged card PR: `gh pr list --state merged --limit 200 --json number,url,title,headRefName,body --jq '[.[] | select(.headRefName | startswith("<prefix>"))]'`.
3. Every question only a lawyer can answer, including those from cards set aside.

Load the `artifact-design` skill before publishing. Publish a private, static page (no answer boxes, no database). On a re-run, run Artifact `action: "list"` and publish to the existing "<product> Legal Review" `url`.

Every entry is self-contained, because the lawyer does not know the service and reads entries one at a time. Each entry has: the question; the jurisdiction and the rule, with a source link; only the facts about the service that bear on that question (data, users, markets, vendors, code behaviour, PR or `file:line` references); the decision taken and why it is defensible; and what the lawyer should confirm. Write plain English in full sentences, whatever chat mode is active. The page has a short intro and a not-legal-advice note and nothing else: no general description of the service.

## Final report

When every card is merged (or set aside), reply with:

- the Legal Review page link;
- merged cards: `#id title — PR url`;
- cards set aside because their fix is outside the repo and no tool can reach it, each with the owner and the exact action left (from "What to do");
- parts of merged cards left to the founder or lawyer.
