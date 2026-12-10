#!/usr/bin/env python3
"""Sample app for /pre-deploy-tests:run with planted bugs (see README.md). Stdlib only, no database.
Usage: python3 app.py --port 8123    (login reads TEST_EMAIL and TEST_PASSWORD from the environment)"""
import argparse
import os
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# 1x1 transparent GIF: the image itself is not the bug, the missing alt is
GIF = b"GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff!\xf9\x04\x01\x00\x00\x00\x00,\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;"

PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title}</title><style>
body{{font:16px system-ui;margin:0;padding:16px}} nav a{{margin-right:16px;padding:14px 4px;display:inline-block}}
input,button{{font-size:16px;padding:12px;min-height:44px}} label{{display:block;margin:8px 0}}
{css}</style></head><body><nav><a href="/">Home</a><a href="/signup">Sign up</a><a href="/login">Log in</a><a href="/account">Account</a></nav>
<h1>{title}</h1>{body}</body></html>"""

HOME = """<img src="/logo.gif" width="40" height="40">
<p>Welcome to the sample shop.</p>
<input id="search" type="text" placeholder="Search" aria-label="Search" style="font-size:13px">
<div class="banner">Free shipping on every order over fifty dollars, this week only</div>
<button class="checkout" type="button">Checkout</button>"""
# bug 1: banner is 420 px wide, overflows at 360 px. bug 3: fixed button at top:480px is below the fold in phone landscape (390 px high)
HOME_CSS = ".banner{width:420px;background:#eef;padding:8px}.checkout{position:fixed;top:480px;right:12px}"

SIGNUP = """<form method="post" action="/signup"><label>Email <input name="email" type="email" required></label>
<button type="submit">Create account</button></form>"""

LOGIN = """<form method="post" action="/login"><label>Email <input name="email" type="email" autocomplete="username"></label>
<label>Password <input name="password" type="password" autocomplete="current-password"></label>
<button type="submit">Log in</button></form>{msg}"""


class H(BaseHTTPRequestHandler):
    def send(self, body, status=200, ctype="text/html; charset=utf-8", headers=()):
        data = body if isinstance(body, bytes) else body.encode()
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        for k, v in headers:
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def page(self, title, body, css="", status=200, headers=()):
        self.send(PAGE.format(title=title, body=body, css=css), status, headers=headers)

    def logged_in(self):
        return "session=ok" in (self.headers.get("Cookie") or "")

    def do_GET(self):
        path = urllib.parse.urlsplit(self.path).path
        if path == "/health":
            self.send("ok", ctype="text/plain")
        elif path == "/logo.gif":
            self.send(GIF, ctype="image/gif")
        elif path == "/":
            self.page("Sample shop", HOME, HOME_CSS)
        elif path == "/signup":
            self.page("Sign up", SIGNUP)
        elif path == "/login":
            self.page("Log in", LOGIN.format(msg=""))
        elif path == "/account":
            if self.logged_in():
                self.page("Account", "<p>Hello, you are logged in.</p>")
            else:
                self.send("", 302, headers=[("Location", "/login")])
        else:
            self.page("Not found", "<p>No such page.</p>", status=404)

    def do_POST(self):
        path = urllib.parse.urlsplit(self.path).path
        form = urllib.parse.parse_qs(self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode())
        get = lambda k: (form.get(k) or [""])[0]
        if path == "/signup":
            # bug 4: no server-side validation, an empty or malformed email is accepted
            self.page("Welcome", f"<p>Account created for {urllib.parse.quote(get('email'))}.</p>")
        elif path == "/login":
            ok = get("email") == os.environ.get("TEST_EMAIL", "test@example.com") and get("password") == os.environ.get("TEST_PASSWORD", "secret")
            if ok:
                self.send("", 302, headers=[("Location", "/account"), ("Set-Cookie", "session=ok; Path=/; HttpOnly")])
            else:
                self.page("Log in", LOGIN.format(msg="<p role='alert'>Wrong email or password.</p>"), status=401)
        else:
            self.send("", 404)

    def log_message(self, *a):
        pass


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8123)
    a = ap.parse_args()
    ThreadingHTTPServer(("127.0.0.1", a.port), H).serve_forever()
