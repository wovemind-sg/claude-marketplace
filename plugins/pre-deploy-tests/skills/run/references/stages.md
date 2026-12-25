# Stages of the run

The details behind `SKILL.md` steps 2 to 10: the depth table, the commands of every scripted stage, and the prompt of every agent. `MATRIX` is `python3 ${CLAUDE_SKILL_DIR}/scripts/matrix.py`, `SCRATCH` the scratch folder outside the repository, `<lane url>` the URL of the lane a unit runs on. Before spawning an agent, fill in every `<...>` and absolute path in its prompt, and write `MATRIX`, `${CLAUDE_SKILL_DIR}` (this skill's folder) and `<abs>` (`MAIN` from `SKILL.md`) out in full, because the agent cannot resolve them. Every `.pre-deploy-tests/…` path in a command or prompt below is `<abs>/.pre-deploy-tests/…`, never relative to a worktree.

## Depths

| | smoke | standard | full |
|---|---|---|---|
| Gate, lane pool, shared build, database clone, merge once, timing | yes | yes | yes |
| Logic items | once, in explore | once, in explore | once, on one copy |
| Items whose flow test passed in the gate | skipped by agents | skipped by agents | skipped by agents |
| Sweep cells | chromium + webkit, phone + desktop, portrait | pairwise | all |
| UI items | explore once on chromium, no replay | explore once, replay on pairwise cells | one agent per copy, every size (as before) |
| Reproduction | script x3 | script x3 | agent x3 (as before) |
| Tiers | core | core + extended | core + extended |
| Fail fast | on | off unless `--fail-fast` | off unless `--fail-fast` |

Native copies (`ios`, `android`) are always tested by an agent, because scripts cannot drive a simulator; the depth narrows only their sizes and tiers:

- `smoke`: phone and the largest chosen device, portrait.
- `standard`: every chosen size in portrait, plus phone in landscape when landscape was chosen.
- `full`: every chosen size and orientation.

## Cells per depth

A cell is one browser at one size and orientation, named `<browser>-<size>[-landscape]` (`chromium-desktop`, `webkit-phone-landscape`). Build the arguments from the record's `profile`:

- `--browsers`: the web copies in play, `chromium` first.
- `--sizes`: the chosen device classes, as `desktop`, `tablet`, `phone`, and `360x640` for `small-phone` (the plan's small phone size).
- `--orientations`: the chosen orientations.

| Depth | Command |
|---|---|
| smoke | `MATRIX cells --browsers <chromium and webkit, those in play> --sizes <phone and desktop; else the smallest and largest chosen> --orientations portrait --mode full` |
| standard | `MATRIX cells --browsers <all> --sizes <all> --orientations <all> --mode pairwise` |
| full | `MATRIX cells --browsers <all> --sizes <all> --orientations <all> --mode full` |

The **explore cell** is `chromium` (else the first web copy in play) at the largest chosen size, portrait. With `--mode pairwise` it is always the first cell printed; the rest are every other size-and-orientation combination once (a desktop has no landscape), with the browsers rotated across them and every browser at least once. The **replay cells** at `standard` are the pairwise cells without the explore cell. Pass cells to `replay` and `sweep` as `--cells <name>,<name>`.

## Stage models

The job descriptions to give `/model-picker:pick-model`, one call per stage:

| Stage | Job description |
|---|---|
| Check triage | Turn automated test results into bug records in a fixed Markdown format: failing unit and end-to-end test output, and JSON hits of coded page checks (sideways overflow, small touch targets, inputs under 16 px, images without alt text, controls without a name, fixed controls off screen, axe-core violations). High volume, each easy to verify. |
| Sweep review | Look at full-page screenshots of the same screen in several browsers and sizes and record visible layout bugs (clipping, overlap, misalignment, broken images, unreadable text) in a fixed Markdown format. |
| Replay triage | Read each failure of a saved browser test script replayed on another browser or size (the error message and a screenshot), decide whether the app or the script is wrong, and record each real app bug in a fixed Markdown format. |
| Merge and dedupe | Merge bug findings from many test agents and scripts into numbered bug records: find duplicates across browsers, sizes and sessions, combine their places, captures and counts, and keep the highest severity. |

## Profile lanes

A session whose `Settings:` line names a profile runs on a lane started with the profile's variables. Take the profile's `env` from `settings_profiles` in the record. Start such a lane when a default lane is free and no default-settings unit is waiting:

1. Stop the lane's app (the process this run started, by its task id).
2. Recreate the lane's database the way the lane was first set up: `db_clone` from `pdt_template`, else `db_setup` and the seed command; in a template project, the steps the worktree's own `CLAUDE.md` gives. The profile's tests must not see data left by default units.
3. Export each variable of the profile before `start`; an empty value means `unset VAR` instead. Start the app in the background as in step 5 and poll `ready_url`.
4. Run the profile's units on this lane one after another. When the profile has no unit left, the lane is free again for the next profile. Nothing else in this run needs default settings by then, because profile units start only after the default units have a lane.

A secret a profile needs is named by its environment variable and is already in the run's environment: export it by name, never print it. The gate and the sweep never run on a profile lane.

## Gate

When there is nothing to run (no `launch.tests` and no generated flow tests), run no gate: record it in timing as skipped, with the reason in `note`, and list it under "Not tested" on the page.

Run on lane 1, from its worktree (`.pre-deploy-tests/worktrees/shared`, or `lane-1` in a template project). An integration target has no lanes: add `git worktree add --detach "<abs>/.pre-deploy-tests/worktrees/gate" <last_planned_sha>` for the gate and use `target.url` as the lane URL.

1. **Unit tests**, when `launch.tests` is set: run it in the worktree and keep its output in `SCRATCH/gate-unit.log`. A non-zero exit is a failure.
2. **Flow tests**, when the repo has generated user-flow tests (`grep -rl "# user-flow: UF-" --include=*.py .` finds their folder, usually `tests/user_flows/`):

   ```
   uv run pytest -m user_flow <dir> --base-url <lane url> --browser chromium --browser webkit [--browser firefox] --junitxml=SCRATCH/gate-flows.xml
   ```

   One `--browser` per web copy in play. Exit code 5 means no test was collected: not a failure. Each test function sits under a `# user-flow: UF-NNN` comment; that maps it to its flow.
3. **Reproduce** each failure: rerun the failed flow tests twice, each time the same command with the node IDs from the first run's `FAILED` lines in place of `<dir>` (not `--last-failed`: a test that passes a rerun drops out of its cache, and with no failures left it runs the whole suite), and the unit test command twice. The count of failing runs out of 3 is the `reproduced` value (`3/3 (gate)`).
4. **Findings:** spawn the check-triage agent (prompt below) with the failing output, `SCRATCH/gate-flows.xml`, the reproduction counts and `bugs/inbox/gate/` as its folder.
5. **Passed flows:** for every item with `Flow test: yes` whose `UF-NNN` tests passed on every web copy in play, write `T-NNN, all, -, pass (gate flow test)` to `bugs/inbox/gate/results.md`.

## Sweep

Runs only when a web copy is in play. Routes: the union of the record's `sessions[].screens` (web routes only, comma-separated). On an app with a login, pass the `login.js` the first explore (or copy-test) unit wrote; the routes then load as the test account.

```
MATRIX sweep --url <lane url> --routes /,/signup,/account --cells <depth's cells> --out SCRATCH/sweep [--axe SCRATCH/axe.min.js] [--login .pre-deploy-tests/scripts/login.js]
```

It prints a count of hits per cell, route and check, and writes `SCRATCH/sweep/sweep.json` (every hit, with the element) and one full-page PNG per cell and route under `SCRATCH/sweep/<cell>/`. A route that answered 400 or above shows its `status` in the count (a 5xx is a bug; a 404 is usually a wrong route). A route that redirected shows `redirected_to` in the count and in `sweep.json`; it was not checked itself, so say so when handing the results to the two agents: if it redirected to the login page the login state is missing, so rerun the sweep with `--login` or record the route as not tested. A cell with an `error` or `login_error` exits non-zero: read the error, fix the cause (a route that does not exist, a wrong `login.js`) and run that cell again with `--cells`.

Then two agents, side by side:

- **Check triage** (prompt below) on `SCRATCH/sweep/sweep.json`, folder `bugs/inbox/sweep-checks/`. One finding per check and cause, listing every cell and route it hit; the PNG of each cell is its capture.
- **Sweep review** (prompt below) on the PNGs, folder `bugs/inbox/sweep-review/`.

## Agent prompts

Every agent prompt starts with this block, then adds its own part:

```
You are a test agent for pre-deploy tests. You test and record; you never fix.
Bug record format: read ${CLAUDE_SKILL_DIR}/references/bug-record.md and follow it exactly. Write each finding to <abs folder>/<slug>/ (finding.md and its captures and scripts).
Change no file outside .pre-deploy-tests/ and do not change git state. Do not ask the user questions: anything you cannot do is "blocked" with the reason. An item passes only when all its steps ran and you saw the expected result.
Test credentials are in the environment variables <names>. Never print or write their values.
Run playwright-cli and matrix.py with --out in <abs SCRATCH>/<unit>/, never in the repo root.
End with one line: passed, failed and blocked counts, and the number of Blocker findings.
```

### Check triage

```
Input: <sweep.json, or the gate's failing output, junit XML and reproduction counts>.
Each check hit or failing test is a candidate bug. Group hits with the same check and cause across cells and routes into one finding. Read the code behind each hit (read only) for the suspected cause. Drop a hit only when it is plainly not a bug for a user (a decorative image with empty alt, a 43 px target inside a larger tappable row) and list the dropped ones with the reason in <folder>/results.md.
found by: "sweep, check <name>, <model>" or "gate, <test name>, <model>". reproduced: "check (sweep)" for a coded check; the gate's count for a failing test.
Captures: the sweep PNG of each cell it hit (copy it into the finding folder, named <cell>-<route>.png).
```

### Sweep review

```
Screenshots: <abs SCRATCH>/sweep/<cell>/<route>.png, one per cell and route. Cells: <list>.
For each route, look at its screenshots side by side across the cells. Record layout bugs a coded check cannot see: clipped or overlapping text, misaligned or missing elements, broken images, content hidden behind fixed bars, a layout that differs between browsers at the same size. Ignore what sweep.json already reports (<abs SCRATCH>/sweep/sweep.json).
found by: "sweep, review, <model>". reproduced: "seen in screenshot (sweep)". The screenshot is the capture.
Write <folder>/results.md: one line per route and cell: route, cell, pass | fail <slug> | blocked <reason> (a missing or unreadable screenshot).
```

### Explore (smoke, standard)

One agent per session, with the session's `Model` and `Effort`, on any free lane. Its folder is `bugs/inbox/<NN>-explore/`, its scripts `.pre-deploy-tests/scripts/<NN>/`.

```
Session file: <abs path to .pre-deploy-tests/sessions/session-NN.md>. Read it first and follow its Test rules block.
App: <lane url>. Cell: <explore cell>, <width>x<height>. Test only the web items of these: <T-NNN list: the session's items for this depth, without native-only items and items that passed in the gate>.
Test each item once, at the cell above, driving the browser with playwright-cli (read "One screenshot or one recording outside a comparison" in ${CLAUDE_SKILL_DIR}/references/web.md).

Login: if <abs>/.pre-deploy-tests/scripts/login.js does not exist and the app has a login, write it first: one expression, async page => { ... }, that logs in from BASE with '{{ENV:<email var>}}' and '{{ENV:<password var>}}' as the values (matrix.py fills them from the environment; never write a real value). Write it to login.js.<NN>.tmp and move it with mv -n, so the first agent's copy wins.

For every item with "Kind: ui", save a script <abs>/.pre-deploy-tests/scripts/<NN>/T-NNN.js that code replays on other browsers and sizes:
- one expression, async page => { ... }; BASE (the app URL) is in scope and the page is already logged in;
- navigate relative to BASE (await page.goto(BASE + '/checkout')), never to a fixed host or port;
- never resize or set a viewport; expect things that hold at every size the session lists (an element is visible and inside the viewport, a total is right), and branch on page.viewportSize() where the UI differs by size (a menu behind a toggle);
- move focus with page.keyboard.press(page.context().browser().browserType().name() === 'webkit' ? 'Alt+Tab' : 'Tab'), because WebKit's plain Tab skips links and buttons;
- throw new Error('<what was expected and what happened>') on a failed expectation;
- be safe to run again and alongside copies of itself in other cells (replay runs cells at the same time against one app, database and test account): data it creates carries a unique name (a suffix from Date.now() and a random number), it does not rely on data left by another run, and it does not delete or change data it did not create. An item that cannot meet this gets no script: write "Replay: no <reason>" for it in results.md; it is tested in the explore cell only.
Check every script once: MATRIX replay --url <lane url> --scripts <abs scripts dir> --cells <explore cell> [--login <abs login.js>] --out <abs SCRATCH>/<NN>-explore (--login only when login.js exists). A script must pass where the app is right and fail where you found a bug; fix the script until it does.
"Kind: logic" items are tested here only, by hand or with any script; they get no T-NNN.js.
An item that only applies at another size or orientation than the cell above (a phone-only control, rotation mid-flow) is not blocked: test it by hand once at a size and orientation the session lists (playwright-cli resize), and give it no T-NNN.js.

Name each capture `<cell>[-<n>].png` after the cell (`chromium-desktop`, `chromium-phone-landscape`): desktop has no orientation suffix, only a phone or tablet in landscape ends in `-landscape`.

Reproduce each bug: a bug with a script by running MATRIX replay on a folder holding only that script, with --repeat 3, and write "reproduced: <failed>/3 (<cell>, script)"; a bug with no script by hand 3 times, as the record format says.
found by: "explore, session NN, T-NNN, <model>".
Write <abs>/.pre-deploy-tests/bugs/inbox/<NN>-explore/results.md: one line per item: T-NNN, <cell>, pass | fail <slug> | blocked <reason>.
```

### Replay (standard)

Scripted, no model, on any free lane, after the session's explore unit. Skip it when the session has no saved scripts.

```
MATRIX replay --url <lane url> --scripts .pre-deploy-tests/scripts/<NN> --cells <replay cells> [--login .pre-deploy-tests/scripts/login.js] --out SCRATCH/replay-<NN> [--jobs 1 on an integration target]
```

Pass `--login` only when `login.js` exists (an app with a login).

It prints and writes `SCRATCH/replay-<NN>/replay.json`: per cell, per script, each run's `pass`, `error`, `screenshot`, `start` and `end`. With no failure, write a pass line per script and cell to `bugs/inbox/<NN>-replay/results.md` and spawn no agent. With failures, spawn the replay-triage agent:

```
Replay results: <abs SCRATCH>/replay-<NN>/replay.json. Scripts: <abs>/.pre-deploy-tests/scripts/<NN>/. Session file: <abs session file>.
Each failed run is a saved script that passed at <explore cell> and failed at another cell. Read its error and screenshot and the script. Decide: the app is wrong at this cell (a real bug), or the script is (a selector or expectation that does not hold at this size). Drop script problems: list each in results.md as "blocked script problem: <why>".
For each real bug, even one the explore unit already recorded, reproduce it (a replayed place is never recorded from the one failing run): MATRIX replay on a folder holding only that script, --cells <the failing cells> --repeat 3 [--login <abs login.js>, when it exists] --out <abs SCRATCH>/repro-<NN>, and write "reproduced: <failed>/3 (<cell>, script)". The failure screenshot is the capture.
found by: "replay, session NN, T-NNN, <model>".
Write <abs>/.pre-deploy-tests/bugs/inbox/<NN>-replay/results.md: one line per script and cell: T-NNN, cell, pass | fail <slug> | blocked <reason>.
```

### Copy test (full) and native (every depth)

One agent per session and copy, with the session's `Model` and `Effort`. Folder `bugs/inbox/<NN>-<copy>/`.

```
Session file: <abs path to .pre-deploy-tests/sessions/session-NN.md>. Read it first and follow its Test rules block.
Your platform copy: <copy>. App: <lane url>; <simulator or emulator name for ios/android>.
Test these items: <T-NNN list for this depth and copy: logic items only on the copy they list; no item that passed in the gate>, at these sizes and orientations: <the session's sizes for this copy; for native, the sizes the depth keeps>.
Captures: <web copies> read the section "One screenshot or one recording outside a comparison" of ${CLAUDE_SKILL_DIR}/references/web.md (add --browser <copy> for webkit and firefox). <ios/android> read "iOS simulator" or "Android emulator", and "Rotation and tablets", in ${CLAUDE_SKILL_DIR}/references/native.md. A static bug gets a screenshot; a bug with movement gets a recording.
<first web copy-test unit at full, app with a login, no login.js yet: write login.js as the explore prompt says, for the sweep.>
Reproduce each bug 3 times before recording it and write the count. Save every script you used to reach or show a bug next to its finding.
found by: "<copy test | native>, session NN, T-NNN, <model>".
Write <abs>/.pre-deploy-tests/bugs/inbox/<NN>-<copy>/results.md: one line per test item and size: T-NNN, size, orientation, pass | fail <slug> | blocked <reason>.
```

## Merge and number

One agent with the merge-and-dedupe stage model, after every unit has ended:

```
Merge every finding in <abs>/.pre-deploy-tests/bugs/inbox/ into numbered bugs. Follow the steps below exactly.
```

followed by these steps, pasted into the prompt:

0. A finding seen again in a replay keeps its own `--repeat 3` count; never write `1/1`.
1. Read every `finding.md` in every inbox folder (`gate`, `sweep-checks`, `sweep-review`, `<NN>-explore`, `<NN>-replay`, `<NN>-<copy>`), against the format in `${CLAUDE_SKILL_DIR}/references/bug-record.md`.
2. **Duplicates:** findings with the same symptom on the same screen in different copies, cells, sizes, orientations, stages or sessions, or plainly the same cause, are one bug that lists every place under `where` and every stage under `found by`. Also compare against the `bugs/BUG-NNN/` folders already there (from a run before a resume): the same bug seen again gets its new places added, not a new number. Read every `results.md` too: a fail line that names a slug from another folder (a replay that failed the same way as its explore finding) adds its cell to that finding's places.
3. **Number** each new bug `BUG-NNN`: one more than the highest existing number, three digits. Write `bugs/BUG-NNN/bug.md` (id filled in, also in the "Fix prompt" title and script path; places, reproduction counts and captures combined; the highest severity found), move its captures into `bugs/BUG-NNN/captures/` named `<cell>[-<n>].<ext>` for web (`chromium-desktop`, `webkit-phone-landscape`) and `<copy>-<size>-<orientation>[-<n>].<ext>` for native, and its scripts to `bugs/BUG-NNN/repro.<ext>` (`repro-<copy>.<ext>` when they differ). A bug found by a saved item script gets that script as `repro.js`; under "Reproduction script" write how to run it: copy it into an empty folder as `T-NNN.js` and run `python3 ${CLAUDE_PLUGIN_ROOT}/skills/run/scripts/matrix.py replay --url <app url> --scripts <that folder> --cells <cell> --repeat 3 --login .pre-deploy-tests/scripts/login.js --out <scratch folder>` (leave out `--login` when the app has no `login.js`; the login placeholders are filled from the same environment variables). Check that every UI bug has a capture of the right kind; a moving bug without a recording is incomplete, so say so under Captures.
4. Keep every `results.md` as `bugs/results/<folder name>.md`. Delete the inbox folders only after every capture and script in them has been moved into its `BUG-NNN` folder.
5. List each finding you could not merge, with the reason, and leave its inbox folder in place. Then end with one line per session: `Session NN: <n> new bugs, <m> seen again`, and one for gate and sweep.

## Timing

`.pre-deploy-tests/timing.json` is one JSON object; append one entry per stage and per agent or script run, and never rewrite earlier entries (a resumed run adds to them). An agent spawned in the background ends when its completion notification arrives, not when the spawn call returns: take its end time then.

```json
{"depth": "standard", "entries": [
  {"stage": "gate", "unit": "gate", "session": null, "model": "script", "effort": null, "start": "2026-12-10T04:00:00Z", "end": "2026-12-10T04:03:10Z"},
  {"stage": "explore", "unit": "explore 01", "session": "01", "model": "sonnet", "effort": "medium", "start": "...", "end": "..."}
]}
```

Stages: `setup`, `gate`, `sweep`, `check triage`, `sweep review`, `explore`, `replay`, `replay triage`, `copy test`, `native`, `merge`, `publish`. For the page and the report, a stage's time is its wall-clock span, from its first entry's start to its last entry's end, because its units overlap; the total is the span of all entries.

## Not tested

The list on the page and in the report, built in step 2 and completed after the merge:

- `smoke`: the extended items (T-NNN numbers and titles); every cell outside the smoke cells (landscape, tablet and other sizes, Firefox); UI items tested only at the explore cell.
- `standard`: the cells outside the pairwise set; UI items whose replay was dropped as a script problem or that have "Replay: no <reason>" in results.md, with their cells.
- `full`: nothing by depth.
- Every depth, the plan's and preflight's left-outs, each with its reason: the record's `not_planned` entries; the items left out at preflight (the missing copy, tool or need); the items of a settings-profile session on an integration target ("needs other app settings"). Their count goes on the verdict line.
- Every depth: the gate, when it had nothing to run (skipped, with the reason); items left `blocked`, and sessions that never started (fail fast or a stop after the gate).
