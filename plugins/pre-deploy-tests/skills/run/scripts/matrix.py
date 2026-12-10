#!/usr/bin/env python3
"""Run item scripts (replay) and page checks (sweep) across browser x size x orientation cells with playwright-cli.

  matrix.py cells  --browsers chromium,webkit --sizes phone,tablet,desktop --orientations portrait,landscape --mode pairwise
  matrix.py replay --url URL --scripts DIR --out DIR [--cells NAMES | cell flags] [--repeat 3] [--login login.js] [--jobs N]
  matrix.py sweep  --url URL --routes /,/signup --out DIR [--cells NAMES | cell flags] [--axe axe.min.js] [--login login.js]
  matrix.py --selftest        (no browser)

Item scripts and login.js are each one JS expression: async page => { ... }. BASE (the --url) is in scope.
A '{{ENV:NAME}}' placeholder is filled from the environment into a temp file outside the repo that is deleted
afterwards (run-code cannot read process.env). No secret is written under the repo or printed.
Run from anywhere; playwright-cli creates .playwright-cli/ in --out, so keep --out in a scratch dir."""
import argparse
import itertools
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor

IPHONE_UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1"
IPAD_UA = "Mozilla/5.0 (iPad; CPU OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1"
SIZES = {  # name: (width, height, device scale factor, user agent); portrait, landscape swaps them
    "phone-small": (360, 740, 3, IPHONE_UA), "phone": (390, 844, 3, IPHONE_UA),
    "tablet": (820, 1180, 2, IPAD_UA), "desktop": (1440, 900, 1, None)}
BROWSERS = ("chromium", "chrome", "msedge", "firefox", "webkit")
ORIENTATIONS = ("portrait", "landscape")
LANDSCAPE = "-landscape"

# Embedded in the sweep script; runs in the page. Each check returns a list of findings (empty = clean).
CHECKS_JS = r"""
(touch) => {
  const desc = e => e.tagName.toLowerCase() + (e.id ? '#' + e.id : '') + (typeof e.className === 'string' && e.className ? '.' + e.className.trim().split(/\s+/)[0] : '');
  const shown = e => { const r = e.getBoundingClientRect(), s = getComputedStyle(e); return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none'; };
  const controls = [...document.querySelectorAll('a[href],button,input,select,textarea,[role=button],[tabindex]:not([tabindex="-1"])')].filter(e => !(e.type === 'hidden') && shown(e));
  const root = document.documentElement, cw = root.clientWidth, out = {};
  out.overflow = root.scrollWidth > cw ? [{scrollWidth: root.scrollWidth, clientWidth: cw,
    culprits: [...document.body.querySelectorAll('*')].filter(e => e.getBoundingClientRect().right > cw + 1 && shown(e)).slice(0, 5).map(desc)}] : [];
  out.small_targets = !touch ? [] : controls.map(e => [e, e.getBoundingClientRect()]).filter(([e, r]) => r.width < 44 || r.height < 44)
    .slice(0, 20).map(([e, r]) => ({el: desc(e), width: Math.round(r.width), height: Math.round(r.height)}));
  out.small_inputs = [...document.querySelectorAll('input,textarea,select')].filter(e => shown(e) && !/^(hidden|checkbox|radio|button|submit|reset|range|color|file|image)$/.test(e.type) && parseFloat(getComputedStyle(e).fontSize) < 16)
    .map(e => ({el: desc(e), fontSize: getComputedStyle(e).fontSize}));
  out.img_no_alt = [...document.querySelectorAll('img:not([alt]):not([role=presentation]):not([role=none])')].map(e => ({el: desc(e), src: e.getAttribute('src')}));
  const named = e => e.getAttribute('aria-label') || e.getAttribute('aria-labelledby') || e.getAttribute('title') || (e.labels && e.labels.length) ||
    (e.innerText || e.textContent || '').trim() || (e.querySelector && e.querySelector('img[alt]:not([alt=""])')) || (/^(submit|button|reset)$/.test(e.type) && e.value);
  out.no_name = controls.filter(e => !named(e)).slice(0, 20).map(desc);
  out.offscreen = controls.filter(e => getComputedStyle(e).position === 'fixed').map(e => [e, e.getBoundingClientRect()])
    .filter(([e, r]) => r.bottom > innerHeight || r.right > innerWidth || r.top < 0 || r.left < 0).map(([e, r]) => ({el: desc(e), top: Math.round(r.top), bottom: Math.round(r.bottom), viewportHeight: innerHeight}));
  return out;
}
"""

