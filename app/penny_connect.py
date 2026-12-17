# penny_connect.py - "Connect" for OpenRouter: you sign in in your browser and Penny gets a key of her own. No copying.
import base64
import hashlib
import http.server
import secrets
import time
import urllib.parse
import webbrowser

import httpx

SITE = "https://openrouter.ai"
WAIT_S = 300
LIMIT = "5"  # dollars the key may spend; you can change it on the page
PAGE = """<!doctype html><meta charset="utf-8"><title>Penny</title>
<body style="font:18px 'Segoe UI',sans-serif;background:#1b1e27;color:#fffdf8;display:grid;place-items:center;height:95vh;margin:0">
<div style="text-align:center"><h1 style="color:#ffc636">%s</h1><p>%s</p></div>"""


def ask_url(port, verifier, state):
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return f"{SITE}/auth?" + urllib.parse.urlencode({
        "callback_url": f"http://localhost:{port}/callback", "code_challenge": challenge, "code_challenge_method": "S256",
        "key_label": "Penny", "limit": LIMIT, "state": state})


def connect(open_page=webbrowser.open, stop=lambda: False, wait=WAIT_S):
    """(key, "") or ("", what went wrong). Blocks until you are done in the browser: run it on a thread."""
    verifier, state, got = secrets.token_urlsafe(48), secrets.token_urlsafe(24), {}

    class Answer(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            parts = urllib.parse.urlsplit(self.path)
            said = {k: v[0] for k, v in urllib.parse.parse_qs(parts.query).items()}
            if parts.path != "/callback":
                self.send_error(404)
                return
            if said.get("code") and not secrets.compare_digest(said.get("state", ""), state):
                self.send_error(400)  # not the page we opened
                return
            got["code"] = said.get("code", "")
            good = bool(got["code"])
            body = (PAGE % (("Connected!", "You can close this page and go back to Penny.") if good
                            else ("Not connected", "Go back to Penny and try again."))).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_):
            pass

    with http.server.HTTPServer(("127.0.0.1", 0), Answer) as server:  # only this PC can reach it
        server.timeout = 0.5
        if not open_page(ask_url(server.server_port, verifier, state)):
            return "", "Could not open your browser."
        until = time.monotonic() + wait
        while "code" not in got:
            if stop():
                return "", "Stopped."
            if time.monotonic() > until:
                return "", "It took too long. Click Connect to try again."
            server.handle_request()
    if not got["code"]:
        return "", "You did not allow it, so nothing was connected."
    try:
        r = httpx.post(f"{SITE}/api/v1/auth/keys", timeout=20,
                       json={"code": got["code"], "code_verifier": verifier, "code_challenge_method": "S256"})
        key = str(r.json().get("key") or "") if r.status_code == 200 else ""
    except (httpx.HTTPError, ValueError):
        return "", "Could not reach OpenRouter. Check your internet and try again."
    return (key, "") if key else ("", "OpenRouter did not give a key. Click Connect to try again.")
