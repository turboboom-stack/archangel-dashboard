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


def _matters_updated_since(since_iso=None):
    url = f"{API_BASE}/matters"
    if since_iso:
        url += "?" + urllib.parse.urlencode({"updated_since": since_iso})
    while url:
        body = _get(url)
        yield from body.get("data", [])
        url = (body.get("meta") or {}).get("paging", {}).get("next")
        time.sleep(0.4)  # 3 req/s app-wide limit


def _load_state():
    if STATE_FILE.exists():
        return json.loads(STATE_FILE.read_text())
    return {"last_sync": None, "sent": {}}


NOTIFY_EMAIL = "Turboboomproduction@gmail.com"


def _ts(value):
    if not value:
        return datetime.min.replace(tzinfo=timezone.utc)
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _notify_manual(flagged):
    """Email a list of contacts who returned to a status they had before. Aspen can't
    remove tags, so re-adding the old tag won't re-enroll them; they were already exited
    from their current sequence and need manual enrollment."""
    from connectors import gmail_connector
    rows = "".join(f"<li>{f['name'] or f['email']} ({f['email']}): {f['from']} → <b>{f['to']}</b></li>"
                   for f in flagged)
    text = "\n".join(f"- {f['name'] or f['email']} ({f['email']}): {f['from']} -> {f['to']}" for f in flagged)
    intro = ("These contacts moved back to a Clio status they had before. They were removed from "
             "their current Aspen sequence, but Aspen won't auto-enroll them again because the tag "
             "already exists. Enroll each one manually in the sequence for their new status.")
    try:
        gmail_connector.send(NOTIFY_EMAIL, f"Aspen: {len(flagged)} contact(s) need manual sequence enrollment",
                             f"<p>{intro}</p><ul>{rows}</ul>", f"{intro}\n\n{text}")
    except Exception as e:
        log.error("Grow sync: manual-enrollment notification failed: %s | %s", e, text)


def sync(app=None):
    """Tag Aspen contacts with their Grow matter status. Returns a summary dict."""
    from connectors import aspen_connector

    if not config.GROW_SYNC_ENABLED:
        log.info("Grow sync disabled (GROW_SYNC_ENABLED not set)")
        return {"disabled": True}

    state = _load_state()
    contacts = state.setdefault("contacts", {})  # email -> {"current", "history"}
    started = datetime.now(timezone.utc)
    first_run_at = state.setdefault("first_run_at", started.isoformat())
    # First run scans ALL matters so every pre-existing contact gets a baseline status
    # (no Aspen calls); later runs only look at recently updated matters.
    since = None
    if state["last_sync"]:
        since = (datetime.fromisoformat(state["last_sync"]) - timedelta(hours=1)).isoformat()

    # One entry per email (latest-updated matter wins if an email is shared).
    seen = no_email = 0
    latest = {}
    for m in _matters_updated_since(since):
        seen += 1
        email = ((m.get("primary_contact") or {}).get("primary_email") or "").strip().lower()
        if not m.get("status"):
            continue
        if not email:
            no_email += 1
            continue
        if email not in latest or m.get("updated_at", "") > latest[email].get("updated_at", ""):
            latest[email] = m

    baseline, to_tag, to_flag = [], [], []
    for email, m in latest.items():
        status = m["status"]
        rec = contacts.get(email)
        if rec is None and _ts(m.get("created_at")) < _ts(first_run_at):
            # Pre-existing contact: record as-is, never touch (may be in a manual sequence).
            contacts[email] = {"current": status, "history": [status]}
            baseline.append(email)
        elif rec and rec["current"] == status:
            continue
        elif rec and status in rec["history"]:
            to_flag.append(email)   # tag already on contact -> re-adding won't enroll
        else:
            to_tag.append(email)

    # Phase 1: stop the current sequence. If the exit fails, do nothing else for that contact.
    exited = {e for e in to_tag + to_flag if aspen_connector.send_status_change_exit(e)}
    if exited & set(to_tag):
        time.sleep(EXIT_TO_TAG_DELAY_SECONDS)

    # Phase 2: new status tag -> enrolls in that status's sequence (if one exists).
    tagged, flagged = 0, []
    for email in exited:
        m, status = latest[email], latest[email]["status"]
        rec = contacts.setdefault(email, {"current": None, "history": []})
        if email in to_tag:
            ok = aspen_connector.send_contact_created(
                email,
                properties={"source": "Clio Grow", "clio_status": status,
                            "clio_status_category": m.get("status_category"),
                            "grow_matter_id": str(m.get("id"))},
                tags=[status],
            )
            if not ok:
                continue
            if rec["current"]:
                aspen_connector.send_tag_removed(email, rec["current"])
            tagged += 1
        else:
            flagged.append({"email": email, "name": (m.get("primary_contact") or {}).get("full_name"),
                            "from": rec["current"], "to": status})
        rec["current"] = status
        if status not in rec["history"]:
            rec["history"].append(status)

    # If any exit failed, keep the old checkpoint so those contacts are retried next run.
    failed = set(to_tag + to_flag) - exited
    if not failed:
        state["last_sync"] = started.isoformat()
    STATE_FILE.write_text(json.dumps(state))
    if flagged:
        _notify_manual(flagged)
    summary = {"matters_checked": seen, "baseline_recorded": len(baseline), "tagged": tagged,
               "needs_manual_enrollment": len(flagged), "exit_failed_will_retry": len(failed),
               "skipped_no_email": no_email}
    log.info("Grow sync: %s", summary)
    return summary
