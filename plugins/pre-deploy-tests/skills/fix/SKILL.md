---
name: fix
description: Fix the bugs marked Fix on the pre-deploy bug review page published by /pre-deploy-tests:run, batching bugs whose fixes touch the same files into one pull request (up to five) and running batches that cannot collide side by side in waves of subagents, sized to the machine — each batch reproduces, fixes, re-runs the reproduction, takes "after" captures for UI bugs, finalizes with /plan-tools:finalize-pr, squash auto-merges and waits for the merge with /plan-tools:monitor-pr; waves run in dependency order — and update each card's status on the page. Use whenever the user wants to fix, apply or work through the pre-deploy test bugs, "fix the bugs I marked", "go fix them", "I chose what to fix", even if they do not say "fix". Not for planning or running the tests (use /pre-deploy-tests:plan or /pre-deploy-tests:run).
argument-hint: "[artifact url]"
---

# Fix the pre-deploy bugs

Turn every bug the user marked **Fix** on the bug review page into a merged pull request. Bugs whose fixes touch the same files share one PR (a batch, up to five bugs); batches that cannot get in each other's way run side by side, each in its own subagent and worktree (a wave); waves run one after another, in dependency order. You are the orchestrator: a planning subagent predicts the files and dependencies, `waves.py` groups them, batch subagents reproduce, fix, ship and wait for the merge; you run the waves and keep the page up to date. People decided on the page what to fix, so do not second-guess a choice; ask only where the page leaves a gap (undecided bugs, the model cap, the wave size).

**Where the files live.** Work happens in worktrees and a deleted worktree takes its files with it, so every `.pre-deploy-tests/…` path below (except `record.json`, see **The record**) means `MAIN/.pre-deploy-tests/…`, in the repository's main checkout, whichever checkout you run in. If the working tree is not a git repository, stop and say this skill needs git. Otherwise find `MAIN` once and use it for every path (and for `<abs>` in agent prompts):

```
MAIN=$(git worktree list --porcelain | awk 'NR==1{sub(/^worktree /,""); p=$0} NR==2{print (/^bare/ ? p "/pre-deploy-tests" : p); exit}')
```

`MAIN` is the first `worktree` path of `git worktree list --porcelain` (the main worktree). In a bare-repo layout (that entry is followed by `bare`) there is no main checkout, so `MAIN` is a folder inside the bare repo, in no worktree; with `--separate-git-dir` or a submodule git reports the git directory, which is also outside every worktree. Run git commands from the current checkout root (`git rev-parse --show-toplevel`); only the file paths move.

**Old location:** if the current checkout root is not `MAIN`'s checkout, `MAIN/.pre-deploy-tests/` holds nothing but `record.json` or `record.backup.json` (or is empty or missing; those alone must not block this), and the current checkout root has a `.pre-deploy-tests/` with other files, move those files into `MAIN/.pre-deploy-tests/`, say so in one line and continue.

**The record.** `record.json` is the one exception to `MAIN`: it lives in the current checkout's `.pre-deploy-tests/record.json` (committed there, so the main checkout never goes dirty), and the plan also writes an untracked backup, `MAIN/.pre-deploy-tests/record.backup.json`. Read the current checkout's `record.json` first, else the backup. In the main checkout itself the two are the same folder.

**Absolute paths in commands.** A relative `.pre-deploy-tests/…` in a shell command or an agent prompt resolves in the current checkout or a batch worktree, not in `MAIN`. Write every such path as `$MAIN/.pre-deploy-tests/…` (an absolute path in agent prompts).

## 1. Guards and the page

