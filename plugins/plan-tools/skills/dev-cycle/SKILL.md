---
name: dev-cycle
description: Run the whole development cycle for one feature, change or fix in a single go — plan it in plan mode with plan-helper, split the approved plan with split-plan when it is too big for one session, then implement it and finalize the PR with plan-implement-complete. Use whenever the user wants something built from idea to pull request, says "run the dev cycle", "plan and ship this", "build this end to end", "take this from plan to PR", or describes a feature, change or fix and wants it planned, implemented and shipped without running each plan-tools skill by hand.
argument-hint: <the feature, change or fix to build>
---

Take `$ARGUMENTS` from idea to PR by chaining three plan-tools skills. This skill only sequences them; each one owns its own behaviour.

Invoke each skill with the Skill tool at the moment its step starts and follow what it loads. Do not work from memory of what those skills say, and do not restate their steps here: they change, and the loaded text is the only current version.

If `$ARGUMENTS` is empty, ask the user what to build and stop until they answer.

## 1. Plan

Enter plan mode (EnterPlanMode) if not already in it. Invoke `/plan-tools:plan-helper` and follow it to write the plan for `$ARGUMENTS`. Present the plan with ExitPlanMode and wait for the user's approval. If they ask for changes, revise under plan-helper and present again. Nothing below starts before approval.

## 2. Split, only if needed

Judge the approved plan: can one implementing subagent finish it in a single context? If yes, skip this step and say so in one line. If no, or you cannot tell, invoke `/plan-tools:split-plan` and follow it, telling it the approved plan's file path in plain words (its only argument is an optional target-model word, so do not pass the path as the argument). The plan is already written and approved, so it only splits; it does not re-plan. If split-plan stops because the plan fits one session, that is not the end of the cycle: carry on to step 3 as an unsplit plan. If it splits, go straight on to step 3 without waiting: the user approved the plan already, so split-plan's closing review of the session list is not a stop here.

## 3. Implement and ship

Invoke `/plan-tools:plan-implement-complete` and follow it to the end. If step 2 split the plan, it finds the `.planning/` sessions itself. Otherwise pass it the approved plan's file path, because it prefers any existing `.planning/progress.md` over the plan argument, so if a `.planning/` from earlier work exists, ask the user what to do with it first. It asks its own up-front questions, implements, runs finalize-pr and opens the PR.