COMMON_JS = r"""
  const C = __DATA__, BASE = C.base, vp = C.viewport;
  let cdp = null;
  // setViewportSize drops the CDP emulation; item scripts must not resize
  const emulate = async () => {
    if (!vp.emulate) return;
    cdp = cdp || await page.context().newCDPSession(page);
    await cdp.send('Emulation.setDeviceMetricsOverride', {width: vp.width, height: vp.height, deviceScaleFactor: vp.dpr, mobile: vp.mobile});
    await cdp.send('Emulation.setTouchEmulationEnabled', {enabled: vp.touch});
    if (vp.ua) await cdp.send('Emulation.setUserAgentOverride', {userAgent: vp.ua});
  };
  const LOGIN = __LOGIN__;
  const msg = e => String((e && e.message) || e).split('\n')[0].slice(0, 400);
  await emulate();
  if (LOGIN) {
    try { await page.goto(BASE); await LOGIN(page); } catch (e) { return JSON.stringify({login_error: msg(e)}); }
  }
"""

REPLAY_JS = "async page => {" + COMMON_JS + r"""
  const SCRIPTS = [__SCRIPTS__];
  const out = [];
  for (const [name, fn] of SCRIPTS) {
    const runs = [];
    for (let i = 0; i < C.repeat; i++) {
      const r = {start: new Date().toISOString()};
      try {
        if (i > 0) { // every repeat starts fresh: no cookies or storage left by the one before
          await page.context().clearCookies();
          await page.goto(BASE);
          await page.evaluate(() => { localStorage.clear(); sessionStorage.clear(); });
          if (LOGIN) await LOGIN(page);
        }
        await page.goto(BASE); await fn(page); r.pass = true;
      }
      catch (e) {
        r.pass = false; r.error = msg(e);
        r.screenshot = C.shots + '/' + name + '-run' + (i + 1) + '.png';
        try { await page.screenshot({path: r.screenshot}); } catch (e2) { r.screenshot = null; }
      }
      r.end = new Date().toISOString();
      runs.push(r);
    }
    out.push({name, runs, passed: runs.filter(r => r.pass).length, total: runs.length});
  }
  return JSON.stringify({scripts: out});
}
"""

SWEEP_JS = "async page => {" + COMMON_JS + r"""
  const CHECKS = __CHECKS__;
  const FREEZE = '*,*::before,*::after{animation:none!important;transition:none!important;caret-color:transparent!important}';
  const out = [];
  for (const route of C.routes) {
    const r = {route, png: C.shots + '/' + route.replace(/[^A-Za-z0-9]+/g, '_').replace(/^_|_$/g, '') + '.png'};
    if (r.png.endsWith('/.png')) r.png = r.png.replace('/.png', '/home.png');
    try {
      const resp = await page.goto(BASE + route);
      r.status = resp ? resp.status() : null;
      await page.addStyleTag({content: FREEZE});
      await page.evaluate(() => document.fonts.ready);
      await page.waitForLoadState('networkidle');
      const fin = new URL(page.url()).pathname;
      if (fin !== route.split(/[?#]/)[0]) r.redirected_to = fin;
      r.checks = await page.evaluate(CHECKS, vp.touch_rules);
      if (C.axe) {
        try {
          await page.addScriptTag({path: C.axe});
          r.axe = await page.evaluate(async () => (await axe.run()).violations.map(v => ({id: v.id, impact: v.impact, help: v.help, nodes: v.nodes.length, targets: v.nodes.slice(0, 3).map(n => n.target.join(' '))})));
        } catch (e) { r.axe_error = msg(e); }
      }
      // shortcut: plain fullPage shot, scroll containers are not expanded; use capture.py's routine if that matters
      await page.screenshot({path: r.png, fullPage: true});
      await emulate();
    } catch (e) { r.error = msg(e); }
    out.push(r);
  }
  return JSON.stringify({routes: out});
}
"""


