#!/usr/bin/env python3
"""Group pre-deploy bugs into batches (one PR each) and batches into waves that run side by side.

  waves.py IN.json [--max-batch 5] [--cap N]     (IN.json "-" reads stdin; prints JSON)
  waves.py --selftest

In:  {"bugs": [{"id": "BUG-001", "sev": "Major", "files": ["a.py"], "after": ["BUG-002"], "native": "ios"|"android"|null}],
      "resumed": ["BUG-007"]}   (optional: bugs in an open PR from an earlier run, which runs in the first wave;
      a batch whose "after" names one waits for wave 2 or later)
Out: {"batches": [{"n", "bugs", "files", "weight", "after"}], "waves": [[n, ...]], "widest": k}

Batches: bugs that share a predicted file (directly or through another bug) form one group; a bug with no
file is alone. A group over --max-batch splits into PRs of directly related bugs: from the highest severity
(then lowest number) bug, add the bug sharing a file that adds the fewest new files, up to --max-batch.
Waves: a batch runs only after every batch it depends on ("after", from the bugs' "after") is in an earlier
wave; no two batches in a wave share a file; weight 1, 2 with an ios/android bug; at most one ios batch per
wave; a wave's weights sum to at most --cap (a heavier batch runs alone); highest severity first.
"widest" is the largest wave weight with no cap, the number the wave-size suggestion starts from."""
import argparse
import json
import re
import sys

SEV = {"blocker": 0, "major": 1, "minor": 2, "cosmetic": 3}


def bug_key(b):
    num = re.search(r"\d+", b["id"])
    return (SEV.get(str(b.get("sev", "")).lower(), len(SEV)), int(num.group()) if num else 0, b["id"])


def plan(bugs, max_batch=5, cap=None, resumed=()):
    if not isinstance(bugs, list) or not all(isinstance(b, dict) and isinstance(b.get("id"), str) for b in bugs):
        raise ValueError('"bugs" must be a list of objects with a string "id"')
    for b in bugs:
        for k in ("files", "after"):
            if not isinstance(b.get(k) or [], list):
                raise ValueError(f'{b["id"]}: "{k}" must be a list')
    ids = [b["id"] for b in bugs]
    if len(set(ids)) != len(ids) or set(ids) & set(resumed):
        raise ValueError("duplicate bug id")
    known = set(ids) | set(resumed)
    for b in bugs:
        for d in b.get("after") or []:
            if d not in known:
                raise ValueError(f"{b['id']} depends on {d}, which is not in the input")
    # union-find on shared files
    parent = {i: i for i in ids}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    owner = {}
    for b in bugs:
        for f in b.get("files") or []:
            if f in owner:
                parent[find(b["id"])] = find(owner[f])
            else:
                owner[f] = b["id"]
    groups = {}
    for b in sorted(bugs, key=bug_key):
        groups.setdefault(find(b["id"]), []).append(b)
    chunks = []
    for members in groups.values():
        left = list(members)  # in priority order
        while left:
            # grow from the top bug, adding the bug that shares a file and adds the fewest new files,
            # so a group linked only through a busy file splits into PRs of directly related bugs
            chunk = [left.pop(0)]
            files = set(chunk[0].get("files") or [])
            while len(chunk) < max_batch:
                near = [b for b in left if files & set(b.get("files") or [])]
                if not near:
                    break
                pick = min(near, key=lambda b: len(set(b.get("files") or []) - files))
                left.remove(pick)
                chunk.append(pick)
                files |= set(pick.get("files") or [])
            chunks.append(sorted(chunk, key=bug_key))
    chunks.sort(key=lambda c: bug_key(c[0]))
    batch_of, batches = {}, []
    for n, members in enumerate(chunks, 1):
        native = {b.get("native") for b in members} - {None, ""}
        batches.append({"n": n, "bugs": [b["id"] for b in members],
                        "files": sorted({f for b in members for f in b.get("files") or []}),
                        "weight": 2 if native else 1, "after": [],
                        "_ios": "ios" in native, "_key": bug_key(members[0])})
        for b in members:
            batch_of[b["id"]] = n
    by_n = {x["n"]: x for x in batches}
    for b in bugs:
        for d in b.get("after") or []:
            if d in resumed:
                by_n[batch_of[b["id"]]]["_wait"] = True
                continue
            src, dst = batch_of[b["id"]], batch_of[d]
            if src != dst and dst not in by_n[src]["after"]:
                by_n[src]["after"].append(dst)
    for x in batches:
        x["after"].sort()

    def conflict(a, b):
        return bool(set(a["files"]) & set(b["files"]))

    def pack(limit):
        done, waves, left = set(), [], sorted(batches, key=lambda x: x["_key"])
        while left:
            ready = [x for x in left if all(d in done for d in x["after"]) and not (x.get("_wait") and not waves)]
            if not ready and not waves and any(x.get("_wait") for x in left):
                waves.append([])  # the first wave holds only the resumed batches
                continue
            if not ready:
                stuck = sorted(i for x in left for i in x["bugs"])
                raise ValueError("dependency cycle among " + ", ".join(stuck))
            wave = []
            for x in ready:
                if any(conflict(x, y) for y in wave):
                    continue
                if x["_ios"] and any(y["_ios"] for y in wave):
                    continue
                if wave and limit is not None and sum(y["weight"] for y in wave) + x["weight"] > limit:
                    continue
                wave.append(x)
            waves.append(wave)
            done |= {x["n"] for x in wave}
            left = [x for x in left if x["n"] not in done]
        return waves
    widest = max((sum(x["weight"] for x in w) for w in pack(None)), default=0)
    waves = [[x["n"] for x in w] for w in pack(cap)]
    out = [{k: v for k, v in x.items() if not k.startswith("_")} for x in batches]
    return {"batches": out, "waves": waves, "widest": widest}


