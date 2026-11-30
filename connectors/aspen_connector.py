"""Forwards newly-created Clio contacts to Aspen's lead-ingest endpoint (Supabase edge function)."""

import json
import logging
import urllib.request
import urllib.error

import config

log = logging.getLogger(__name__)


def send_contact_created(email, first_name="", last_name="", properties=None, occurred_at=None, tags=None):
    """POST a contact_created event to Aspen. Best-effort — logs and returns on failure,
    never raises, so a down/misbehaving Aspen endpoint can't break the Clio sync."""
    if not email:
        log.warning("Aspen: skipping contact_created — no email")
        return False
    if not config.ASPEN_INGEST_URL or not config.ASPEN_ADVISOR_ID:
        return False

    payload = {"event_type": "contact_created", "email": email}
    if first_name:
        payload["first_name"] = first_name
    if last_name:
        payload["last_name"] = last_name
    if properties:
        payload["properties"] = properties
    if tags:
        payload["tags"] = tags
    if occurred_at:
        payload["occurred_at"] = occurred_at
    return _post(payload)


def send_tag_removed(email, tag):
    """POST a tag_removed event. Note: as of 2026-11-30 Aspen logs this on the contact
    timeline but does NOT actually remove the tag from the contact."""
    if not email or not tag or not config.ASPEN_INGEST_URL or not config.ASPEN_ADVISOR_ID:
        return False
    return _post({"event_type": "tag_removed", "email": email, "tag": tag, "tags": [tag]})


def send_status_change_exit(email):
    """POST a form_submitted event. Every status sequence has 'form submitted' as an exit
    condition, so this stops whatever sequence the contact is in before a new status tag
    enrolls them in the next one (Aspen has no tag-based exits)."""
    if not email or not config.ASPEN_INGEST_URL or not config.ASPEN_ADVISOR_ID:
        return False
    return _post({
        "event_type": "form_submitted",
        "email": email,
        "form_name": "Clio Status Change",
        "properties": {"form_name": "Clio Status Change", "form_id": "clio-status-change"},
    })


def _post(payload):
    email = payload.get("email")
    url = f"{config.ASPEN_INGEST_URL}?advisor_id={config.ASPEN_ADVISOR_ID}"
    headers = {"Content-Type": "application/json"}
    if config.ASPEN_API_KEY:
        headers["Authorization"] = f"Bearer {config.ASPEN_API_KEY}"

    req = urllib.request.Request(url, data=json.dumps(payload).encode(), headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            resp.read()
        log.info(f"Aspen: sent {payload['event_type']} for {email}")
        return True
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="replace")
        log.error(f"Aspen webhook failed ({e.code}): {body[:300]}")
    except Exception as e:
        log.error(f"Aspen webhook failed: {e}")
    return False
