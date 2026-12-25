# pre-deploy-tests

Tests an app before it is deployed. The plan skill writes a test plan for the app's logic and its UI on every platform, screen size, orientation and browser it supports, and splits it into test sessions, each with the model that suits it. The run skill executes the sessions, records every bug without fixing it, and publishes a bug review page. The fix skill fixes the bugs you marked Fix on that page, one pull request per batch of bugs that touch the same files, with batches that cannot collide running side by side.

## Install

```
claude plugin marketplace add wovemind-sg/claude-marketplace
/plugin install pre-deploy-tests@wovemind
```

## Commands

| Command | What it does |
|---|---|
| `/pre-deploy-tests:plan [--full]` | Detects the app type (web, Capacitor, native iOS / Android), confirms it with you along with device sizes, orientations, browsers, the test target and the highest model, then writes `.pre-deploy-tests/SPEC.md` and splits it into test sessions with `/plan-tools:split-plan`, each with a model from `/model-picker:pick-model`. Uses `user-flows.md` when present. Tags every test item as logic or UI and core or extended, so the run can test less at a lower depth. Drops duplicate tests, finds what each test needs (outside services such as bot checks, mail and sign-in, other app settings, tools), meets those needs itself with the tools it has (Railway, Google, Cloudflare, Stripe and others, read-only; every write is shown to you for approval first), tells you how to do the rest and checks it, and leaves out tests no lane can do. A later run plans only what changed since the last plan; `--full` plans everything again. Commits only `.pre-deploy-tests/record.json` (after asking) and publishes a `pre-deploy-tests` commit status. |
| `/pre-deploy-tests:run [--depth smoke\|standard\|full] [--fail-fast]` | Asks for a depth (or takes `--depth`): **smoke** (core items once in Chromium, a page sweep at phone and desktop, stops at the first Blocker), **standard** (every item once in Chromium, the saved scripts replayed on a pairwise set of browsers and sizes) or **full** (one agent per platform copy at every size, as in 1.0). Shows the model per stage, the cheapest that fits from `/model-picker:pick-model`, and asks once. Runs the project's unit and user-flow tests first (the gate), then a scripted screenshot and page-check sweep, then the test agents, on a pool of lanes, each with its own app and database (one shared build; databases cloned from one template when Postgres). On an integration environment, one lane. Agents change no code: each bug is reproduced 3 times (by script where one exists) and recorded with steps, a screenshot or recording, the reproduction script and a fix prompt in `.pre-deploy-tests/bugs/`. Publishes a private bug review page with a ready / not-ready verdict, the depth, what it did not test, the time per stage and a Fix / Skip choice per bug. Starts a lane with the settings a session needs, re-checks the plan's needs before it starts, and lists the tests the plan left out under "Not tested". Resumes an interrupted run. |
| `/pre-deploy-tests:fix [artifact url]` | Fixes the bugs marked Fix on the bug review page. A planning subagent predicts the files each fix changes and which fixes depend on others; bugs that share files go in one PR (up to five), and PRs that share no file run side by side in waves, in dependency order, highest severity first. Each batch runs in its own subagent, worktree, port and database, with a model from `/model-picker:pick-model`: it reproduces each bug, fixes it, re-runs the reproduction and takes an "after" capture for UI bugs, then finalizes with `/plan-tools:finalize-pr`. Each PR is squash auto-merged and watched with `/plan-tools:monitor-pr`; the next wave starts after the current one ends. Asks about undecided bugs, the highest model and the wave size first. Updates each card with its status, PR link and "after" capture. A bug that does not reproduce, or a PR that gets stuck, is marked on its card and the run goes on; bugs that depend on it are marked "waits on" and left for the next run. |

## Example

```
/pre-deploy-tests:plan
```