def parse_size(s):
    """Size name or WxH -> (name, width, height, dpr, ua). WxH under 481 px wide counts as a phone."""
    if s in SIZES:
        w, h, d, ua = SIZES[s]
        return s, w, h, d, ua
    m = re.fullmatch(r"(\d{2,5})x(\d{2,5})", s)
    if not m:
        raise ValueError(f"size {s!r}: use one of {', '.join(SIZES)} or WxH")
    w, h = int(m[1]), int(m[2])
    return s, w, h, (3 if w <= 480 else 1), (IPHONE_UA if w <= 480 else None)


def make_cell(browser, size, orientation):
    if browser not in BROWSERS:  # playwright-cli silently falls back to chromium for an unknown --browser
        raise ValueError(f"browser {browser!r}: only {', '.join(BROWSERS)}")
    if orientation not in ORIENTATIONS:
        raise ValueError(f"orientation {orientation!r}: only portrait, landscape")
    name, w, h, dpr, ua = parse_size(size)
    land = orientation == "landscape"
    if land:
        w, h = h, w
    mobile = ua is not None
    return {"name": f"{browser}-{name}" + (LANDSCAPE if land else ""), "browser": browser, "size": name, "orientation": orientation,
            "width": w, "height": h, "dpr": dpr, "ua": ua, "mobile": mobile, "touch": mobile,
            # CDP emulation is Chromium-only: other engines get the viewport size alone (touch/UA are not emulated)
            "emulate": mobile and browser in ("chromium", "chrome", "msedge"),
            # touch-target rule applies to phone and tablet sizes, in either orientation
            "touch_rules": min(w, h) < 900}


def full_cells(browsers, sizes, orientations):
    cells = []
    for b, s, o in itertools.product(browsers, sizes, orientations):
        _, w, h, _, _ = parse_size(s)
        if o == "landscape" and w >= h:
            continue  # only a taller-than-wide size has a landscape variant; desktop already is landscape
        cells.append(make_cell(b, s, o))
    return cells


def pairwise_cells(browsers, sizes, orientations):
    """Every size-and-orientation combination once, browsers rotated across them (the explore cell, the first
    browser at the largest size, portrait, comes first); a browser still unused gets a cell on the explore combination."""
    cells = full_cells(browsers, sizes, orientations)
    if not cells:
        return []
    widest = max(cells, key=lambda c: (c["width"] * c["height"], c["orientation"] == "portrait"))
    explore = next((c for c in cells if c["size"] == widest["size"] and c["browser"] == browsers[0] and c["orientation"] == "portrait"), widest)
    combos = []
    for c in cells:
        k = (c["size"], c["orientation"])
        if k not in combos:
            combos.append(k)
    combos.remove((explore["size"], explore["orientation"]))
    chosen = [explore] + [make_cell(browsers[(i + 1) % len(browsers)], s, o) for i, (s, o) in enumerate(combos)]
    for b in browsers:
        if b not in {c["browser"] for c in chosen}:
            chosen.append(make_cell(b, explore["size"], explore["orientation"]))
    return chosen


def parse_cell(name):
    """Inverse of the cell name: <browser>-<size>[-landscape]."""
    land = name.endswith(LANDSCAPE)
    rest = name[: -len(LANDSCAPE)] if land else name
    browser, _, size = rest.partition("-")
    return make_cell(browser, size, "landscape" if land else "portrait")


def csv(s):
    return [x.strip() for x in s.split(",") if x.strip()]


def resolve_cells(a):
    if a.cells:
        return [parse_cell(n) for n in csv(a.cells)]
    f = pairwise_cells if a.mode == "pairwise" else full_cells
    return f(csv(a.browsers), csv(a.sizes), csv(a.orientations))


def fill_env(text, env):
    """Fill {{ENV:NAME}} placeholders; the value is escaped for a JS string in single or double quotes."""
    def sub(m):
        if m[1] not in env:
            raise ValueError(f"environment variable {m[1]} is not set (needed by a {{{{ENV:{m[1]}}}}} placeholder)")
        return json.dumps(env[m[1]])[1:-1].replace("'", "\\'")
    return re.sub(r"\{\{ENV:([A-Za-z_][A-Za-z0-9_]*)\}\}", sub, text)


