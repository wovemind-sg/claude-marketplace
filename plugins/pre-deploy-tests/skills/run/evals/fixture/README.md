# Sample app with planted bugs

Stdlib Python app that `/pre-deploy-tests:run` is tried on. Start: `python3 app.py --port 8123`; `/health` answers when ready. Login reads `TEST_EMAIL` and `TEST_PASSWORD` (defaults `test@example.com` / `secret`).

Routes: `/`, `/signup`, `/login`, `/account` (needs login).

Planted bugs (also in `../evals.json`):

1. `/`: the banner is 420 px wide, so the page scrolls sideways at 360 px.
2. `/`: the search input has `font-size:13px` (Safari on iOS zooms in on focus).
3. `/`: the Checkout button is fixed at `top:480px`, so it is off-screen in phone landscape (390 px high).
4. `/signup`: the server accepts an empty or malformed email (only the browser checks it).
5. `/`: the logo image has no `alt`.