1. Answer the questions: app type, device sizes, orientations, Firefox, the test target (default branch locally, or an integration environment URL), the highest model.
2. Read the coverage summary (areas, platforms, sizes, sessions with their models) and say go.
3. Approve the writes it asks about (a variable, a redirect URI, a key), do the setup steps it cannot do itself, and check the "Not planned" list in the summary. The sessions are in `.pre-deploy-tests/sessions/` in the main checkout, so deleting a worktree keeps them. The record is committed in the checkout you plan from, with an untracked backup in the main checkout.

```
/pre-deploy-tests:run
```

4. Pick the depth (standard is recommended), confirm the model per stage, fix what the preflight lists or continue without it, and accept the suggested lane count.
5. If a unit or flow test fails in the gate, say whether to carry on or stop and publish.
6. Open the bug review page, read the verdict, the depth, what was not tested and the time per stage, and mark each bug Fix or Skip.

```
/pre-deploy-tests:fix
```

7. Say whether to fix the undecided bugs too, pick the highest model, and accept the suggested wave size.
8. Each bug marked Fix lands in a merged PR, shared with the bugs that touch the same files; its card shows "Fixed" with the PR link and the "after" capture, or "Could not reproduce" / "Needs attention" with the reason.

## Requirements

- Plugins `plan-tools`, `model-picker` and `user-flows` (installed with this plugin).
- `git`, and `gh` signed in for the commit status (optional: a failed status is reported, not fatal). The fix skill needs `gh` signed in, and auto-merge allowed in the repository.
- For the run, per platform copy: `playwright-cli` (Chromium, WebKit, Firefox); `uv` when the project has generated user-flow tests (the gate runs them); network access to fetch axe-core for the page sweep (optional: without it contrast is left to the agents); macOS with Xcode (iOS Simulator); the Android SDK with `adb` and an emulator (Android); `ffmpeg` optional, to convert iOS recordings. The run lists what is missing before it starts.

## Environment variables and settings

None. Test credentials are named by environment variables in `.pre-deploy-tests/record.json`; secrets are never stored.

## Opinionated defaults

| Default | Change it with |
|---|---|
| Chromium and WebKit are tested; Firefox only when you say you support it. | the Firefox question |
| Sizes: desktop 1440x900, tablet 820x1180, phone 390x844, small phone 360x640, in every orientation you choose (desktop has no landscape variant). | the device-class and orientation questions |
| The highest model a session gets is Opus; a pick above it gets Opus with one more effort level, at most xhigh. | the highest-model question, asked every run |
| Only `.pre-deploy-tests/record.json` is committed; everything else in `.pre-deploy-tests/` stays local, in the repo's main checkout, so deleting a worktree keeps it (the record also has an untracked backup there). | the `.gitignore` question on the first run |
| A later plan tests only what changed since the last plan; if most of the change is shared code, it plans everything. | `--full` |
| Fix takes only bugs marked Fix; undecided bugs are skipped unless you say otherwise when asked. | the Fix / Skip switch on the page, or the undecided-bugs question |
| The highest model a fix gets is Opus; a pick above it gets Opus with one more effort level, at most xhigh. | the highest-model question, asked every fix run |
| Bugs whose fixes touch the same files share one PR, up to five; each PR is squash auto-merged; PRs that share no file run side by side, up to the wave size suggested from the cores and free RAM (an iOS or Android batch counts two, one iOS batch at a time); the next wave starts only after the current one ends. | the wave-size question, asked every fix run |
| A run tests at standard depth: every item once in Chromium, then scripts on a pairwise set of browsers and sizes (every size-and-orientation combination and every browser at least once). | the depth question, or `--depth smoke` / `--depth full` |
| A test that needs an outside service or another app setting is planned only once the need is ready or checked; a test no lane can do (real wallet payments, live keys) is never planned. | the "Make it ready" questions in the plan |
| A smoke run stops starting new work at the first Blocker; other depths carry on. | `--fail-fast` |
| Scripted stages (gate, sweep, replay, scripted reproduction) use no model; the others use the cheapest model pick-model allows, capped by the plan's highest model. | the stage-model question, asked every run |