def scrub(text, env, text_names):
    """Hide the value of every env variable a placeholder used, in text that may be printed or saved."""
    for n in text_names:
        v = env.get(n)
        if v:
            for form in (v, json.dumps(v)[1:-1]):  # raw, and as it appears inside JSON text (quotes, backslashes, non-ASCII escaped)
                text = text.replace(form, "***")
    return text


def placeholder_names(*texts):
    return sorted({n for t in texts for n in re.findall(r"\{\{ENV:([A-Za-z_][A-Za-z0-9_]*)\}\}", t)})


def js_expr(src):
    return src.strip().rstrip(";").strip()


def build_js(template, data, login_src=None, scripts=(), repl=None):
    js = template.replace("__LOGIN__", js_expr(login_src) if login_src else "null")
    js = js.replace("__SCRIPTS__", ",\n".join(f"[{json.dumps(n)}, ({js_expr(s)})]" for n, s in scripts))
    js = js.replace("__CHECKS__", js_expr(CHECKS_JS))
    return js.replace("__DATA__", json.dumps(data))  # data last: user text in it must not be re-scanned


def parse_result(stdout):
    """run-code prints the returned string JSON-encoded on the line after '### Result'."""
    lines = stdout.splitlines()
    if "### Result" not in lines:
        raise ValueError("no result from run-code (output not shown: it may hold a secret)")
    return json.loads(json.loads(lines[lines.index("### Result") + 1]))


def cli_error(stdout):
    """The message playwright-cli prints under '### Error' (it never echoes the script there), else None."""
    lines = stdout.splitlines()
    if "### Error" not in lines:
        return None
    rest = lines[lines.index("### Error") + 1:]
    end = next((i for i, x in enumerate(rest) if x.startswith("### ")), len(rest))
    return " ".join(x.strip() for x in rest[:end] if x.strip())[:400] or None


def cli(cwd, sess, *args):
    for attempt in range(2):
        p = subprocess.run(["playwright-cli", f"-s={sess}", *args], cwd=cwd, capture_output=True, text=True)
        if not (p.returncode and "is not open" in p.stdout + p.stderr) or attempt:
            break
        time.sleep(1)  # open can answer "not open" on the very next command
    if p.returncode or "### Error" in p.stdout.splitlines():
        err = cli_error(p.stdout)  # run_all scrubs every env value a placeholder used out of it
        raise RuntimeError(f"playwright-cli {args[0]} failed (exit {p.returncode}): " + err if err else
                           f"playwright-cli {args[0]} failed (exit {p.returncode}; no error message, other output not shown: it may hold a secret)")
    return p.stdout


def run_cell(cell, js, out, tmp, prefix):
    sess = f"{prefix}-{cell['name']}"
    jsfile = os.path.join(tmp, cell["name"] + ".js")
    with open(jsfile, "w") as f:
        f.write(js)
    try:
        cli(out, sess, "open", *([] if cell["browser"] == "chromium" else ["--browser", cell["browser"]]))
        cli(out, sess, "resize", str(cell["width"]), str(cell["height"]))
        return parse_result(cli(out, sess, "run-code", f"--filename={jsfile}"))
    except Exception as e:
        return {"error": str(e)}
    finally:
        subprocess.run(["playwright-cli", f"-s={sess}", "close"], cwd=out, capture_output=True)


