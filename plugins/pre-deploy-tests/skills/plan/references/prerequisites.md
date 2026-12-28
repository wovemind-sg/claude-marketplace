# Prerequisites of test items

The catalogue the plan skill uses in step 5b ("Make it ready"). A test item that needs something outside the app's default lane, an outside service, another app setting or a tool, is blocked at run time unless the need is found now, made ready and checked. Both earlier runs ended with most sessions blocked for needs that were visible in the code: bot checks and mail off in the lanes, Google sign-in bound to one port, Redis off or production mode or HTTPS needed, a payments sandbox not connected, and checks no lane can do at all.

Find each need from the code the item touches: environment and config reads, feature flags, third-party clients and SDK keys, redirect URI settings, middleware that checks a header or a secret. Give every need a short id (`bot-check`, `email`, `oauth`) and list the items that need it.

## Tools come first

Meet each need yourself before you ask the user anything. Use whichever of the session's tools can look the need up or run its check, without waiting to be told which: CLIs on the machine (`railway`, `gh`, `stripe`, `gcloud`, `wrangler`), MCP servers and skills (Railway, Google, Cloudflare, Stripe and the like). Find them in the skill list and with tool search.

- **Read-only, run without asking:** list or read variables and key names of a service, look up an OAuth client and its redirect URIs, list DNS records and Turnstile widgets, check a webhook endpoint, list test keys, check service status, read the app's own config files.
- **Write or modify, show to the user first:** set or change a variable, add a redirect URI, create a key, widget, tunnel or webhook, change DNS, restart or redeploy a service. Never run one without the approval step in the skill.
- A secret value read from a tool is never printed or written to a file. Pass it to the lane as an environment variable by name.

## The needs

| Need | Signals in the code | How to make it ready | Check | If it cannot be met |
|---|---|---|---|---|
| `bot-check` (Turnstile, reCAPTCHA, hCaptcha) | A site key in templates, a server-side verify call | Use the vendor's documented test keys for the lane (always-pass keys). Cloudflare for an existing widget (read); a test-key variable on the lane is a settings profile. | The form page renders the widget and a submit passes verification in a lane | Leave the form tests out |
| `email` (SMTP, mail API) | SMTP or mail-provider variables, a send helper, OTP or reset flows | A local mail catcher (a port and `SMTP_*` variables in a profile), or the app's dev mode that logs the mail. The test reads the code or message from there. | The app sends one mail and the catcher or log shows it | Leave out tests that need the message |
| `oauth` (Google, Apple, GitHub sign-in) | Client id and redirect URI settings, an `/auth/callback` route | Add each lane port (`8101`, `8102`, …) to the client's allowed redirect URIs, and a test account that can sign in. Google console or CLI to read what is registered. | The sign-in redirect reaches the provider without a redirect URI error | Leave the sign-in tests out; tests that only need a logged-in user use the seeded test account |
| `payments` (Stripe, Airwallex, PayPal sandbox) | Payment SDK, webhook route, price ids | A sandbox key (test mode only) and a webhook tunnel to the lane. Stripe CLI or the provider's MCP server to read test keys and endpoints. | A test payment completes and the webhook arrives | Leave out the payment tests. A live key is never asked for. |
| `api-key` (any other third-party service) | A client with a key variable (mailing list, maps, AI, analytics), custom hostnames through Cloudflare for SaaS | A sandbox or test key or token for a test zone; failing that, the key of the staging service (read by name only). Reading a zone or a list is read-only; creating a hostname or a contact is a write. | One call with the key answers 2xx | Leave out the tests that need the real response |
| `app-settings` | Tests that need another mode: production mode, HTTPS, Redis off, a secret set (`PROXY_SECRET`) or unset, a paywall or feature flag off, a service unconfigured | A **settings profile**: a named set of non-secret variables (`PAYWALL=off`, `REDIS_URL=` unset). A secret is named by its variable, never its value. Sessions group items by profile. | The app starts with the profile and `ready_url` answers | On an integration target a profile cannot be applied: leave the items out |
| `fault` (a database or cache failure, a slow upstream) | Error paths that only run when a dependency fails | A profile when one variable does it (a bad `DATABASE_URL`, a feature flag). | The app starts and shows the error path | No switch: not planned |
| `data-state` | An item that needs existing data (an order, a user in a state, a full quota) | Seed it in `db_setup`, or let the item create its own data in its steps. | The seed command exits 0 | State no step can reach: not planned |
| `tool` (per platform copy) | The chosen copies: `playwright-cli`, a simulator, an emulator, `ffmpeg` | The run skill's preflight table (step 3 of the run skill) lists each check. Run those checks; do not copy the table here. | The preflight command for the copy passes | Drop the copy, or leave its items out |
| `no-lane` | Real Apple Pay or Google Pay, a live payment key, a limit nobody can reach by steps (a guess limit of thousands), a hardware or network failure | Nothing can meet it in a lane. | none | Not planned, with the reason. Never ask the user about it. |

## What the user sees when no tool can do it

Show one block per need, in this shape, then wait:

```
Need: <id>, <what it is for>. Items: <T-NNN list>.
Do this: <the exact steps: the console path, or the command, and the variable names to set>.
Check: <the command that proves it is ready>.
```

Options: "I will set it up" and "Leave its tests out". After "I will set it up", run the check; on a failure show its output and ask again.
