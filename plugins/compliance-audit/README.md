# compliance-audit

Audits a product repo for legal and regulatory compliance gaps and publishes the report as a private claude.ai Artifact page: findings ranked by legal risk, each card explaining the law or store rule in plain words, what was found (`file:line` evidence), the exact fix and an owner (engineer / founder). It follows one rule: do the minimal work that makes you compliant. Anything not required is left out, and where the law can be read more than one way it takes the most lenient defensible reading and lists it under "Legal stances taken". Each card has a running ID, a 1–10 risk score for deploying without the fix, the planning questions Claude would ask before fixing it (answer boxes, saved and shared), and a "Copy for Claude" button that copies the card plus your answers as a plan-mode prompt. Editors mark each card In progress, Done or Won't fix; status and answers are shared with everyone who opens the page.

Built for micro software companies shipping native apps (iOS/Android, incl. Capacitor), web apps and SaaS on FastAPI or Go backends with Postgres, Redis and Railway. Default jurisdictions: EU/EEA, US, UK, Israel, Singapore (inferred per run from where the product shows targeting).

**Not legal advice.** The report is a generated audit. Items under "Legal stances taken" are readings a lawyer should confirm.

## Install

```
claude plugin marketplace add wovemind-sg/claude-marketplace
/plugin install compliance-audit@wovemind
```

Installing compliance-audit also installs the plugins it depends on: `plan-tools` (which brings `fastapi-template` and `htmx-vs-alpine`) and `ntfy`.

## Requirements

- **Claude Code with Artifacts enabled.** The report is published as a private claude.ai Artifact page, and `apply` reads it back from there.
- **Python 3** for the detector and card-parsing scripts. They use only the standard library. `license_scan.py` uses `pip-licenses`, `go-licenses` or `license-checker` when one is installed and falls back to reading package metadata otherwise.
- **For `apply`:** `git`, the GitHub CLI (`gh`) signed in with push access, and auto-merge enabled on the repository. It drives `plan-tools` (`split-plan`, `plan-split-implment`, `finalize-pr`) and sends push notifications through the `ntfy` plugin, so set the ntfy `server` setting first.

## Settings and environment variables

No environment variables are needed. The plugin has one setting, which you change with `/plugin configure compliance-audit@wovemind`:

| Setting | Default | What it does |
|---|---|---|
| `default_base_branch` | empty | The branch `apply` opens PRs against when you do not pass `--base`. Empty means the repository's default branch. |

A setting only takes effect after you open the settings dialog and save it once.

## Opinionated defaults

| Default | Change it with |
|---|---|
| Markets: inferred from evidence of targeting (language, currency, store territories, marketing copy, company seat); never asked | `--markets <list>` on `audit` |
| Company size: micro (fewer than 10 staff and at most EUR 2M turnover) | `--size micro\|small\|larger` on `audit` |
| Target stack: FastAPI or Go backends with Postgres, Redis and Railway, native iOS/Android apps including Capacitor, web apps and SaaS. Other stacks are audited, but the security and hosting checks are written for this one. | not configurable |
| `apply` plans with Opus and implements with Sonnet | `--planner <model>`, `--implementer <model>` |
| Each card gets a branch named `compliance/<card>` | `--branch-prefix <prefix>` |
| Each card's PR is set to squash auto-merge and the skill waits for the merge | not configurable |
| PRs go to the repository's default branch | `--base <branch>` or the `default_base_branch` setting |

## Usage

```
/compliance-audit:audit [focus] [--markets EU,US,UK,Israel,Singapore] [--size micro|small|larger]   # defaults: markets inferred from the repo, micro
```

`focus` is optional, e.g. `EU only`, `app store only`, `licensing`. Run it from the root of the repo you want audited.

After answering the planning questions on the report page:

```
/compliance-audit:apply [artifact url] [--planner opus] [--implementer sonnet] [--base <branch>] [--branch-prefix <prefix>]   # default prefix compliance/
```