def run_all(a, template, extra, scripts=()):
    """Run template once per cell in parallel; returns [{cell, ...result}]. Writes nothing secret under --out."""
    out = os.path.abspath(a.out)
    os.makedirs(out, exist_ok=True)
    cells = resolve_cells(a)
    login = open(a.login).read() if a.login else None
    names = placeholder_names(login or "", *(s for _, s in scripts))
    env = dict(os.environ)
    tmp = tempfile.mkdtemp(prefix="matrix-")  # outside the repo; holds filled secrets, deleted below
    prefix = f"pdt{os.getpid()}"
    try:
        def one(cell):
            shots = os.path.join(out, cell["name"])
            os.makedirs(shots, exist_ok=True)
            data = {"base": a.url.rstrip("/"), "viewport": cell, "shots": shots, **extra}
            js = fill_env(build_js(template, data, login, scripts), env)
            res = run_cell(cell, js, out, tmp, prefix)
            return {"cell": cell["name"], **json.loads(scrub(json.dumps(res), env, names))}
        with ThreadPoolExecutor(max_workers=max(1, min(a.jobs or 4, len(cells)))) as ex:
            return list(ex.map(one, cells))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def cmd_replay(a):
    scripts = [(os.path.splitext(f)[0], open(os.path.join(a.scripts, f)).read()) for f in sorted(os.listdir(a.scripts)) if re.fullmatch(r"T-\d+\.js", f)]
    if not scripts:
        sys.exit(f"no T-NNN.js files in {a.scripts}")
    res = run_all(a, REPLAY_JS, {"repeat": a.repeat}, scripts)
    return {"url": a.url, "repeat": a.repeat, "cells": res}


def cmd_sweep(a):
    res = run_all(a, SWEEP_JS, {"routes": csv(a.routes), "axe": os.path.abspath(a.axe) if a.axe else None})
    return {"url": a.url, "cells": res}


def summarize_sweep(r):
    """Per cell and route: counts of findings per check."""
    s = []
    for c in r["cells"]:
        for rt in c.get("routes", []):
            n = {k: len(v) for k, v in (rt.get("checks") or {}).items() if v}
            if rt.get("axe"):
                n["axe"] = len(rt["axe"])
            s.append({"cell": c["cell"], "route": rt["route"], "findings": n, **({"status": rt["status"]} if (rt.get("status") or 0) >= 400 else {}),
                      **({"redirected_to": rt["redirected_to"]} if rt.get("redirected_to") else {}),
                      **({"error": rt["error"]} if rt.get("error") else {})})
    return s


def add_cell_args(p):
    p.add_argument("--cells", help="cell names (from the cells command); overrides the flags below")
    p.add_argument("--browsers", default="chromium,webkit")
    p.add_argument("--sizes", default="phone-small,phone,tablet,desktop")
    p.add_argument("--orientations", default="portrait,landscape")
    p.add_argument("--mode", choices=["full", "pairwise"], default="pairwise")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--selftest", action="store_true")
    sub = ap.add_subparsers(dest="cmd")
    c = sub.add_parser("cells")
    add_cell_args(c)
    c.add_argument("--json", action="store_true")
    for name in ("replay", "sweep"):
        p = sub.add_parser(name)
        add_cell_args(p)
        p.add_argument("--url", required=True)
        p.add_argument("--out", required=True, help="scratch dir for screenshots and JSON (not in the repo)")
        p.add_argument("--login", help="login.js, one async page => {...} expression")
        p.add_argument("--jobs", type=int, help="cells run in parallel (default 4)")
        if name == "replay":
            p.add_argument("--scripts", required=True, help="dir of T-NNN.js")
            p.add_argument("--repeat", type=int, default=1)
        else:
            p.add_argument("--routes", required=True)
            p.add_argument("--axe", help="path to axe.min.js")
    a = ap.parse_args()
    if a.selftest:
        return selftest()
    if a.cmd == "cells":
        cells = resolve_cells(a)
        print(json.dumps(cells, indent=1) if a.json else "\n".join(c["name"] for c in cells))
    elif a.cmd in ("replay", "sweep"):
        res = (cmd_replay if a.cmd == "replay" else cmd_sweep)(a)
        with open(os.path.join(a.out, a.cmd + ".json"), "w") as f:
            json.dump(res, f, indent=1)
        print(json.dumps(summarize_sweep(res) if a.cmd == "sweep" else res, indent=1))
        bad = any("error" in c or "login_error" in c for c in res["cells"])
        sys.exit(1 if bad else 0)
    else:
        ap.print_help()