- If the `plan-tools` plugin is not installed (`/plan-tools:finalize-pr` is not in the skill list), tell the user to install it (`/plugin install plan-tools@wovemind`) and wait.
- If the `model-picker` plugin is not installed (`/model-picker:pick-model` is not in the skill list), tell the user to install it (`/plugin install model-picker@wovemind`) and wait.
- **The page:** the artifact URL in `$ARGUMENTS`; else `url` in `.pre-deploy-tests/page.json`; else run Artifact `action: "list"` and take the newest artifact titled "… Pre-deploy Tests" whose `<main data-repo>` matches this repo (`gh repo view --json nameWithOwner -q .nameWithOwner`). Ask if none or several match.
- Read the page (Artifact `action: "read"`, `url`) and save its HTML as `index.html` in a scratchpad folder (`PAGE_DIR`): you republish from it in step 4. Each bug is an `<article class="bug" data-id="BUG-NNN" data-sev="...">`.
- Read the shared state with Artifact `read_db`, `db_op: "list"`, following `next_cursor` to the end: collection `choice` (doc id = bug id, `{"choice": "fix" | "skip"}`; no doc = undecided) and collection `status` (doc id = bug id, `{"status": "fixing" | "fixed" | "norepro" | "attention", "pr", "note"}`).
- **Bug records:** `.pre-deploy-tests/bugs/BUG-NNN/bug.md` (format in `${CLAUDE_PLUGIN_ROOT}/skills/run/references/bug-record.md`), its `captures/` and `repro.*`. When the folder is missing (the run happened on another machine), save the card's text from the page as `bug.md` in the same layout and fetch its script with Artifact `read_file` (`BUG-NNN/repro.<ext>`) into that folder.
- Read `.pre-deploy-tests/record.json` (`target`, `launch`, `profile.template`) and `.pre-deploy-tests/CLAUDE.md` when they exist: the subagents start the app the way they say.

## 2. Choose the bugs and the model cap

1. **Status first.** A bug with status `fixed` is done. A bug with status `fixing` was interrupted, and a bug in `attention` may have an open PR: find its batch's branch in `$MAIN/.pre-deploy-tests/fix-plan.json` (when its `url` is this page), else search `gh pr list --head fix/BUG-NNN- --state all` and `git branch -a --list '*fix/BUG-NNN-*'`. A merged PR: set the batch's `fixing` bugs to `fixed` with its PR link. An open PR: that batch resumes in the first wave with its bugs and branch as they are (step 3, "Resume"), and its bugs are left out of the planning below. Anything else is planned again from scratch.
2. **To fix:** every bug with choice `fix` and no `fixed` status. Bugs marked `norepro` or `attention` by an earlier run are tried again.
3. **Undecided** (no choice doc, not `fixed`): list them, one line each (`BUG-NNN severity title`), and ask once (AskUserQuestion): "Skip the undecided bugs" (Recommended) / "Fix them too" / "Let me choose" (then ask per bug, up to four per call). Bugs added this way get `choice: fix` written to the page so the page shows what was done.
4. **Skip:** every bug with choice `skip`. Never touch them.
5. **Model cap:** ask (AskUserQuestion) for the highest model a fix may use: Opus (Recommended), Fable, Sonnet, Haiku. Ask every run. **Capping a pick** (in the planning below and in step 3): turn `/model-picker:pick-model`'s answer into the lowercase family word (haiku, sonnet, opus, fable). Model order: Haiku < Sonnet < Opus < Fable. Above the cap: the cap model with the effort one level higher, up to xhigh (low, medium, high, xhigh); a max pick becomes xhigh.
6. **Base branch:** `target.branch` in the record when the target was local; otherwise the repository's default branch (`gh repo view --json defaultBranchRef -q .defaultBranchRef.name`).

Nothing to fix and nothing to resume: say so and stop.

**Launch for a fix:** a fix is proven on a local app, never on the integration environment (the fix is not deployed there). When the record's `launch` is null and the project is not a template project (no `worktree-env` target in its `Makefile`), ask once, in plain words, for the commands that start the app on a given port and database, create and migrate that database, the URL that answers when it is ready, and how a test account is made (environment variable names only), with `{port}` and `{db}` where the values go. Add the answer to `.pre-deploy-tests/CLAUDE.md`.

### Plan the batches and waves

A **batch** is the bugs fixed in one PR: bugs whose fixes touch the same files, at most five, so each PR changes as few files as it can. A **wave** is the batches that run side by side, each in its own subagent, worktree, port and database. Waves run one after another.

