---
name: run
description: Run the pre-deployment test sessions written by /pre-deploy-tests:plan at a depth you choose (smoke, standard or full) — a gate of the project's unit and user-flow tests, a scripted screenshot and page-check sweep across browsers and sizes, test agents that explore each session once and save scripts that code replays on the other browsers and sizes, and one agent per platform copy at full depth — on a pool of lanes, each with its own app and database, with the cheapest model per stage from /model-picker:pick-model. Records every bug with a reproduction, captures and a fix prompt without changing app code, and publishes a private bug review page with a Fix / Skip choice per bug, a ready / not-ready verdict and the time per stage. Use whenever the user wants to run, execute or continue the pre-deploy tests, "test the app now", "run the QA sessions", "is it ready to deploy", a quick smoke test before deploying, or resume an interrupted test run, even if they do not say "run". Not for writing the plan (use /pre-deploy-tests:plan) or fixing the bugs (use /pre-deploy-tests:fix).
argument-hint: "[--depth smoke|standard|full] [--fail-fast]"
---

# Run the pre-deploy tests

Execute the test sessions in `.pre-deploy-tests/sessions/`, record what breaks, and publish the bug review page. Test agents test and record; nobody fixes anything in this run, because a fix made mid-test changes what the other sessions are testing. Fixing is `/pre-deploy-tests:fix`, after people have chosen what to fix on the page.

The run is fast because the expensive work, a model driving a browser, happens once: code repeats it on the other browsers and sizes (`matrix.py`), and work that needs no judgment never gets a model. Read `${CLAUDE_SKILL_DIR}/references/stages.md` now: it holds the depth table, every stage's commands and the agent prompts this file refers to.

**Where the files live.** Work happens in worktrees and a deleted worktree takes its files with it, so every `.pre-deploy-tests/…` path below (except `record.json`, see **The record**) means `MAIN/.pre-deploy-tests/…`, in the repository's main checkout, whichever checkout you run in. If the working tree is not a git repository, stop and say this skill needs git. Otherwise find `MAIN` once and use it for every path (and for `<abs>` in agent prompts):

```
MAIN=$(git worktree list --porcelain | awk 'NR==1{sub(/^worktree /,""); p=$0} NR==2{print (/^bare/ ? p "/pre-deploy-tests" : p); exit}')
```

`MAIN` is the first `worktree` path of `git worktree list --porcelain` (the main worktree). In a bare-repo layout (that entry is followed by `bare`) there is no main checkout, so `MAIN` is a folder inside the bare repo, in no worktree; with `--separate-git-dir` or a submodule git reports the git directory, which is also outside every worktree. Run git commands from the current checkout root (`git rev-parse --show-toplevel`); only the file paths move.

**Old location:** if the current checkout root is not `MAIN`'s checkout, `MAIN/.pre-deploy-tests/` holds nothing but `record.json` or `record.backup.json` (or is empty or missing; those alone must not block this), and the current checkout root has a `.pre-deploy-tests/` with other files, move those files into `MAIN/.pre-deploy-tests/`, say so in one line and continue.

**The record.** `record.json` is the one exception to `MAIN`: it lives in the current checkout's `.pre-deploy-tests/record.json` (committed there, so the main checkout never goes dirty), and the plan also writes an untracked backup, `MAIN/.pre-deploy-tests/record.backup.json`. Read the current checkout's `record.json` first, else the backup. In the main checkout itself the two are the same folder.

**Absolute paths in commands.** A relative `.pre-deploy-tests/…` in a shell command or an agent prompt resolves in the current checkout or a lane worktree, not in `MAIN`. Write every such path as `$MAIN/.pre-deploy-tests/…` (an absolute path in agent prompts).

