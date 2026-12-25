# Cutover: removing Python and switching deploy

Do §1 before the e2e gate, because that gate runs on the rewritten conftest. Start the rest only after every gate in SKILL.md passed. Everything here is on the `go-migration` branch; nothing is committed without the user's ok, and nothing is deployed by the skill — the last step is instructions for the user.

## 1. Rewrite `tests/conftest.py` (if `tests/` stays)

The Python conftest spawned uvicorn and often imported `app.` for fixtures. Replace the server fixture with one that builds and runs the Go binary:

```python
import os, socket, subprocess, time
import pytest

def _offset():
    # pytest does not load .env: read the worktree's TEST_PORT_OFFSET from it (env var wins)
    if "TEST_PORT_OFFSET" in os.environ:
        return int(os.environ["TEST_PORT_OFFSET"])
    try:
        for line in open(".env"):
            k, _, v = line.partition("=")
            if k.strip() == "TEST_PORT_OFFSET":
                return int(v.strip())
    except OSError:
        pass
    return 0

def _worker():
    # pytest-xdist workers are gw0, gw1, ...; no xdist -> 0
    return int(os.environ.get("PYTEST_XDIST_WORKER", "gw0")[2:])

PORT = 8765 + _offset() + _worker()

def _wait(port, timeout=30):
    deadline = time.time() + timeout
    while time.time() < deadline:
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) == 0:
                return
        time.sleep(0.2)
    raise RuntimeError(f"server on :{port} did not start")

@pytest.fixture(scope="session")
def base_url(tmp_path_factory):
    # one binary and one port per xdist worker: no shared ./out, no port clash
    binary = str(tmp_path_factory.mktemp("bin") / "out")
    subprocess.run(["go", "build", "-o", binary, "./cmd/server"], check=True)
    env = {**os.environ, "PORT": str(PORT)}
    proc = subprocess.Popen([binary], env=env)
    try:
        _wait(PORT)
        yield f"http://127.0.0.1:{PORT}"
    finally:
        proc.terminate()
        proc.wait(timeout=10)
```

Tests own their data (unique values per test, no shared fixtures rows), so workers can share the database; a test that fails only under `-n auto` gets its isolation fixed, not marked serial.

Keep whatever the old conftest did beyond starting the server (seeding, Playwright options), but anything that imported `app.` must become HTTP calls against the server or raw SQL through `psycopg2`. Then `uv run pytest --collect-only -q` must list the same tests as before.

## 1b. Worktree isolation

Add the Go isolation from go-webapp-template (read from the skill at runtime, as for the other files): `cmd/worktree-env/main.go` (`references/go-files.md`), the `.claude/settings.json` SessionStart/SessionEnd hooks, and the Makefile `PORT` line plus `worktree-env` / `worktree-reap` targets (`references/config-files.md`). Apply the template's DB/Redis gating from the project's own features.

If the source project already has `scripts/worktree_env.py` or SessionStart/SessionEnd hooks calling it, replace both with the Go version and keep its values so live worktrees' `.env` files stay valid:
- Read from the Python script: slot key (e.g. `HOPSLOT_SLOT`, replacing `WT_SLOT` everywhere in the Go file: the `overridden` map, the slot lookup in `claimedSlots` and the `WT_SLOT=%d` line written to the new `.env`; otherwise new worktrees' slots go unseen and a live worktree's DB gets reaped), base port (replacing `basePort`), DB name pattern and reap regex (replacing `dbPrefix` and `appName`-derived names), lock file name, Redis handling, `TEST_PORT_OFFSET` formula.
- Edit the Go constants to those values instead of the template defaults, and merge any hook entries not related to the script instead of overwriting `.claude/settings.json`.
- Prove it: run `go run ./cmd/worktree-env` in a worktree that already has a `.env`; it must be a no-op and leave the slot, port and DB name unchanged.
- Only then `git rm scripts/worktree_env.py` (and drop it from CI/docs). Never remove it before the Go one is in place.

## 2. Minimal `pyproject.toml`

```toml
[project]
name = "<app-name>-tests"
version = "0.0.0"
requires-python = ">=3.11"
dependencies = []

[dependency-groups]
test = [
    "pytest>=8.3",
    "pytest-playwright>=0.6",
    "pytest-xdist>=3.5",
    # keep only what else tests/ imports: httpx, psycopg2-binary ...
]

[tool.pytest.ini_options]
testpaths = ["tests"]
```

Run `uv lock` to regenerate `uv.lock` from it. If there is no `tests/` directory, delete `pyproject.toml` and `uv.lock` instead.

