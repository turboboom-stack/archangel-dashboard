"""Daily checks that close alert tasks on their own once the fix is live, and the fix log.

Each check looks at the live site or the dashboard's own data. When one passes, its
RoadmapTask is marked done and a FixLog row records that it was done automatically.
"""

import logging
import re
from datetime import datetime

import requests

import roadmap_plan as plan

logger = logging.getLogger(__name__)

OLD_PROBATE_SLUGS = ["when-probate-is-not-needed", "when-probate-is-needed-california",
                     "when-probate-is-necessary-california", "when-probate-is-required-california"]


def _site_code():
    """The homepage HTML plus its app bundle, where the tracking code lives."""
    home = requests.get(plan.SITE + "/", timeout=20).text
    code = home
    for src in re.findall(r'<script[^>]+src="(/assets/[^"]+\.js)"', home):
        code += requests.get(plan.SITE + src, timeout=30).text
    return code


def _drafts_sent():
    from models import BlogDraft
    for c in plan.CAMPAIGNS:
        d = (BlogDraft.query.filter(BlogDraft.campaign_key == c["key"], BlogDraft.status != "failed")
             .order_by(BlogDraft.created_at.desc()).first())
        if not d or not (d.sent_for_review_at or d.status in ("approved", "published")):
            return False
    return True


def _checks():
    from models import CacheMetadata, LeadMagnetSignup
    code = {}

    def site():
        if "v" not in code:
            code["v"] = _site_code()
        return code["v"]

    return {
        "w0-send": (lambda: _drafts_sent(), "Every campaign's current blog draft has been sent or approved"),
        "w0-ads-tag": (lambda: "AW-672284031" in site(), "Google Ads tag AW-672284031 found on archangeltrust.com"),
        "w0-ga4": (lambda: "calendly_booked" in site(), "calendly_booked event found in the site code"),
        "w0-dedupe": (lambda: not any(f"slug:`{s}`" in site() for s in OLD_PROBATE_SLUGS),
                      "The duplicate probate posts are no longer on the site"),
        "w0-clio": (lambda: CacheMetadata.get("clio").status == "ok", "Clio is syncing again"),
        "w0-aspen": (lambda: LeadMagnetSignup.query.filter(LeadMagnetSignup.aspen_sent.is_(True),
                                                           LeadMagnetSignup.campaign_key.in_(list(plan.CAMPAIGN_KEYS))).first() is not None,
                     "A campaign lead reached Aspen with its campaign property"),
    }


def log(key, title, how, detail=None):
    from models import db, FixLog
    db.session.add(FixLog(key=key, title=title, how=how, detail=detail))


def run(app=None):
    """Check every open alert task; close the ones that pass. Returns the keys closed."""
    if app is not None:
        with app.app_context():
            return run()
    from models import db, RoadmapTask, CacheMetadata
    done = {t.task_key for t in RoadmapTask.query.filter_by(done=True).all()}
    titles = {k: t for k, t, _ in plan.WEEK0_TASKS}
    closed = []
    for key, (check, detail) in _checks().items():
        if key in done:
            continue
        try:
            ok = check()
        except Exception as e:
            logger.warning("Site check %s failed: %s", key, e)
            continue
        if ok:
            task = RoadmapTask.query.filter_by(task_key=key).first() or RoadmapTask(task_key=key)
            task.done, task.done_at = True, datetime.utcnow()
            db.session.add(task)
            log(key, titles[key], "auto", detail)
            closed.append(key)
    db.session.commit()
    CacheMetadata.get("site_checks").mark_ok()
    return closed


def backfill():
    """Week 0 tasks ticked before the log existed get a manual entry with their original date."""
    from models import db, RoadmapTask, FixLog
    titles = {k: t for k, t, _ in plan.WEEK0_TASKS}
    logged = {k for (k,) in db.session.query(FixLog.key).distinct()}
    for t in RoadmapTask.query.filter(RoadmapTask.done.is_(True), RoadmapTask.task_key.in_(list(titles))).all():
        if t.task_key not in logged:
            db.session.add(FixLog(key=t.task_key, title=titles[t.task_key], how="manual",
                                  detail="Checked off on the roadmap", done_at=t.done_at or datetime.utcnow()))
    db.session.commit()