`MATRIX` is `python3 ${CLAUDE_SKILL_DIR}/scripts/matrix.py`. `SCRATCH` is a scratch folder outside the repository (the session's scratchpad, else `mktemp -d`): `matrix.py` output, `axe.min.js` and playwright-cli runs go there, never into the repo root.

## 1. Arguments, the plan and resume

- `$ARGUMENTS` may hold `--depth smoke|standard|full` and `--fail-fast`. Ignore anything else and say so.
- If `.pre-deploy-tests/progress.md` is missing, or the record is missing (neither the checkout's `.pre-deploy-tests/record.json` nor `MAIN/.pre-deploy-tests/record.backup.json`), tell the user to run `/pre-deploy-tests:plan` first and stop.
- Read `.pre-deploy-tests/record.json` (`schema` 1, 2 or 3; `platform_copies`, `target`, `launch`, `profile`, `model_cap`, `needs`, `settings_profiles`, `not_planned`, `sessions`, `last_planned_sha`; a schema 1 record has no `launch.tests` or `launch.db_clone`: treat them as `null`; a record below schema 3 has no `needs`, `settings_profiles` or `not_planned`: treat them as empty), `.pre-deploy-tests/CLAUDE.md` and `progress.md`. Each session file starts with `Model:`, `Effort:`, `Platform copies:` and `Covers:` lines, then an optional `Settings: <profile>` line (a missing line means `default`), and each test item carries `Kind:`, `Tier:`, `Flow test:`, `Needs:` and `Settings:` lines.
- **Untagged plan:** an item with no `Kind:` or `Tier:` line counts as `ui` and `core`, one with no `Flow test:` line as `no`, one with no `Needs:` line as `none` and one with no `Settings:` line as `default`, so it runs as before. Say once: "This plan was written before items were tagged; a new `/pre-deploy-tests:plan` lets lower depths test less."
- Sessions to run: every `not_started` and `active` one, in number order. An `active` session was interrupted: delete its `.pre-deploy-tests/bugs/inbox/<NN>-*` folders and run all its work units again. `complete` sessions are never re-run; their inbox folders wait for the merge (step 9). If any session is `blocked`, ask once whether to retry the blocked ones (their reason is in the table).
- **Resume:** `.pre-deploy-tests/run.json` holds the depth, fail fast, the stage models and the stages already done (step 4). When it exists, reuse its depth and models without asking again, and skip the stages it lists as done, except `merge`: when this run has any session to run, remove `merge` from `done` first, so the new findings get numbered.
- Nothing left to run and `.pre-deploy-tests/page.json` exists: print the verdict line and page link from it, and stop. Nothing left to run and no page: go to step 9.
- Copies in play: the union of the `Platform copies:` lines of the sessions to run. Web copies are `chromium`, `webkit` and `firefox`; native copies are `ios` and `android`.

## 2. Depth

Use `--depth` when given. Otherwise ask (AskUserQuestion) "How thoroughly should this run test?", with these options, each saying what it skips:

- **Standard (Recommended):** every item once in Chromium, then the saved scripts replayed on a pairwise set of browsers and sizes (every size-and-orientation combination, every browser, and the explore cell, each at least once). Skips the browser and size combinations outside that set.
- **Smoke:** core items only, once in Chromium; the page sweep on Chromium and WebKit at phone and desktop size, portrait. Skips extended items (performance, deeper accessibility, animation, visual consistency, typography), the replay on other sizes and every landscape check. Stops at the first Blocker.
- **Full:** one agent per platform copy at every size and orientation, as before the depth choice existed. Skips nothing; takes the longest.

Fail fast is on at `smoke` and off otherwise; `--fail-fast` turns it on at any depth.

Print the cells the depth tests, from `MATRIX cells` with the arguments in "Cells per depth" in `stages.md`, and, for native copies, the sizes the depth keeps. Print what this depth does not test; keep that list for the page (step 10).

## 3. Preflight

Check everything the copies in play need before any agent starts, so a missing tool shows up now and not halfway through the run:

| Copy or stage | Check |
|---|---|
| chromium, webkit, firefox | `playwright-cli --version`; webkit and firefox also need `playwright-cli install-browser <name>` once (run it if the first `open --browser <name>` fails) |
| ios | macOS with Xcode: `xcrun simctl list devices available` lists an iPhone (and an iPad when the session sizes include tablet) |
| android | `adb version` and `emulator -list-avds` list a phone (and a tablet AVD when needed) |
| ios, with landscape in its sizes | Accessibility permission for the terminal (rotation sends a keystroke): `osascript -e 'tell application "System Events" to UI elements enabled'` prints `true`; if not, the user grants it in System Settings > Privacy & Security > Accessibility |
| any native recording | `ffmpeg -version` (optional: without it iOS recordings stay `.mov`) |
| gate, when the repo has generated flow tests | `uv --version`, then `uv run playwright install chromium webkit` (and `firefox` when it is in play) in the worktree |
| sweep | `curl -sSfL https://cdn.jsdelivr.net/npm/axe-core@4.14.1/axe.min.js -o SCRATCH/axe.min.js`, then check `shasum -a 256 SCRATCH/axe.min.js` (or `sha256sum`) prints `29348999450cdf2849a8e70b7912fc2da85a849da39c0d0d5394f51d4a9ed95c`. Without network, or on a hash mismatch (say so, and delete the file), say so in one line: the sweep runs without axe-core and contrast is left to the test agents. |

- **Credentials:** `launch.test_account` (or `.pre-deploy-tests/CLAUDE.md`) names the environment variables that hold test credentials. Check each is set (`[ -n "$VAR" ]`); never print a value.
- **The app answers:** integration target: `curl -sSL -o /dev/null -w '%{http_code}' <target.url>` returns 2xx or 3xx. Local target: step 5 starts each lane's app and waits for `ready_url`.
- **Needs:** for every entry of `needs` with status `ready` that a session to run uses, check each variable in its `env` is set (`[ -n "$VAR" ]`, never print it), then run its `check`. The plan checked these once; a key, redirect URI or sandbox account may have changed since. A `check` that names `{port}` needs a running app: on a local target run it in step 5 once lane 1 answers, and handle a failure the same way as the rest of this list. Run checks with the same read-only care as the plan did; a check never changes anything.

List what is missing in one short list. Then ask (AskUserQuestion): "I'll fix it, then continue" (Recommended) or "Continue without it". On continue, what cannot run is left out: the items that need the missing copy, tool or need move to the "Not tested" list on the page, and their session is not marked `blocked`, because a gap known before the run starts is not a block. On fix, check again.

## 4. Stage models

Each stage gets the cheapest model that can do its work. Scripted stages (gate, sweep, replay, scripted reproduction) run no model at all.

1. For each model-driven stage the depth uses (check triage, sweep review, replay triage at `standard`, merge and dedupe), invoke `/model-picker:pick-model` once with the job description given for it in "Stage models" in `stages.md`. Turn each answer into the lowercase family word (haiku, sonnet, opus, fable). Model order: Haiku < Sonnet < Opus < Fable. When the matched row of the guide names two models, take the cheaper. If the pick is above `model_cap`, use the cap model with the effort one level higher, up to xhigh (low, medium, high, xhigh); a max pick becomes xhigh.
2. Explore, full-depth copy agents and native agents use each session's `Model` and `Effort` from its session file: the plan already picked them with pick-model.
3. Print one table: stage, model, effort. Scripted stages show "script, no model"; explore, copy and native rows show one line per session with its plan model.
4. Ask once (AskUserQuestion): "Use these models (Recommended)" or "Change a model". On change, ask which stage and which model, then print the table again.

Write `.pre-deploy-tests/run.json`: `{"depth": "...", "fail_fast": true|false, "models": {"<stage>": {"model": "...", "effort": "..."}}, "done": []}`. Add each stage's name to `done` when it ends (`gate`, `sweep`, `merge`).

From here on, write the start and end time of every stage and every agent to `.pre-deploy-tests/timing.json` (format in "Timing" in `stages.md`): take `date -u +%Y-%m-%dT%H:%M:%SZ` just before you start a script or spawn an agent and again when it ends.

## 5. Lanes

A lane is one app and one database that work units run against. More lanes run more units side by side.

- **Integration target: one lane**, no question, `target.url`. Agents and scripts running side by side against one shared environment would change each other's data, so replay runs one cell at a time there (`--jobs 1`).
- **Local target:** read the machine:
  - macOS: cores `sysctl -n hw.ncpu`; free RAM from `vm_stat`: (pages free + inactive + speculative) x the page size in its first line.
  - Linux: cores `nproc`; free RAM is the `available` column of `free -b`.
  - Count the most work units that can run at once (step 6), each `ios` or `android` unit counting as two (a simulator or emulator is heavy). Suggest `max(1, min(that count, floor(cores / 2), floor((free GB - 4) / 4)))`.
  - Ask (AskUserQuestion) with the suggestion first, marked (Recommended), showing the cores and free RAM it came from; the user can type another number.

Set up the lanes (local target; time it as the `setup` stage):

- **Template project** (`profile.template` set): one worktree per lane, `git worktree add --detach "$MAIN/.pre-deploy-tests/worktrees/lane-<n>" <last_planned_sha>`, then `make worktree-env` in it, and start the app the way the worktree's own `CLAUDE.md` says, on the port and database it prints.
- **Any other project:** one shared worktree and build for every lane: `git worktree add --detach "$MAIN/.pre-deploy-tests/worktrees/shared" <last_planned_sha>`. Each lane is one app process from it on its own port (`8100 + n`, checked free with `lsof -i :<port>`) and database `pdt_lane<n>`:
  - With `launch.db_clone`: set up one template database once, `pdt_template` (run `db_setup` with `{db}` = `pdt_template`, then the test-account seed command if `test_account` names one), and start no app on it. Then make each lane's database with `db_clone` (`{template}` = `pdt_template`, `{db}` = `pdt_lane<n>`). Cloning takes seconds; migrating and seeding takes minutes.
  - Without it: run `db_setup` and the seed command for each lane's database.
  - A `pdt_*` database left from an earlier run makes setup fail: these are this skill's own, so drop it (`dropdb <name>`) and run the step again.
  - Start each lane with `start` in the background (Bash with `run_in_background`, never `nohup` or `&`), and poll `ready_url` until it answers (up to two minutes).
- **Native copies:** build and install onto the copy's simulator or emulator with `launch.native_build`, pointed at its lane's app (how to point it is in `.pre-deploy-tests/CLAUDE.md`; if it is not, ask the user once and add the answer there).
- Every unit tests the commit the plan covers. If `origin/<target.branch>` has moved past `last_planned_sha`, say so in one line (a new plan picks up the change).
- A lane whose app does not start: show the last 20 lines of its output and run with one lane fewer. No lane starts: every session ends `blocked` ("app did not start"). Once lane 1 answers, run the needs checks that name `{port}` (step 3).

**Settings profiles.** A session with a `Settings:` line other than `default` runs only on a lane started with that profile's variables (`settings_profiles` in the record). A profile lane is a default lane restarted: the unit waits until a lane is free and no default-settings unit is still waiting, then the lane is restarted with the profile and a fresh database, as "Profile lanes" in `stages.md` says. One lane per profile at a time; the profile's units run there one after another, then the next profile takes a lane. This adds no RAM and does not change the lane-count question. The gate and the sweep run on default-settings lanes only. On an integration target a profile cannot be applied to the shared environment: the items of such a session go to "Not tested" with the reason "needs other app settings", and the session is not `blocked`. A profile lane whose app does not start: show the last 20 lines of its output, end that profile's sessions `blocked` with those lines as the reason, and give the lane to the next profile.

A simulator or emulator takes two lanes while it runs. iOS simulator units run one after another, never side by side, and each keeps one simulator booted at a time (phone, then tablet): iOS rotation sends a keystroke to whichever Simulator window is in front, so two booted simulators can rotate the wrong device. Android emulator and browser units are unaffected.

## 6. Work units

Every stage below becomes work units, and every session's units go into one queue in session order. Whenever a lane is free, start the next unit whose inputs exist and whose session's settings match the lane (step 5); a unit holds its lane until it ends. Print one line per agent as it starts: `<stage> session NN <copy or cell>: <model> <effort>`.

| Unit | Depth | Runs | Lane |
|---|---|---|---|
| Gate | every | first, alone (step 7) | lane 1 |
| Sweep | every | after the gate; on an app with a login, after the first explore unit has written `login.js` | any |
| Explore, one per session | smoke, standard | the session's web items once, at the explore cell | any |
| Replay, one per session | standard | after that session's explore unit | any |
| Copy test, one per session and web copy | full | today's agent per copy | any |
| Native, one per session and native copy | every | an agent on the simulator or emulator, at the sizes the depth keeps | two |

Which items a unit tests: at `smoke`, `core` items only; at `standard` and `full`, every item. Items that passed their flow test in the gate are already done. A `logic` item runs in one unit only, on the copy and size it lists (explore, or that copy's unit at `full`). Every stage's commands and prompts are in `stages.md` under the unit's name.

**Reproduction:** at `smoke` and `standard`, a bug found by a saved script is reproduced by running that script 3 times (`--repeat 3`), with no model. A bug with no script, and every bug at `full`, is reproduced 3 times by the agent that found it, as before. A place seen again in replay is reproduced with the script three times (`matrix.py replay --repeat 3`) before it is recorded, like any scripted reproduction.

**Fail fast:** when it is on, a finding of severity Blocker (an agent's last line counts them; scripted findings are counted when their triage agent ends) stops new units from starting. Units already running finish. Sessions that never started stay `not_started`, and the page says the run stopped early.

An agent that ends without its `results.md` did not finish: spawn it once more; if it fails again, its copy counts as blocked for this session ("agent did not finish").

## 7. The gate

The project's own tests run first, because a failing unit or flow test is a cheap, sure bug, and a flow test that passes means no agent has to repeat that flow. Follow "Gate" in `stages.md`: `launch.tests`, then the generated user-flow tests on every web copy in play against lane 1. Failing tests are rerun twice for the reproduction count, and the check-triage agent turns each failure into a finding in `bugs/inbox/gate/`.

With a failure, at `smoke` stop without asking. At other depths ask once (AskUserQuestion), naming the failed tests: "Carry on testing (Recommended)" or "Stop and publish the gate's bugs". On stop, go to step 9: the sessions stay `not_started` and the verdict is "Not ready".

Every item with `Flow test: yes` whose flow passed on every web copy in play is marked pass in `bugs/inbox/gate/results.md` and left out of every later unit.

## 8. When a session's units end

A session is `active` from its first unit's start. When its last unit ends, set it in `progress.md` to `complete` when every unit ran every item it had (a replay run dropped as a script problem, or an item with "Replay: no <reason>" in its explore results, does not count against it: it goes on the "Not tested" list), else `blocked: <copy>: <reason>` (its bugs still count). Items left out at preflight or by the plan are not run and do not count against it either; a session whose items were all left out is `complete` with nothing run. Its inbox folders stay for the merge, so an interrupted run resumes after the last finished session. Print one line: `Session NN: <passed>, <failed>, <blocked> items`.

## 9. Merge once

After every unit has ended (or fail fast or the gate stopped the run), spawn one merge-and-dedupe agent with its stage model and the prompt under "Merge and number" in `stages.md`. It merges every inbox folder (gate, sweep and every session) into numbered `bugs/BUG-NNN/` folders in one pass, so a bug seen by the sweep, the replay and an agent gets one number. Then add `merge` to `done` in `run.json`.

## 10. Publish the bug review page

1. **Clean up**: stop every app this run started (local target), `git worktree remove --force` each `$MAIN/.pre-deploy-tests/worktrees/*` (on an integration target, the gate's worktree), then `git worktree prune`. Databases stay; list their names in the report so the user can drop them.
2. **Verdict:** "Not ready" if any bug is Blocker or Major, or any planned session is not `complete`; otherwise "Ready". The depth does not change the rule, and neither do tests left out (the record's `not_planned`, preflight left-outs): they are known in advance, not a failed session. When any were left out, the verdict line carries their count, for example "Ready (23 tests not tested)", and the reasons name where they are listed (the "Not tested" section). Keep the reasons (for example "2 Major; session 04 blocked: android: no emulator"; "stopped early: a Blocker at smoke depth").
3. **Fill the page.** Load the `artifact-design` skill once before the first publish. Copy `${CLAUDE_SKILL_DIR}/assets/report-template.html` to `index.html` in a scratchpad folder (`PAGE_DIR`) and fill it by the comments in it: `{{PROJECT}}` is the repository name, `data-repo` is `owner/name` (`gh repo view --json nameWithOwner -q .nameWithOwner`), the verdict and its reasons, the depth, the "Not tested" list (the list from step 2, the record's `not_planned` with each reason, the items left out at preflight with the missing tool or need, and items left blocked), the time per stage from `timing.json` with the model each used, the counts, the session table, and one card per bug, by severity then number. Every field of `bug.md` goes on the card; captures and scripts are linked as `BUG-NNN/captures/<file>` and `BUG-NNN/repro.<ext>`. Escape `&`, `<` and `>` in all text taken from a record, and `"` in attribute values.
4. **Publish** as a private Artifact: `file_path` `PAGE_DIR/index.html`, `icon` `bug`, a one-sentence `description` ("Pre-deploy test run of <repo> at standard depth: Not ready, 1 Blocker, 2 Major, 4 Minor"), `files` mapping each published path `BUG-NNN/captures/<file>` and `BUG-NNN/repro.<ext>` to its file under `.pre-deploy-tests/bugs/`, and exactly these capabilities:

   ```json
   {"db":{"rules":[{"path":"choice","read":"view","write":"admin"},{"path":"status","read":"view","write":"admin"}]},"user":{}}
   ```

   At most 255 files go in one publish: above that, publish the rest in further calls to the returned `url`, each with the same `file_path`. The page title is `<project> Pre-deploy Tests` (the template's `<title>`); the plan and fix skills find the page by that title and its `data-repo`, so keep both.
5. **Published before in this run** (`.pre-deploy-tests/page.json` exists, for example after retrying blocked sessions): run Artifact `action: "list_files"` with its `url` first, then publish to that `url`, so Fix / Skip choices already made stay. A new plan archives `page.json`, so the next plan's run gets a new page and old choices never land on new bug numbers.
6. Write `.pre-deploy-tests/page.json`: `{"url": "<artifact url>", "published_at": "<YYYY-MM-DD>", "depth": "<depth>", "verdict": "Ready|Not ready", "reasons": [...]}`.

Shared state on the page (the fix skill reads and writes it with Artifact `read_db` / `write_db`):

- collection `choice`, doc id = bug id (`BUG-007`), `{"choice": "fix" | "skip"}`. Editors set it with the page's Fix / Skip switch; no doc means undecided.
- collection `status`, doc id = bug id, `{"status": "fixing" | "fixed" | "norepro" | "attention", "pr": "<url or empty>", "note": "<reason>"}`.

## 11. Report

End with: the depth and what it did not test (with the count of tests the plan or preflight left out), the verdict and its reasons, bug counts by severity, blocked sessions with their reasons, the time per stage with its model and the total, databases left behind, and the page link. Say the page is private until the user shares it from claude.ai, and that the next step is to mark each bug Fix or Skip on the page and run `/pre-deploy-tests:fix`.