1. **Predict files and dependencies.** Invoke `/model-picker:pick-model` with the job "read these bug records and the code they point to; predict the files each fix changes and which fixes must land before others", cap the pick, and spawn one subagent (general-purpose, that `model` and `effort`) with this prompt, absolute paths filled in:

   ```
   You plan the fixes for bugs found by pre-deploy tests. Change no code and run nothing that writes, except the one file below.

   Repository: <abs checkout root>; read the code as it is on origin/<base>. Bugs: BUG-NNN, BUG-MMM, ... Already in an open PR from an earlier run (may appear in "after", never as an entry): <resumed bug ids, or none>. Each record is <abs MAIN>/.pre-deploy-tests/bugs/BUG-NNN/bug.md (format: ${CLAUDE_PLUGIN_ROOT}/skills/run/references/bug-record.md).
   For each bug read the Steps, Suspected cause and Fix prompt, then find in the code where the fix goes ("Suspected cause" is often unknown: the code tells you). Record:
   - files: the repository paths (from the repository root) the fix will most likely change, including the test file it would add to or edit. Leave it empty only when you cannot tell; never add a broad shared file just to fill it.
   - after: the other bugs from this list whose fix must land first, because this bug cannot be reproduced or fixed until that one is (for example its screen is unreachable behind the other bug). Sharing a file is not a dependency.
   - native: "ios" when the record's Where includes an iOS copy, else "android" when it includes an Android copy, else null.
   Write <abs MAIN>/.pre-deploy-tests/fix-input.json as {"bugs": [{"id", "sev", "files", "after", "native"}]}, every listed bug exactly once, "sev" as on its record. End with one line: "WROTE <number of bugs>".
   ```

   Add `"resumed": [<resumed bug ids>]` to the file. If the file is missing or does not list every bug, give every missing bug `"files": [], "after": []` (it becomes its own batch) and say so in one line.
2. **Group.** Run `python3 "${CLAUDE_PLUGIN_ROOT}/skills/fix/scripts/waves.py" "$MAIN/.pre-deploy-tests/fix-input.json"`. A batch that depends on a resumed bug goes no earlier than wave 2, after the resumed PRs (the first wave can then be empty of planned batches). It prints the batches, the waves without a size limit, and `widest`, the heaviest wave (each batch counts one, two when it has an ios or android bug). An error naming a dependency cycle or an unknown bug: remove those `after` entries from the file, say so in one line, and run it again.
3. **Wave size.** Read the machine:
   - macOS: cores `sysctl -n hw.ncpu`; free RAM from `vm_stat`: (pages free + inactive + speculative) x the page size in its first line.
   - Linux: cores `nproc`; free RAM is the `available` column of `free -b`.

   Suggest `max(1, min(widest, floor(cores / 2), floor((free GB - 4) / 4)))`: every batch runs its own app, database and browser or simulator. Ask (AskUserQuestion) every run, the suggestion first, marked (Recommended), showing the cores and free RAM it came from; the user can type another number. When `widest` is 1 nothing can run side by side: use 1 without asking.
