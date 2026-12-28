#!/usr/bin/env python3
"""Gate for the upgrade skill: is this session, and this skill, current?

  upgrade_check.py --session-model <id>   print the JSON below
  upgrade_check.py --selftest             run the built-in tests

  {ok,
   claude_code:   {installed, latest, stable, ok},
   session_model: {id, family, latest_id, ok},
   latest_models: [{name, id, family}],
   skill:         {installed, published, ok, reasons[]}}

Top-level ok is true only when all three parts are ok. Claude Code is ok from the
newest stable release up (npm's "stable" tag; "latest" when there is none). A
version newer than the published one counts as ok (a preview build, or a local
checkout of this plugin).

Exit codes: 0 the check ran (read "ok"), 2 a source could not be fetched or read
(JSON has "error"). An unreadable models table exits 2 and also sets skill.ok to
false, because it means this script no longer fits the page.
"""
import argparse, json, os, re, subprocess, sys
from pathlib import Path

SKILLS = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(SKILLS / "check-guide/scripts"))
from guide_hash import OVERVIEW, fetch, latest_models  # noqa: E402

MANIFEST = SKILLS.parent / ".claude-plugin/plugin.json"
PUBLISHED = "https://raw.githubusercontent.com/wovemind-sg/claude-marketplace/main/plugins/model-picker/.claude-plugin/plugin.json"
NPM = "https://registry.npmjs.org/-/package/@anthropic-ai/claude-code/dist-tags"
# mythos is known but not an upgrade target: it is for verification programs only (see pick-model's guide.md).
SKIPPED = {"mythos"}
FAMILIES = {"haiku", "sonnet", "opus", "fable"} | SKIPPED


def version(text: str) -> tuple:
    """(2, 1, 358) from "2.1.358 (Claude Code)"."""
    m = re.search(r"\d+(?:\.\d+)+", text)
    if not m:
        raise ValueError(f"no version number in {text!r}")
    return tuple(int(n) for n in m.group().split("."))


def model_version(model_id: str) -> tuple:
    """(5, 6) from "claude-opus-5-6", ignoring dates, provider prefixes and "[1m]"."""
    name = re.sub(r"^.*(?=claude-)", "", model_id)  # a Bedrock ARN has digits in its region: "us-east-1"
    nums = [int(n) for n in re.findall(r"-(\d{1,2})(?!\d)", name)]
    return tuple(nums + [0] * (2 - len(nums)))


def parse_models(overview: str) -> list:
    """[{name, id, family}] from the overview's "Latest models" table."""
    section = latest_models(overview)
    rows = {}
    for label in ("Feature", "Claude API ID"):
        m = re.search(rf"^\| *{label} *\|(.+)\|[ \t]*$", section, re.M)
        rows[label] = [c.strip().strip("`") for c in m.group(1).split("|")] if m else []
    names, ids = rows.values()
    if (not names or len(names) != len(ids)
            or not all(re.fullmatch(r"Claude [A-Za-z]+ [\d.]+", n) for n in names)
            or not all(re.fullmatch(r"claude-[a-z0-9-]+", i) for i in ids)):
        raise ValueError("model names and API IDs not found in the latest models table, page layout may have changed")
    return [{"name": n, "id": i, "family": n.split()[1].lower()} for n, i in zip(names, ids)]


def check(session_id: str, claude_version: str, installed: str, get) -> dict:
    """The JSON report; get(url) returns the raw page. Raises ValueError when a page cannot be fetched."""
    pages = {}
    for url in (NPM, PUBLISHED, OVERVIEW):
        try:
            pages[url] = get(url)
        except Exception as e:  # network, DNS, HTTP
            raise ValueError(f"{url}: {e}") from e
    try:
        tags = json.loads(pages[NPM])
        latest, stable = tags["latest"], tags.get("stable") or tags["latest"]
        published = json.loads(pages[PUBLISHED])["version"]
    except (ValueError, KeyError, TypeError) as e:
        raise ValueError(f"no version in {NPM} or {PUBLISHED}: {e!r}") from e

    out = {"ok": False}
    out["claude_code"] = {"installed": claude_version, "latest": latest, "stable": stable,
                          "ok": version(claude_version) >= version(stable)}
    reasons = []
    if version(published) > version(installed):
        reasons.append(f"model-picker {published} is published, {installed} is installed")
    try:
        models = parse_models(pages[OVERVIEW])
    except ValueError as e:
        models, out["error"] = [], f"{OVERVIEW}: {e}"
        reasons.append(out["error"])
    reasons += [f"{m['name']} belongs to a model family this skill does not know"
                for m in models if m["family"] not in FAMILIES]
    family = next((f for f in sorted(FAMILIES | {m["family"] for m in models}) if f in session_id), None)
    latest_id = next((m["id"] for m in models if m["family"] == family), None)
    out["session_model"] = {"id": session_id, "family": family, "latest_id": latest_id,
                            "ok": bool(latest_id) and model_version(session_id) >= model_version(latest_id)}
    out["latest_models"] = [m for m in models if m["family"] not in SKIPPED]
    out["skill"] = {"installed": installed, "published": published, "ok": not reasons, "reasons": reasons}
    out["ok"] = all(out[k]["ok"] for k in ("claude_code", "session_model", "skill"))
    return out


