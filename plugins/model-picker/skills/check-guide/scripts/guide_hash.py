#!/usr/bin/env python3
"""Fast change check for Anthropic's model guide.

Fetches the source pages, joins their text, hashes it and compares the hash with
the lock file next to the stored copy (pick-model/references/guide.lock.json).
Also lists the current models that the stored copy (guide.md) does not name.

  guide_hash.py                 print {status, sha256, stale_models[, text_file]};
                                status is "unchanged" only when the hash matches
                                and stale_models is empty, else "changed";
                                text_file (the live text) only when "changed"
  guide_hash.py --write-hash    save the live hash and today's date to the lock;
                                refused while stale_models is not empty
  guide_hash.py --selftest      run the built-in tests

Exit codes: 0 ok, 2 a page could not be fetched or read, or --write-hash was
refused (JSON has "error").
"""
import argparse, hashlib, json, re, sys, tempfile, urllib.request
from datetime import date
from html.parser import HTMLParser
from pathlib import Path

LOCK = Path(__file__).resolve().parents[2] / "pick-model/references/guide.lock.json"
SKIP = {"script", "style", "nav", "header", "footer", "noscript", "svg", "head"}
BREAK = {"p", "h1", "h2", "h3", "h4", "li", "br", "div", "tr", "table"}
# Everything from here on is the site's related-posts feed, which changes weekly.
CUT = "Related posts"
MODELS_LINE = "Models available:"


class _Text(HTMLParser):
    def __init__(self):
        super().__init__()
        self.depth, self.out = 0, []

    def handle_starttag(self, tag, attrs):
        if tag in SKIP:
            self.depth += 1
        if tag in BREAK:
            self.out.append("\n")
        if tag in ("td", "th"):
            self.out.append(" | ")

    def handle_endtag(self, tag):
        if tag in SKIP and self.depth:
            self.depth -= 1

    def handle_data(self, data):
        if not self.depth:
            self.out.append(data)


def extract(html: str) -> str:
    """Visible page text, one item per line, whitespace-collapsed."""
    p = _Text()
    p.feed(html)
    text = "".join(p.out).rsplit(CUT, 1)[0]
    lines = (re.sub(r"[ \t\xa0]+", " ", ln).strip() for ln in text.splitlines())
    return "\n".join(ln for ln in lines if ln)


def latest_models(md: str) -> str:
    """The overview's "## Latest models" section, up to the next section."""
    m = re.search(r"^## Latest models[ \t]*$.*?(?=^## |\Z)", md, re.M | re.S)
    if not m:
        raise ValueError('"## Latest models" section not found, page layout may have changed')
    return m.group()


ARTICLE = "https://claude.dev/blog/which-claude-model-should-you-build-with/"
SELECTION = "https://platform.claude.com/docs/en/about-claude/models/choosing-a-model.md"
OVERVIEW = "https://platform.claude.com/docs/en/models/overview.md"
SOURCES = {ARTICLE: extract, SELECTION: str.strip, OVERVIEW: latest_models}


def collect(get) -> dict:
    """Cleaned text per source; get(url) returns the raw page."""
    texts = {}
    for url, clean in SOURCES.items():
        try:
            texts[url] = clean(get(url))
        except Exception as e:  # network, DNS, HTTP, layout
            raise ValueError(f"{url}: {e}") from e
        if len(texts[url]) < 2000:
            raise ValueError(f"{url}: page text too short, layout may have changed")
    return texts


def join(texts: dict) -> str:
    return "\n\n".join(f"== {url}\n{text}" for url, text in texts.items())


def stale_models(section: str, guide: str) -> list:
    """Models in the section's "| Feature |" header row that the guide's models line lacks."""
    row = re.search(r"^\| *Feature *\|(.+)\|[ \t]*$", section, re.M)
    names = [c.strip() for c in row.group(1).split("|")] if row else []
    if not names or not all(re.fullmatch(r"Claude [\w .-]+", n) for n in names):
        raise ValueError(f"{OVERVIEW}: model names not found in the table header, layout may have changed")
    line = next((ln for ln in guide.splitlines() if ln.startswith(MODELS_LINE)), "")
    # The lookahead keeps "Claude Opus 5" from matching inside "Claude Opus 5.6".
    return [n for n in names if not re.search(re.escape(n) + r"(?!\w|\.\d)", line)]


def digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def fetch(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "model-picker-check-guide"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", "replace")


def old_hash(lock: Path):
    """Stored hash, or None when the lock is missing or corrupt (reads as "changed")."""
    try:
        return json.loads(lock.read_text()).get("sha256")
    except (OSError, ValueError, AttributeError):
        return None


def selftest() -> None:
    a = "<html><head><title>x</title></head><body><nav>menu</nav><h1>T</h1><p>a  b</p><script>var x=1</script><table><tr><td>m</td><td>n</td></tr></table><footer>f</footer>Related posts<p>feed</p></body></html>"
    b = a.replace("a  b", "a b").replace("menu", "other menu").replace("feed", "other feed")
    assert extract(a) == "T\na b\n| m | n", repr(extract(a))
    c = a.replace("<p>a  b</p>", "<p>Related posts we like</p><p>a  b</p>")
    assert "a b" in extract(c), "phrase in body must not hide later text"
    assert digest(extract(a)) == digest(extract(b)), "nav/feed/whitespace must not change the hash"
    assert digest(extract(a)) != digest(extract(a.replace("a  b", "a c"))), "content change must change the hash"
    pages = {
        ARTICLE: a.replace("a  b", "a  b " * 600),
        SELECTION: "pick " * 600,
        OVERVIEW: "# O\n## Latest models\n| Feature | Claude Opus 9.1 | Claude Haiku 9 |\n" + "x " * 1200 + "\n## All models\nold",
    }
    base = collect(pages.get)
    assert "x x" in base[OVERVIEW] and "All models" not in base[OVERVIEW], "section cut"
    assert digest(join(base)) == digest(join(collect({**pages, OVERVIEW: pages[OVERVIEW] + " more"}.get)))
    for url, old in ((ARTICLE, "<h1>T"), (SELECTION, "pick"), (OVERVIEW, "Claude Opus 9.1")):
        new = {**pages, url: pages[url].replace(old, old + "z", 1)}
        assert digest(join(collect(new.get))) != digest(join(base)), f"{url} must change the hash"
    section = base[OVERVIEW]
    assert stale_models(section, MODELS_LINE + " Claude Haiku 9, Claude Opus 9.1.") == []
    assert stale_models(section, MODELS_LINE + " Claude Haiku 9.5, Claude Opus 9.1.") == ["Claude Haiku 9"]
    assert stale_models(section, "Claude Haiku 9, Claude Opus 9.1") == ["Claude Opus 9.1", "Claude Haiku 9"], "only the models line counts"
    for name, bad in (
        ("missing section", lambda: collect({**pages, OVERVIEW: "y " * 1200}.get)),
        ("short page", lambda: collect({**pages, SELECTION: "short"}.get)),
        ("failed fetch", lambda: collect({}.__getitem__)),
        ("missing header row", lambda: stale_models("## Latest models\n| Model | Claude Opus 9.1 |", "")),
        ("renamed header cells", lambda: stale_models("| Feature | Opus | Haiku |", "")),
    ):
        try:
            bad()
        except ValueError:
            continue
        raise AssertionError(f"{name} must be an error")
    with tempfile.TemporaryDirectory() as d:
        lock = Path(d) / "l.json"
        assert old_hash(lock) is None, "missing lock"
        lock.write_text("{bad")
        assert old_hash(lock) is None, "corrupt lock"
        lock.write_text("[]")
        assert old_hash(lock) is None, "non-object lock"
        lock.write_text('{"sha256": "x"}')
        assert old_hash(lock) == "x"
    print("selftest ok")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--lock", type=Path, default=LOCK)
    ap.add_argument("--write-hash", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        selftest()
        return 0
    try:
        texts = collect(fetch)
        stale = stale_models(texts[OVERVIEW], a.lock.with_name("guide.md").read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        print(json.dumps({"status": "error", "error": str(e)}))
        return 2
    text = join(texts)
    sha = digest(text)
    if a.write_hash:
        if stale:
            print(json.dumps({"status": "error", "error": "guide.md does not name every current model", "stale_models": stale}))
            return 2
        a.lock.write_text(json.dumps({"urls": list(SOURCES), "sha256": sha, "checked": date.today().isoformat()}, indent=2) + "\n")
        print(json.dumps({"status": "written", "sha256": sha}))
        return 0
    old = old_hash(a.lock)
    out = {"status": "unchanged" if sha == old and not stale else "changed", "sha256": sha, "stale_models": stale}
    if out["status"] == "changed":
        with tempfile.NamedTemporaryFile("w", suffix=".txt", prefix="model-guide-", delete=False) as f:
            f.write(text)
        out["text_file"] = f.name
    print(json.dumps(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