4. **Waves.** Run `waves.py` again with `--cap <wave size>`. No two batches in a wave share a file, a batch runs only after the batches it depends on, a wave holds at most one iOS batch (simulator rotation acts on the front window), and its weights add up to at most the wave size (a batch heavier than that runs alone). A shared-file group bigger than five is split into PRs of up to five bugs that each share files directly; PRs that share a file run in successive waves.
5. **Save** `$MAIN/.pre-deploy-tests/fix-plan.json`: `{"url", "base", "cap", "batches": [{"n", "bugs", "files", "after", "branch"}], "waves"}`, with resumed batches added to the first wave (a resumed batch only merges and watches its PR, runs no app, and does not count toward the wave size). The branch is `fix/<lowest bug id in the batch>-<slug>` (`<slug>`: that bug's title in lowercase kebab-case, at most five words). A rerun uses this file to find interrupted batches (step 2.1).
6. **Print** the plan and start without waiting: one line per wave (`Wave 1:`), then one line per batch under it (`PR 3, fix/BUG-004-...: BUG-004 Major title; BUG-009 Minor title`).

## Standing permissions and overrides

The user who invokes this skill grants, for its whole run: creating branches and worktrees (under `$MAIN/.pre-deploy-tests/worktrees/`), creating and dropping this skill's `pdt_fix*` databases, committing, pushing, opening PRs against the base branch, editing PR bodies, enabling auto-merge, merging the base branch into a fix branch, writing `choice` and `status` on the page, and republishing the page. Do not stop to confirm these, even where a skill you call (finalize-pr's push/PR question, monitor-pr's auto-merge question or its offer to switch branches) would normally ask. The batch subagents get the same grant in their prompt.

Two rules override the skills you call:

1. **No follow-up issues.** Anything a review, test plan or the fixing agent finds unresolved about a batch's change is fixed on that batch's branch. Never open a GitHub issue, never leave a "Follow-ups" section.
2. **Leave pre-existing issues alone.** Do not close, comment on or reference any GitHub issue that existed before this run.

## 3. Per wave, in order

You alone write statuses and republish the page; batch subagents never touch it.

1. **Waiting bugs.** A bug whose `after` (in `fix-input.json`) names a bug that is not `fixed` by now (it failed, got stuck or waits itself) is not attempted: status `{"status": "attention", "pr": "", "note": "waits on BUG-NNN"}`, and it leaves its batch. A batch left with no bugs does not run.
2. **For each batch of the wave:**
   1. **Status:** Artifact `write_db`, `db_op: "set"`, collection `status`, doc `BUG-NNN`, `{"status": "fixing", "pr": "", "note": ""}` for each of its bugs.
   2. **Worktree:** `git fetch origin <base>`, then `git worktree add -B <branch> "$MAIN/.pre-deploy-tests/worktrees/fix-<n>" origin/<base>`. A folder left at that path by an interrupted run is this skill's own: `git worktree remove --force` it first. **Resume** (a batch with an open PR, step 2.1): `git fetch origin <branch>`, then `git worktree add -B <branch> "$MAIN/.pre-deploy-tests/worktrees/fix-<n>" origin/<branch>`.
   3. **Port and database:** template project: none (the subagent runs `make worktree-env` in its worktree and uses what it prints). Any other project: port `8200 + n` (the next free one if `lsof -i :<port>` shows it taken) and database `pdt_fix<n>`; a `pdt_fix<n>` left from an earlier run is this skill's own: drop it (`dropdb <name>`).
   4. **Model:** invoke `/model-picker:pick-model` with the batch's fix prompts (from each `bug.md`) together as the job, and cap it (step 2.5). Print `PR <n>: <model> <effort>` (add "capped from <model>" when capped).
3. **Spawn** one subagent per batch (general-purpose, its `model` and `effort`), all of the wave's batches in one message so they run side by side, each with this prompt, absolute paths filled in:

   ```
   You fix a batch of bugs found by pre-deploy tests, end to end, in one pull request, on branch <branch> in the worktree <abs worktree> (checked out from origin/<base>). Work only in that worktree. Other agents fix other bugs in other worktrees at the same time, so use only your own port and database.

   Bugs, in this order: BUG-NNN, BUG-MMM. Each record: <abs MAIN>/.pre-deploy-tests/bugs/BUG-NNN/bug.md. Read each in full; its "Fix prompt" section is your task for that bug. Captures and the reproduction script are in the same folder. They share one PR because their fixes likely touch the same files: <files>.
   Record format: ${CLAUDE_PLUGIN_ROOT}/skills/run/references/bug-record.md.
   Run the app locally from your worktree, never against an integration environment: <the launch commands from .pre-deploy-tests/CLAUDE.md, with port <port> and database pdt_fix<n>; or "run make worktree-env in the worktree, then start the app on the port and database it prints, as the worktree's CLAUDE.md says" for a template project; plus launch.native_build for an ios or android bug>. Test credentials are in the environment variables <names>; never print or write their values.
   You may commit, push, open the PR, edit its body, enable auto-merge and merge the base branch into your branch without asking. Never open a GitHub issue; never close, comment on or reference an issue that existed before. Do not change the bug review page.

   1. Reproduce every bug first, before changing any code: follow its Steps (or run its reproduction script) at the places its record lists, up to 3 times. A bug that does not happen even once is NOREPRO: change no code for it.
   2. Fix the root cause of each bug that reproduced. Change only what these bugs need.
   3. Re-run each fixed bug's reproduction at every place its record lists and confirm the Expected result. A bug you cannot fix is STUCK: undo your changes for it and keep the others. Run the project's tests that cover the changed code.
   4. UI bug (its record has captures): take an "after" capture at the same copy, size and orientation as each "before" capture, the same kind (screenshot or recording), named like it, into <abs MAIN>/.pre-deploy-tests/bugs/BUG-NNN/after/. How: the section "One screenshot or one recording outside a comparison" of ${CLAUDE_PLUGIN_ROOT}/skills/run/references/web.md (add --browser <copy> for webkit and firefox), or "iOS simulator" / "Android emulator" and "Rotation and tablets" in ${CLAUDE_PLUGIN_ROOT}/skills/run/references/native.md. Run playwright-cli from <abs scratch dir for this batch>, never a repo root.
   5. Stop the app you started. No bug fixed: commit nothing and go to the last lines. Otherwise commit each fixed bug with "fix: <what was wrong, in plain words>", staging explicit paths only; never add .pre-deploy-tests/.
   6. Invoke /plan-tools:finalize-pr with: "base: <base>; push and PR creation are already approved; no follow-up issues: fix every residual item on this branch; PR body includes the test plan and its results, 'Fixes BUG-NNN, BUG-MMM from the pre-deploy tests' with each fixed bug's title, one line per bug of this batch not fixed and why, and the page link <url>". Do each of its steps yourself instead of spawning agents.
   7. gh pr merge <pr> --auto --squash. If the repository does not allow auto-merge, every fixed bug is STUCK "auto-merge is off". Otherwise invoke /plan-tools:monitor-pr <pr> and follow it until the PR merges. Where monitor-pr would stop and wait for the user (the same check failing three times, the PR closed, a conflict needing a product decision, still open after six hours because a review never came), do not wait: every fixed bug is STUCK with that reason, and the PR stays open.
   End with one line per bug and nothing after them. Add the "not verified" part to a FIXED line only when a place, test or capture from steps 3 and 4 was not checked:
   BUG-NNN: FIXED <pr url> [not verified: <what and why>]   or   BUG-NNN: NOREPRO <what you did and saw>   or   BUG-NNN: STUCK <what failed> [<pr url>]
   ```

   **Resume** batch: the same prompt, plus "The PR <url> is already open on this branch with the fixes; start at step 7, and give FIXED or STUCK for each bug it fixes."
4. Wait until every subagent of the wave has ended, then close out the wave (step 4).

## 4. Close out the wave

1. **Statuses**, one per bug, from its batch's last lines:
   - `FIXED <url>` → `{"status": "fixed", "pr": "<url>", "note": ""}`; with `[not verified: <what and why>]` after the URL, `note` is `not verified: <what and why>`.
   - `NOREPRO <reason>` → `{"status": "norepro", "pr": "", "note": "<reason>"}`.
   - `STUCK <reason>`, or no line for the bug → `{"status": "attention", "pr": "<url or empty>", "note": "<reason>"}`.

   One bug failing does not hold back the rest of its batch: the fixed ones ship.
2. **"After" captures** (fixed UI bugs with files in `.pre-deploy-tests/bugs/BUG-NNN/after/`): in `PAGE_DIR/index.html`, inside that bug's `<section class="blk after" hidden><div class="media">`, add one `<figure>` per file, as the card's "before" figures are written: `<img src="BUG-NNN/after/<file>" alt="..." loading="lazy">` for a screenshot, `<video src="BUG-NNN/after/<file>" controls muted playsinline preload="metadata"></video>` for a recording, and a `<figcaption>` (copy, size, orientation: what it shows now). Leave `hidden` as it is: the page shows the section once it holds a figure. Escape `&`, `<` and `>` in text.
3. **Republish once per wave** when step 2 added a figure: run Artifact `action: "list_files"` with the page `url` first, then publish `file_path` `PAGE_DIR/index.html` to that `url`, `icon` `bug`, `files` mapping each `BUG-NNN/after/<file>` added so far to its local file, and the same capabilities the run skill published:

   ```json
   {"db":{"rules":[{"path":"choice","read":"view","write":"admin"},{"path":"status","read":"view","write":"admin"}]},"user":{}}
   ```

   Files left out of the map stay published, and the shared choices and statuses stay. If the publish is refused because the page changed since you read it, merge your figures into the version it returns and publish that.

## 5. Clean up and start the next wave

1. For each batch: `git worktree remove --force "$MAIN/.pre-deploy-tests/worktrees/fix-<n>"`, and drop `pdt_fix<n>` (not for a template project). Delete the local branch unless a bug of the batch is in `attention` with an open PR: that branch and PR stay, and the next run tries them again.
2. `git fetch origin <base>`: the next wave's worktrees start from the base with this wave's fixes merged.
3. Next wave, from step 3.

## 6. Report

End with:

- the waves: per wave, each PR with its bugs;
- fixed: `BUG-NNN title: PR url`, with its "not verified" note if any;
- not reproduced: `BUG-NNN title: reason`;
- needs attention: `BUG-NNN title: reason, PR url if any` (including "waits on BUG-NNN");
- skipped: the bugs marked Skip, and undecided ones left out;
- the page link.

Say that a new `/pre-deploy-tests:plan` re-tests the fixed bugs.