## 3. Deploy files

- `railpack.json` at the repo root — required for two reasons: the tests-only `pyproject.toml` would otherwise let Railpack pick Python, and the root `embed.go` (`package app`, non-main) makes Railpack's default `go build -o out` build the root package into a non-executable archive (`./out: Permission denied` at start):
  ```json
  {
    "$schema": "https://schema.railpack.com",
    "provider": "golang",
    "steps": {
      "build": { "commands": ["go build -ldflags=\"-w -s\" -o out ./cmd/server"] }
    }
  }
  ```
  Extra build steps (e.g. `npm ci --omit=dev`) go after this command in the same `commands` array. A bare `{"provider": "golang"}` is not enough.
- `Procfile` → exactly `web: ./out` (replace any gunicorn line or `start.sh` reference).
- No `railway.json` / `railway.toml`: config-as-code overrides the dashboard. If the project has one, remove its `preDeployCommand`, `startCommand` and build settings, then delete the file if nothing else remains; if anything else remains in it, stop and ask the user (moving those settings to the dashboard is their call). Migrations run through the pre-deploy command the user sets in the dashboard (§7).
- Delete `start.sh` / `entrypoint.sh` if they existed; whatever they did (`alembic upgrade head`) is replaced by the dashboard pre-deploy command (§7).
- `.env.example`: same keys as before minus `WEB_CONCURRENCY` / worker-count variables; add `PORT=8000`.

## 4. Delete Python

```
git rm -r app alembic alembic.ini .python-version
git rm -f start.sh requirements.txt base_requirements.txt   # whichever exist
find . -name __pycache__ -type d -prune -exec rm -rf {} +
```

Leave `tests/` (if kept), `templates/`, `static/`, `mobile/`. Then `grep -rn --include='*.py' . -l` must list only files under `tests/`.

## 5. Makefile, .gitignore

Makefile = the go-webapp-template one (`references/config-files.md`) plus, if tests stay:

```makefile
test-e2e:
	uv run --group test pytest tests -n auto
```

(tab-indented). `.gitignore` = the template's plus `.venv/` and `.pytest_cache/` when tests stay.

## 6. CI, docs

- `.github/workflows/*.yml`: replace `uv sync` / `alembic upgrade head` / `pytest` steps with `go build ./... && go vet ./... && go test ./...`, `./out migrate up` against the CI database, then `make test-e2e` if tests stay. Use `actions/setup-go` with the version from `go.mod`.
- `README.md`: stack, `make dev`, `make migrate-up`, migrations run via the pre-deploy command set in the Railway dashboard (manual: `railway ssh --service <svc> -- ./out migrate up`).
- Project `CLAUDE.md`: load `claude-md-management:claude-md-improver` if the `claude-md-management` plugin is installed (otherwise skip it, edit the file directly and say so in the report) and update — stack, layout (`cmd/`, `internal/`), the Go commands, the signed-cookie rule, the goose migration rule, and the fact that `tests/` is Python Playwright run with `uv`.
- Delete `.planning/` from the migration unless the project already used it for other work.

## 7. Hand the deploy to the user

Print this checklist; do not run it:

1. Railway → service → Settings → Deploy → Pre-deploy Command: set it to `./out migrate up` (replacing `alembic upgrade head` if that is there). Do this before merging; a leftover alembic command fails every deploy (no Python in the image), an empty one deploys without migrations.
2. Railway → service variables: remove `WEB_CONCURRENCY`, `*_WORKERS` overrides if any; keep everything else, including `DB_PING_*` / `REDIS_PING_*` (names are unchanged).
3. Merge `go-migration` → deploy. Watch the build log: first lines must name the Go provider and show `go build ... -o out ./cmd/server`; the start command is `./out`.
4. The pre-deploy log shows `./out migrate up` applying `00001_baseline.sql` (a no-op on the data); `railway ssh --service "<service name>" -- ./out migrate status` shows it applied.
5. Open the app with a browser that still holds a session cookie from the Python app — you should still be logged in.
6. Watch logs for 10 minutes: every request line is `METHOD /path -> status (Nms)`; no 500s.
7. Later, once rollback to Python is off the table: `make migrate-create name=drop_alembic_version` with `DROP TABLE IF EXISTS alembic_version;` in `Up` and a no-op `Down`.

Rollback before step 7: restore the previous Pre-deploy Command in the dashboard (the Python commit has no `./out`, so `./out migrate up` would fail its deploy), then redeploy the previous commit; the schema is untouched (the baseline created nothing), and `goose_db_version` is an extra table Alembic ignores.