def selftest():
    def bug(i, files=(), sev="Major", after=(), native=None):
        return {"id": f"BUG-{i:03d}", "sev": sev, "files": list(files), "after": list(after), "native": native}

    def bugs_of(r):
        return [x["bugs"] for x in r["batches"]]

    def wave_of(r, bug_id):
        n = next(x["n"] for x in r["batches"] if bug_id in x["bugs"])
        return next(i for i, w in enumerate(r["waves"]) if n in w)
    # unrelated bugs, and bugs with no predicted file, never share a batch
    r = plan([bug(1, ["a.py"]), bug(2, ["b.py"]), bug(3), bug(4)])
    assert bugs_of(r) == [["BUG-001"], ["BUG-002"], ["BUG-003"], ["BUG-004"]], r
    assert r["waves"] == [[1, 2, 3, 4]] and r["widest"] == 4
    # shared file, also through a third bug, makes one batch
    r = plan([bug(1, ["a.py"]), bug(2, ["b.py", "c.py"]), bug(3, ["c.py", "a.py"]), bug(4, ["z.py"])])
    assert bugs_of(r) == [["BUG-001", "BUG-002", "BUG-003"], ["BUG-004"]], r
    assert r["batches"][0]["files"] == ["a.py", "b.py", "c.py"]
    # 7 sharing a file: 5 + 2 by severity then number, in different waves, the 5 first
    r = plan([bug(i, ["x.py"], sev="Minor" if i == 1 else "Major") for i in range(1, 8)])
    assert bugs_of(r) == [["BUG-002", "BUG-003", "BUG-004", "BUG-005", "BUG-006"], ["BUG-007", "BUG-001"]], r
    assert r["waves"] == [[1], [2]]
    # a split group: chunks that share a file run in successive waves, chunks that share none side by side
    r = plan([bug(1, ["a", "b"]), bug(2, ["b", "c"]), bug(3, ["c", "d"])], max_batch=1)
    assert r["waves"] == [[1, 3], [2]], r
    # a group linked only through a busy file splits into directly related bugs, not by number alone
    r = plan([bug(1, ["a", "h"]), bug(2, ["b", "h"]), bug(3, ["a"]), bug(4, ["b"])], max_batch=2)
    assert bugs_of(r) == [["BUG-001", "BUG-003"], ["BUG-002", "BUG-004"]] and r["waves"] == [[1], [2]], r
    # dependency: later wave, even when unrelated by files
    r = plan([bug(1, ["a.py"], after=["BUG-002"]), bug(2, ["b.py"])])
    assert wave_of(r, "BUG-002") == 0 and wave_of(r, "BUG-001") == 1, r
    assert r["batches"][0] == {"n": 1, "bugs": ["BUG-001"], "files": ["a.py"], "weight": 1, "after": [2]}
    # dependency inside one batch adds no edge
    r = plan([bug(1, ["a.py"], after=["BUG-002"]), bug(2, ["a.py"])])
    assert len(r["batches"]) == 1 and r["batches"][0]["after"] == [] and r["waves"] == [[1]]
    # severity order inside a wave and across waves
    r = plan([bug(1, ["a"], sev="Cosmetic"), bug(2, ["b"], sev="Blocker")], cap=1)
    assert r["waves"] == [[1], [2]] and r["batches"][0]["bugs"] == ["BUG-002"]
    # cap with native weight 2
    r = plan([bug(1, ["a"], native="android"), bug(2, ["b"]), bug(3, ["c"]), bug(4, ["d"])], cap=3)
    assert all(sum(r["batches"][n - 1]["weight"] for n in w) <= 3 for w in r["waves"]), r
    assert r["waves"] == [[1, 2], [3, 4]] and r["widest"] == 5
    # a batch heavier than the cap runs alone
    r = plan([bug(1, ["a"], native="ios"), bug(2, ["b"])], cap=1)
    assert r["waves"] == [[1], [2]], r
    # at most one ios batch per wave; android may join
    r = plan([bug(1, ["a"], native="ios"), bug(2, ["b"], native="ios"), bug(3, ["c"], native="android")])
    assert r["waves"] == [[1, 3], [2]], r
    # cycle and unknown dependency are errors
    for bad in ([bug(1, ["a"], after=["BUG-002"]), bug(2, ["b"], after=["BUG-001"])],
                [bug(1, ["a"], after=["BUG-009"])], [bug(1), bug(1)]):
        try:
            plan(bad)
            raise AssertionError("expected ValueError")
        except ValueError:
            pass
    assert plan([]) == {"batches": [], "waves": [], "widest": 0}
    # malformed bugs are errors, not tracebacks
    for bad in ("x", [{"sev": "Major"}], [{"id": "BUG-001", "files": "abc"}], [{"id": "BUG-001", "after": "BUG-002"}]):
        try:
            plan(bad)
            raise AssertionError("expected ValueError")
        except ValueError:
            pass
    # a bug that depends on a resumed bug (its open PR runs in the first wave) waits for wave 2
    r = plan([bug(1, ["a"], after=["BUG-007"]), bug(2, ["b"])], resumed=["BUG-007"])
    assert r["waves"] == [[2], [1]] and r["batches"][0]["after"] == [], r
    r = plan([bug(1, ["a"], after=["BUG-007"])], resumed=["BUG-007"])
    assert r["waves"] == [[], [1]], r
    try:
        plan([bug(7)], resumed=["BUG-007"])
        raise AssertionError("expected ValueError")
    except ValueError:
        pass
    print("waves.py selftest ok")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("input", nargs="?")
    ap.add_argument("--max-batch", type=int, default=5)
    ap.add_argument("--cap", type=int)
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        return selftest()
    if not a.input:
        ap.error("give the input JSON file, or - for stdin")
    if a.max_batch < 1 or (a.cap is not None and a.cap < 1):
        ap.error("--max-batch and --cap must be at least 1")
    try:
        data = json.load(sys.stdin if a.input == "-" else open(a.input))
        if not isinstance(data, dict) or "bugs" not in data:
            raise ValueError('input must be an object with a "bugs" list')
        print(json.dumps(plan(data["bugs"], a.max_batch, a.cap, data.get("resumed") or []), indent=2))
    except (ValueError, OSError) as e:  # JSONDecodeError is a ValueError
        sys.exit(f"waves.py: {e}")


if __name__ == "__main__":
    main()