Implements every card not marked Done or Won't fix, one PR per card. It orders cards by dependency (legal documents last), then per card: an Opus subagent plans from the card and your saved answers and decides every legal point by the same rules (minimal work, most lenient defensible reading), so it asks technical questions only (where a chosen stance can be implemented several ways, or a fact only you know); each legal decision is recorded under "Legal decisions" in the card's PR; `/plan-tools:split-plan` splits the plan if needed; Sonnet subagents implement it (`/plan-tools:plan-split-implment` when split); anything they surface is fixed on the same branch, never opened as a follow-up issue; `/plan-tools:finalize-pr` reviews, runs the test plan once and raises the PR against `--base` (default: the plugin setting `default_base_branch`, set with `/plugin configure compliance-audit@wovemind`; when empty, the repository's default branch) with the results in the body; the PR is set to squash auto-merge and the skill waits for the merge, merging the base branch back in whenever it moves. The card is then marked Done and the next card starts. Cards whose fix lies outside the repo (store consoles, registrations) are listed at the end, not implemented. After the last card it publishes a private "<product> Legal Review" Artifact for a lawyer: every legal stance and decision, plus the questions only a lawyer can answer, each with its own context (rule and link, the relevant facts about the service, the decision and why it is defensible, what to confirm).

It runs unattended apart from technical planning questions. When stuck (auto-merge disabled, a check failing three times, a review needed for hours), it sends an ntfy push at priority 4 and waits.

Requires the `plan-tools` and `ntfy` plugins from this marketplace, `gh` authenticated with push access, and auto-merge enabled on the repo. The artifact URL defaults to the newest compliance audit for the current repo. Re-running resumes: Done cards are skipped and open card PRs are picked up where they were.

## Fixed policies

- **Location-scoped rules.** A rule that applies because of where a user is (EU/EEA, UK, a US state, Israel, Singapore) is applied to everyone when it adds no friction (a notice, a policy section, a rights flow), and only to users in that location when it adds a screen, step or restriction (cookie consent, age gates, consent prompts), with location detected from the IP (Cloudflare `CF-IPCountry` or geolocation) and the client timezone. When the location is unknown or the signals disagree, the strictest rules apply.
- **Retention.** Anonymous analytics is kept indefinitely; user data is kept while the account is active and erased on account deletion. The audit checks that the analytics really is anonymous.
- **Do it, don't ask.** Technical facts and steps that a CLI, skill or MCP tool can reach (Railway backups, the Cloudflare R2 off-platform backup, the first restore test) are checked by `audit` and run by `apply`, never asked. `apply` never deletes or overwrites production data; restore tests go to a throwaway target.

## What a run does

1. **Detect** — runs `detect_signals.py` and `license_scan.py`, then reads what scripts cannot judge (legal pages, consent UI, retention jobs, logging, store manifests).
2. **Infer** — business, market, company and legal facts (markets, entity size, B2C/B2B, minors, AI, payments, sub-processors) are never asked. The audit investigates with read-only tools (git, `gh`, the live site, Stripe, Railway via the `use-railway` skill and Cloudflare/R2 via the Cloudflare skills; it asks you to run `! railway login` or `! wrangler login` when needed) and, where evidence is missing, takes the most lenient defensible stance and records it under "Legal stances taken" and as "Assumed" in the Profile. At most one question is allowed, and only for a technical fact exploration cannot reach. Each card's planning questions are technical only; an answer it is almost sure of is prefilled, highlighted for you to confirm.
3. **Route** — loads only the reference modules that apply (privacy per jurisdiction, app stores, EU digital acts, AI, payments, minors, accessibility, licensing, security, contracts).
4. **Audit** — checks each requirement against the code and config, assigns a severity (Blocker or Required; anything not required is dropped), picks an owner (engineer or founder).
5. **Report** — fills `skills/audit/assets/report-template.html` and publishes it as an Artifact. Re-running the audit republishes to the same artifact, so statuses and answers carry over. Nothing in the audited repo is written or modified.

## What gets written

A private claude.ai Artifact page (requires Claude Code with Artifacts enabled), with these sections:

- Header, disclaimer, how-to-read legend and summary counts
- **Profile** — markets, company, product, detected signals, assumptions, rule sets checked, licence scan, sources re-verified
- **Blockers** — store rejection or unlawful to distribute today, with `file:line` evidence
- **Required** — legal duty unmet, lower enforcement risk or in force within 12 months (date stated)
- **Checked and fine**
- **Legal stances taken** — each grey area, the lenient reading chosen and why it is defensible
- **Deadlines** — date | obligation | status

Secret values are never copied into the report, only their `file:line`.

## Modules

Reference modules in `skills/audit/references/`, loaded only when they apply:

| Module | Scope |
|---|---|
| `privacy-gdpr-uk.md` | EU GDPR, UK GDPR, ePrivacy/PECR, DUAA 2025: notices, cookies, data-subject rights, retention, DPAs, transfers, breach, representatives, ICO fee. |
| `security-baseline.md` | "Appropriate technical measures" mapped to FastAPI/Go, Postgres, Redis, Railway and mobile: TLS, hashing, secrets, backups, logs, auth hardening, disclosure. |
| `contracts-docs.md` | Privacy policy, terms/EULA, DPA and sub-processors, cookie and refund policies, liability, governing law, imprint, trademarks, notices. |
| `licensing-sbom.md` | OSS licence compatibility (SaaS vs distributed app), attribution, SBOM, AI model/API terms, fonts and assets. |
| `privacy-us.md` | US state comprehensive laws and thresholds, GPC, CCPA links, FTC Act §5, CAN-SPAM, TCPA, Health Breach Notification Rule, state breach laws. |
| `privacy-israel-singapore.md` | Israel PPL + Amendment 13, Data Security Regulations, Spam Law; Singapore PDPA, DPO, breach notification, DNC Registry, Spam Control Act. |
| `payments.md` | PCI DSS scope, Apple IAP / Play Billing, restore and subscription disclosures, US auto-renewal laws, EU withdrawal and price rules, VAT/GST, disputes. |
| `ai-features.md` | EU AI Act Art. 50 transparency and risk screening, GDPR for LLM vendors, US state AI laws, store AI-content policies, prompt-injection cross-ref. |
| `minors.md` | COPPA amended Rule, Apple Kids / Play Families, GDPR Art. 8, UK Children's Code and Online Safety Act, US state kids and app-store age laws. |
| `app-stores.md` | Apple and Google Play rules: privacy manifest and labels, Data safety, account deletion, Sign in with Apple, ATT, permission strings, target API, developer verification, DSA trader status, Capacitor specifics. |
| `eu-digital-acts.md` | DSA, AI Act literacy, Cyber Resilience Act, Data Act switching, EAA, NIS2, e-commerce information duties, geo-blocking, P2B — each with a scope test and micro-entity default. |
| `accessibility.md` | WCAG 2.1 AA / EN 301 549 checks mapped to code, native screen-reader and text-size checks, EAA, ADA Titles II/III, UK Equality Act, accessibility statement, store labels. |

`_index.md` holds the routing table (signal/answer → modules) that SKILL.md embeds, plus each module's `applies-when` and `last-reviewed` lines.

## Scripts

All Python 3 stdlib, in `skills/audit/scripts/`. Each detector has a `--selftest` that exits 1 on failure.

| Script | Usage | Output |
|---|---|---|
| `detect_signals.py` | `detect_signals.py <repo> [--json]` / `--selftest` | `{"stack", "signals": {id: [{file, line, match}]}, "missing"}`; up to 5 hits per signal. `missing` means "not detected", never "absent". |
| `license_scan.py` | `license_scan.py <repo> [--json]` / `--selftest` | `{"ecosystems", "packages": [{name, version, license, class, via}], "flags", "tool_used", "notes"}`; classes `strong_copyleft`, `weak_copyleft`, `permissive`, `unknown`. Uses `pip-licenses` / `go-licenses` / `license-checker` when available, else reads `.venv` metadata, `node_modules`, or manifest names. Never installs into the audited repo. |
| `check_sources.py` | `check_sources.py [references_dir]` | Maintainer tool: `status  last-modified  url` for every source; exits 1 on any 4xx. |

`skills/apply/scripts/` (used by `apply`):

| Script | Usage | Output |
|---|---|---|
| `parse_cards.py` | `parse_cards.py <report.html>` / `--selftest` | JSON list of cards: `id`, `sid` (title slug, the db key for status and answers), `severity`, `risk`, `title`, `sections`, `questions`, `suggestions` (prefilled answer per question, `""` when none). |
| `wait_pr.sh` | `wait_pr.sh <pr> [interval=60] [max-hours=6] [required-status]` | Polls a PR, waking early on `gh event listen` events when available; exit 0 merged, 10 behind/conflicting, 20 closed, 30 check failed, 40 timed out, 50 required status missing. |

`detect_signals.py` skips tests, comment lines, Markdown prose, lockfiles, virtualenvs, `node_modules`, build output and `.claude/` worktrees, so evidence points at shipped code.

## Maintainers

Every module in `skills/audit/references/` starts with a `last-reviewed: YYYY-MM-DD` line and a `sources:` bullet list.

- **90-day freshness rule:** during an audit, a module whose `last-reviewed` is older than 90 days has its first sources re-fetched and the report records what was re-verified. The audit never edits references.
- **Adding a module:** copy the header format of an existing module exactly (`# Title`, `last-reviewed:`, `applies-when:`, `sources:` list, then `## Who it applies to and thresholds`, `## Requirements → checks` with the 7-column table, `## Deadlines`, `## Needs a lawyer`); use only signal IDs that `detect_signals.py` emits; keep it 80–200 lines. Then add a routing row to table 1 of `_index.md`, copy its `applies-when:` line verbatim into table 2 and its date into table 3, list it in the Modules table above, run `check_sources.py`, and bump `version` in `.claude-plugin/plugin.json`.
- **Refreshing a module:** run `python3 skills/audit/scripts/check_sources.py`, fix any 4xx or moved URLs, re-read the sources for changed thresholds, deadlines or effective dates, update the tables, then bump `last-reviewed:` to today and bump `version` in `.claude-plugin/plugin.json`.

## Example

Audit only the EU and UK rules for a small company, then implement the open cards against a `develop` branch:

```
/compliance-audit:audit --markets EU,UK --size small
/compliance-audit:apply --base develop
```

## Example report excerpt

From a real run on a FastAPI + Capacitor family app (names and paths anonymised):

```
## Profile
- Markets: EU/EEA, US, UK, Israel, Singapore (detected: the privacy policy says the app is available globally).
- Entity size: micro (assumed) · Customers: B2C (detected) · Minors: yes, inside a parent-managed account (detected).
- Questions asked: none. Stances taken: data residency unknown, treated as EU-hosted (assumed); no breach in the last 24 months (assumed).
- Modules loaded: privacy-gdpr-uk, security-baseline, contracts-docs, licensing-sbom, app-stores, eu-digital-acts, privacy-us,
  privacy-israel-singapore, ai-features, minors, accessibility. Skipped: payments (no payment SDK; terms say the app is free).

## Blockers
1. **Analytics device cookie is set before any consent** — ePrivacy Directive Art. 5(3); UK PECR reg. 6 — `app/main.py:63`
   Gap: Every visitor receives a persistent analytics identifier and events are sent to the analytics provider before any choice is offered.
   Fix: Do not mint the cookie or send events until the parent opts in; make "decline" as easy as "accept"; keep the settings toggle for withdrawal.
   Owner: engineer · Source: https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:32002L0058
```

A Capacitor shell that loads a remote server (`server.url`) gets a scoped report: server-side items (accounts, deletion, legal pages) are marked "verify in the server repo" and never become Blockers from the shell alone. Audit the server repo too.

## Disclaimer

This plugin produces an automated compliance audit to help prioritise work. It is not legal advice, does not create a lawyer-client relationship, and may be incomplete or out of date. Confirm anything listed under "Legal stances taken", and any decision with legal consequences, with qualified counsel in the relevant jurisdiction.
