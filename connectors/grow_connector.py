"""Clio Grow -> Aspen status sync.

Polls Grow matters updated since the last run and tags each matter's primary contact
in Aspen with the matter's current Grow status (e.g. "Pending Engagement").

Token: grow_token.json in DATA_DIR (seeded from GROW_TOKEN_JSON env var on Railway).
Grow refresh tokens rotate on every use, so only ONE place (Railway) should run this.
"""

import json
import logging
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

import config

log = logging.getLogger(__name__)

TOKEN_FILE = Path(config.DATA_DIR) / "grow_token.json"
STATE_FILE = Path(config.DATA_DIR) / "grow_sync_state.json"
TOKEN_URL = "https://auth.api.clio.com/oauth/token"
API_BASE = "https://api.clio.com/grow"
FIRST_RUN_LOOKBACK_DAYS = 7
EXIT_TO_TAG_DELAY_SECONDS = 120

_seed = os.environ.get("GROW_TOKEN_JSON")
if _seed and not TOKEN_FILE.exists():
    TOKEN_FILE.write_text(_seed)


def _load_token():
    if not TOKEN_FILE.exists():
        raise RuntimeError("grow_token.json missing — run grow_auth_setup.py")
    return json.loads(TOKEN_FILE.read_text())


def _refresh(token):
    data = urllib.parse.urlencode({
        "grant_type": "refresh_token",
        "refresh_token": token["refresh_token"],
        "client_id": token["client_id"],
        "client_secret": token["client_secret"],
    }).encode()
    req = urllib.request.Request(TOKEN_URL, data=data, method="POST",
                                 headers={"Content-Type": "application/x-www-form-urlencoded"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        new = json.loads(resp.read())
    new["client_id"], new["client_secret"] = token["client_id"], token["client_secret"]
    new.setdefault("refresh_token", token["refresh_token"])
    new["expires_at"] = (datetime.utcnow() + timedelta(seconds=int(new.get("expires_in", 86400)))).isoformat()
    TOKEN_FILE.write_text(json.dumps(new, indent=2))
    log.info("Grow: token refreshed")
    return new


def _access_token():
    token = _load_token()
    exp = token.get("expires_at")
    if not exp or datetime.fromisoformat(exp) < datetime.utcnow() + timedelta(minutes=5):
        token = _refresh(token)
    return token["access_token"]


def _get(url):
    for attempt in range(4):
        req = urllib.request.Request(url, headers={"Authorization": f"Bearer {_access_token()}"})
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.loads(resp.read())
        except urllib.error.HTTPError as e:
            if e.code == 429:
                time.sleep(2 ** attempt)
                continue
            if e.code == 401 and attempt == 0:
                _refresh(_load_token())
                continue
            raise
    raise RuntimeError("Grow: too many retries")


def _matters_updated_since(since_iso):
    url = f"{API_BASE}/matters?" + urllib.parse.urlencode({"updated_since": since_iso})
    while url:
        body = _get(url)
        yield from body.get("data", [])
        url = (body.get("meta") or {}).get("paging", {}).get("next")
        time.sleep(0.4)  # 3 req/s app-wide limit


def _load_state():
    if STATE_FILE.exists():
        return json.loads(STATE_FILE.read_text())
    return {"last_sync": None, "sent": {}}


def sync(app=None):
    """Tag Aspen contacts with their Grow matter status. Returns a summary dict."""
    from connectors import aspen_connector

    if not config.GROW_SYNC_ENABLED:
        log.info("Grow sync disabled (GROW_SYNC_ENABLED not set)")
        return {"disabled": True}

    state = _load_state()
    started = datetime.now(timezone.utc)
    if state["last_sync"]:
        since = datetime.fromisoformat(state["last_sync"]) - timedelta(hours=1)
    else:
        since = started - timedelta(days=FIRST_RUN_LOOKBACK_DAYS)

    # Collect status changes, one per email (latest-updated matter wins if an email
    # is shared across matters), so a contact never gets two status tags in one run.
    seen = no_email = 0
    changes = {}
    for m in _matters_updated_since(since.isoformat()):
        seen += 1
        status = m.get("status")
        email = ((m.get("primary_contact") or {}).get("primary_email") or "").strip().lower()
        key = str(m.get("id"))
        if not status or state["sent"].get(key) == status:
            continue
        if not email:
            no_email += 1
            continue
        if email not in changes or m.get("updated_at", "") > changes[email]["updated_at"]:
            changes[email] = {"key": key, "status": status, "updated_at": m.get("updated_at", ""),
                              "category": m.get("status_category")}

    # Phase 1: stop any current sequence. A contact whose exit event fails is NOT tagged.
    exited = {e for e in changes if aspen_connector.send_status_change_exit(e)}
    if exited:
        time.sleep(EXIT_TO_TAG_DELAY_SECONDS)

    # Phase 2: apply the new status tag (enrolls them in the matching sequence, if any).
    tagged = 0
    for email in exited:
        c = changes[email]
        prev = state["sent"].get(c["key"])
        ok = aspen_connector.send_contact_created(
            email,
            properties={"source": "Clio Grow", "clio_status": c["status"],
                        "clio_status_category": c["category"], "grow_matter_id": c["key"]},
            tags=[c["status"]],
        )
        if ok:
            if prev and prev != c["status"]:
                aspen_connector.send_tag_removed(email, prev)
            state["sent"][c["key"]] = c["status"]
            tagged += 1

    state["last_sync"] = started.isoformat()
    STATE_FILE.write_text(json.dumps(state))
    summary = {"matters_checked": seen, "status_changes": len(changes), "exited": len(exited),
               "tagged": tagged, "skipped_no_email": no_email}
    log.info("Grow sync: %s", summary)
    return summary