def selftest():
    B, S, O = ["chromium", "webkit"], ["phone-small", "phone", "tablet", "desktop"], ["portrait", "landscape"]
    full = full_cells(B, S, O)
    assert len(full) == 2 * (3 * 2 + 1), len(full)  # desktop has no landscape cell
    assert len({c["name"] for c in full}) == len(full)
    pw = pairwise_cells(B, S, O)
    assert len(pw) < len(full)
    assert {c["browser"] for c in pw} == set(B) and {c["size"] for c in pw} == set(S) and {c["orientation"] for c in pw} == set(O)
    assert pw[0]["name"] == "chromium-desktop", pw[0]["name"]  # explore cell
    assert {(c["size"], c["orientation"]) for c in pw} == {(c["size"], c["orientation"]) for c in full}  # every combination
    assert [c["name"] for c in pairwise_cells(B, ["phone", "desktop"], O)] == ["chromium-desktop", "webkit-phone", "chromium-phone-landscape"]
    assert pairwise_cells(["webkit", "chromium"], ["phone"], ["portrait"])[0]["name"] == "webkit-phone"
    assert pairwise_cells(B, ["desktop"], O) == [make_cell("chromium", "desktop", "portrait"), make_cell("webkit", "desktop", "portrait")]
    for c in full:
        assert parse_cell(c["name"]) == c, c["name"]
    ls = make_cell("webkit", "phone", "landscape")
    assert (ls["width"], ls["height"], ls["emulate"], ls["touch_rules"]) == (844, 390, False, True)
    assert make_cell("chromium", "800x600", "portrait")["mobile"] is False and make_cell("chromium", "desktop", "portrait")["touch_rules"] is False
    for bad in (lambda: make_cell("netscape", "phone", "portrait"), lambda: parse_size("huge"), lambda: make_cell("chromium", "phone", "tilted")):
        try:
            bad()
            raise AssertionError("expected ValueError")
        except ValueError:
            pass
    env = {"U": "a'b\"c\\d", "P": "pw"}
    assert fill_env("fill('{{ENV:U}}'); x=\"{{ENV:P}}\"", env) == "fill('a\\'b\\\"c\\\\d'); x=\"pw\""
    try:
        fill_env("{{ENV:NOPE}}", env)
        raise AssertionError("expected ValueError")
    except ValueError as e:
        assert "NOPE" in str(e)
    assert placeholder_names("{{ENV:P}} {{ENV:U}} {{ENV:P}}") == ["P", "U"]
    assert scrub("typed pw here", env, ["P"]) == "typed *** here"
    assert scrub(json.dumps("got p\"\xe4!"), {"Q": "p\"\xe4"}, ["Q"]) == json.dumps("got ***!")
    js = build_js(REPLAY_JS, {"base": "http://x", "k": "__SCRIPTS__"}, "async page => { await 1; };", [("T-001", "async page => { 1; };\n"), ("T-002", "async page => {}")])
    assert '["T-001", (async page => { 1; })]' in js and "const LOGIN = async page => { await 1; };" in js
    assert "__LOGIN__" not in js and "__DATA__" not in js and js.count('"k": "__SCRIPTS__"') == 1
    assert "const LOGIN = null;" in build_js(SWEEP_JS, {}) and "__CHECKS__" not in build_js(SWEEP_JS, {})
    assert parse_result('x\n### Result\n"{\\"a\\":1}"\n### Ran') == {"a": 1}
    assert cli_error("### Error\nSyntaxError: missing )\n### Ran\nx") == "SyntaxError: missing )"
    assert cli_error("### Result\n\"x\"") is None and cli_error("### Error\n") is None
    try:
        parse_result("nothing")
        raise AssertionError("expected ValueError")
    except ValueError:
        pass
    r = {"cells": [{"cell": "c", "routes": [{"route": "/", "checks": {"overflow": [1], "no_name": []}, "axe": [1, 2]}, {"route": "/x", "error": "boom"}, {"route": "/gone", "status": 404, "checks": {}}, {"route": "/account", "redirected_to": "/login", "checks": {}}]}]}
    assert summarize_sweep(r) == [{"cell": "c", "route": "/", "findings": {"overflow": 1, "axe": 2}}, {"cell": "c", "route": "/x", "findings": {}, "error": "boom"}, {"cell": "c", "route": "/gone", "findings": {}, "status": 404}, {"cell": "c", "route": "/account", "findings": {}, "redirected_to": "/login"}]
    print("matrix.py selftest ok")


if __name__ == "__main__":
    main()
