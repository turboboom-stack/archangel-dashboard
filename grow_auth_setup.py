#!/usr/bin/env python3
"""
Clio Grow OAuth Setup (Clio Platform private app)

Usage:
    cd /Users/jordan/Claude/Archangel/marketing-dashboard
    venv/bin/python grow_auth_setup.py

Needs GROW_CLIENT_ID and GROW_CLIENT_SECRET in .env (prompts if missing).
Saves grow_token.json. Access tokens last 24h; refresh tokens rotate on each use
and expire after 120 days unused.
"""

import http.server
import json
import threading
import urllib.parse
import urllib.request
import webbrowser
from datetime import datetime, timedelta
from pathlib import Path

SCRIPT_DIR   = Path(__file__).parent
TOKEN_FILE   = SCRIPT_DIR / "grow_token.json"
REDIRECT_URI = "http://127.0.0.1:8765/callback"
AUTH_URL     = "https://auth.api.clio.com/oauth/authorize"
TOKEN_URL    = "https://auth.api.clio.com/oauth/token"
SCOPE        = "grow_matter_read grow_contact_read grow_user_read"


def load_credentials():
    env_path = SCRIPT_DIR / ".env"
    env = {}
    if env_path.exists():
        for line in env_path.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip()
    cid, secret = env.get("GROW_CLIENT_ID", ""), env.get("GROW_CLIENT_SECRET", "")
    if not cid or not secret:
        cid = input("Paste Grow Client ID:     ").strip()
        secret = input("Paste Grow Client Secret: ").strip()
        with open(env_path, "a") as f:
            f.write(f"\nGROW_CLIENT_ID={cid}\nGROW_CLIENT_SECRET={secret}\n")
        print("Saved to .env\n")
    return cid, secret


def get_auth_code(client_id):
    result = {}
    params = urllib.parse.urlencode({
        "response_type": "code",
        "client_id": client_id,
        "redirect_uri": REDIRECT_URI,
        "scope": SCOPE,
    })

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            qs = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            ok = "code" in qs
            if ok:
                result["code"] = qs["code"][0]
            self.send_response(200 if ok else 400)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(b"<h2>Authorized! You can close this tab.</h2>" if ok
                             else f"<h2>Error: {qs}</h2>".encode())

        def log_message(self, *args):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 8765), Handler)
    t = threading.Thread(target=server.handle_request)
    t.start()
    print("Opening browser for Clio Grow authorization...")
    webbrowser.open(f"{AUTH_URL}?{params}")
    t.join(timeout=180)
    if not result.get("code"):
        raise RuntimeError("No authorization code received.")
    return result["code"]


def exchange_code(client_id, client_secret, code):
    data = urllib.parse.urlencode({
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": REDIRECT_URI,
        "client_id": client_id,
        "client_secret": client_secret,
    }).encode()
    req = urllib.request.Request(TOKEN_URL, data=data, method="POST",
                                 headers={"Content-Type": "application/x-www-form-urlencoded"})
    with urllib.request.urlopen(req) as resp:
        return json.loads(resp.read())


def main():
    client_id, client_secret = load_credentials()
    token = exchange_code(client_id, client_secret, get_auth_code(client_id))
    token["client_id"], token["client_secret"] = client_id, client_secret
    if token.get("expires_in"):
        token["expires_at"] = (datetime.utcnow() + timedelta(seconds=int(token["expires_in"]))).isoformat()
    TOKEN_FILE.write_text(json.dumps(token, indent=2))
    print(f"Token saved to {TOKEN_FILE} (refresh_token: {'yes' if token.get('refresh_token') else 'NO'})")

    req = urllib.request.Request("https://api.clio.com/grow/matters",
                                 headers={"Authorization": f"Bearer {token['access_token']}"})
    with urllib.request.urlopen(req) as resp:
        body = json.loads(resp.read())
    print(f"Verified — Grow matters endpoint returned {len(body.get('data', []))} records on first page.")


if __name__ == "__main__":
    main()