def selftest() -> None:
    table = ("# O\n## Latest models\n\n"
             "| Feature | Claude Fable 5.2 | Claude Opus 5.10 | Claude Haiku 5.5 |\n| :-- | :-- | :-- | :-- |\n"
             "| Model page | [x](y) | [x](y) | [x](y) |\n"
             "| Claude API ID | `claude-fable-5-2` | `claude-opus-5-10` | `claude-haiku-5-5-20261001` |\n"
             "| Claude API alias | `a` | `b` | `c` |\n\n## All models\n| Feature | Claude Opus 4 |\n")
    pages = {NPM: '{"latest": "2.1.10", "stable": "2.1.8"}', PUBLISHED: '{"version": "1.2.0"}', OVERVIEW: table}

    def run(model="claude-fable-5-2", cc="2.1.10 (Claude Code)", installed="1.2.0", **changed):
        return check(model, cc, installed, {**pages, **{globals()[k]: v for k, v in changed.items()}}.__getitem__)

    good = run()
    assert good["ok"] and "error" not in good, good
    assert good["latest_models"][1] == {"name": "Claude Opus 5.10", "id": "claude-opus-5-10", "family": "opus"}

    # Claude Code version: numeric compare, not text compare.
    assert not run(cc="2.1.7 (Claude Code)")["claude_code"]["ok"]
    assert not run(cc="2.1.7 (Claude Code)")["ok"]
    assert run(cc="2.1.8 (Claude Code)")["ok"], "the newest stable release is current"
    assert run(cc="2.1.9 (Claude Code)")["ok"], "between stable and latest is current"
    assert not run(cc="2.1.9 (Claude Code)", NPM='{"latest": "2.1.10"}')["ok"], "no stable tag: compare with latest"
    assert run(cc="2.2.0 (Claude Code)")["ok"], "a preview build is not outdated"

    # Session model.
    for model, ok in (("claude-opus-5-10", True), ("claude-opus-5-10[1m]", True), ("claude-opus-5-9", False),
                      ("claude-opus-5", False), ("claude-opus-4-20250514", False), ("claude-opus-6", True),
                      ("global.anthropic.claude-opus-5-10-v1:0", True), ("claude-haiku-5-5", True),
                      ("arn:aws:bedrock:us-east-1:123456789012:inference-profile/us.anthropic.claude-opus-5-10", True),
                      ("arn:aws:bedrock:us-east-1:123456789012:inference-profile/us.anthropic.claude-opus-5-9", False),
                      ("claude-3-5-haiku-20241022", False), ("claude-mythos-5-2", False), ("gpt-9", False)):
        r = run(model=model)
        assert r["session_model"]["ok"] is ok and r["ok"] is ok, (model, r["session_model"])
    assert run(model="claude-opus-5-9")["session_model"]["latest_id"] == "claude-opus-5-10"

    # The skill itself.
    r = run(PUBLISHED='{"version": "1.10.0"}')
    assert not r["ok"] and not r["skill"]["ok"] and "1.10.0 is published" in r["skill"]["reasons"][0]
    assert run(installed="1.3.0")["ok"], "a local checkout newer than published is not outdated"
    r = run(OVERVIEW=table.replace("Claude Haiku 5.5", "Claude Nova 1").replace("claude-haiku-5-5-20261001", "claude-nova-1"))
    assert not r["ok"] and "Claude Nova 1" in r["skill"]["reasons"][0]
    r = run(OVERVIEW=table.replace("Claude Haiku 5.5", "Claude Mythos 5.2"))
    assert r["ok"] and "mythos" not in [m["family"] for m in r["latest_models"]]
    for name, bad in (("no section", "# O\n"), ("no ID row", table.replace("Claude API ID", "ID")),
                      ("renamed names", table.replace("Claude Opus 5.10", "Opus")),
                      ("missing cell", table.replace(" | `claude-haiku-5-5-20261001`", ""))):
        r = run(OVERVIEW=bad)
        assert "error" in r and not r["skill"]["ok"] and not r["ok"], name

    for name, broken in (("failed fetch", {k: v for k, v in pages.items() if k != PUBLISHED}),
                         ("registry without version", {**pages, NPM: "{}"}),
                         ("registry not JSON", {**pages, NPM: "<html>"})):
        try:
            check("claude-fable-5-2", "2.1.10", "1.2.0", broken.__getitem__)
        except ValueError:
            continue
        raise AssertionError(f"{name} must be an error")
    print("selftest ok")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--session-model", help="the exact model ID this session runs on")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        selftest()
        return 0
    if not a.session_model:
        ap.error("--session-model is required")
    # The session's own binary: "claude" on PATH can already be newer than the running session.
    claude = os.environ.get("CLAUDE_CODE_EXECPATH") or "claude"
    try:
        run = subprocess.run([claude, "--version"], capture_output=True, text=True, timeout=30, check=True)
        out = check(a.session_model, run.stdout.strip(), json.loads(MANIFEST.read_text())["version"], fetch)
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        out = {"ok": False, "error": str(e)}
    print(json.dumps(out, indent=2))
    return 2 if "error" in out else 0


if __name__ == "__main__":
    sys.exit(main())
