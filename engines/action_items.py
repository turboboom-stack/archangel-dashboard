"""Rule-based action items engine.

Each rule function returns an ActionItem dict (or list of dicts) or None.
The engine runs all rules over current cached data and persists results.
"""

import json
from datetime import datetime, date, timedelta
from models import db, ActionItem, GoogleAdsSnapshot, GoogleAdsCampaignDaily, GmbInsight, \
    GscQuery, WebflowPost, ClioBooking
import config
import connectors.competitor_reports_connector as cr_conn
import connectors.seo_db_connector as seo_conn
import connectors.clio_connector as clio_conn


SEVERITY_RANK = {"critical": 0, "warning": 1, "opportunity": 2}


def _item(severity, category, rule_id, message, cta_text=None, cta_url=None):
    return {
        "severity": severity,
        "category": category,
        "rule_id": rule_id,
        "message": message,
        "cta_text": cta_text or "",
        "cta_url": cta_url or "",
    }


def _month_start():
    return date.today().replace(day=1)


# ── Rules ─────────────────────────────────────────────────────────────────────

def rule_ads_high_cpa():
    snap = (
        db.session.query(GoogleAdsSnapshot)
        .order_by(GoogleAdsSnapshot.snapshot_date.desc())
        .first()
    )
    if snap and snap.cpa > 0 and snap.cpa > 150:
        return _item(
            "critical", "ads", "ADS_HIGH_CPA",
            f"Google Ads CPA is ${snap.cpa:.0f} — target is <$150. Pause poor keywords and review match types.",
            "View Paid Ads", "/performance"
        )


def rule_ads_no_data():
    # The Google Ads API sync replaced CSV uploads; only nag when it isn't bringing in fresh days.
    from models import CacheMetadata
    api = CacheMetadata.get("google_ads_api")
    if api.status == "ok" and api.last_refreshed and datetime.utcnow() - api.last_refreshed < timedelta(days=2):
        return None
    snap = (
        db.session.query(GoogleAdsSnapshot)
        .order_by(GoogleAdsSnapshot.snapshot_date.desc())
        .first()
    )
    if not snap:
        return _item(
            "warning", "ads", "ADS_NO_DATA",
            "No Google Ads data uploaded yet. Export the weekly performance report and upload it.",
            "Upload Report", "/performance"
        )
    days = (date.today() - snap.snapshot_date).days
    if days >= 10:
        return _item(
            "warning", "ads", "ADS_NO_DATA",
            f"Google Ads data is {days} days old. Upload a fresh weekly report.",
            "Upload Report", "/performance"
        )


def rule_booking_behind():
    today = date.today()
    if today.day < 15:
        return None
    month_name = today.strftime("%B").lower()
    target = config.MONTHLY_TARGETS.get(month_name, config.MONTHLY_TARGETS["default"])["bookings"]
    actual = db.session.query(ClioBooking).filter(ClioBooking.booking_date >= _month_start()).count()
    if actual < int(target * 0.6):
        return _item(
            "critical", "bookings", "BOOKING_BEHIND",
            f"Only {actual} bookings this month vs. {target} target. Review Ads spend and GMB conversion path.",
            "Log Booking", "/bookings"
        )


def rule_gmb_no_post_sd():
    row = (
        db.session.query(GmbInsight)
        .filter_by(location="SD")
        .order_by(GmbInsight.refreshed_at.desc())
        .first()
    )
    if not row:
        return None
    if row.last_post_date:
        days = (date.today() - row.last_post_date).days
        if days >= 7:
            return _item(
                "warning", "gmb", "GMB_NO_POST_SD",
                f"No GMB post for San Diego in {days} days. Post weekly to maintain local visibility.",
                "View GMB", "/gmb"
            )
    else:
        return _item(
            "warning", "gmb", "GMB_NO_POST_SD",
            "No GMB post date recorded for San Diego. Verify last post and set up weekly posting.",
            "View GMB", "/gmb"
        )


def rule_gmb_no_post_av():
    row = (
        db.session.query(GmbInsight)
        .filter_by(location="AV")
        .order_by(GmbInsight.refreshed_at.desc())
        .first()
    )
    if not row or not row.last_post_date:
        return None
    days = (date.today() - row.last_post_date).days
    if days >= 7:
        return _item(
            "warning", "gmb", "GMB_NO_POST_AV",
            f"No GMB post for Apple Valley in {days} days. Post weekly.",
            "View GMB", "/gmb"
        )


def rule_gmb_review_stale():
    rows = (
        db.session.query(GmbInsight)
        .filter_by(location="SD")
        .order_by(GmbInsight.refreshed_at.desc())
        .limit(2)
        .all()
    )
    if len(rows) < 2:
        return None
    latest, prior = rows[0], rows[1]
    days_apart = (latest.refreshed_at - prior.refreshed_at).days
    if days_apart >= 30 and latest.review_count == prior.review_count:
        return _item(
            "opportunity", "gmb", "GMB_REVIEW_STALE",
            f"SD review count ({latest.review_count}) unchanged in {days_apart}+ days. Send a review request to recent clients.",
            "View GMB", "/gmb"
        )


def rule_gsc_low_hanging():
    opportunities = (
        db.session.query(GscQuery)
        .filter(GscQuery.impressions > 100, GscQuery.position > 10)
        .order_by(GscQuery.impressions.desc())
        .limit(3)
        .all()
    )
    return [
        _item(
            "opportunity", "seo", "GSC_LOW_HANGING",
            f'"{q.query}" gets {q.impressions} impressions but ranks #{q.position:.0f}. '
            f'Optimize this page or write a dedicated post.',
            "View Opportunities", "/opportunities"
        )
        for q in opportunities
    ]


def rule_content_gap():
    try:
        with open(config.KEYWORDS_JSON_PATH) as f:
            archangel_kws = {k["keyword"].lower() for k in json.load(f)}
    except Exception:
        return None

    competitor_report = cr_conn.fetch()
    if not competitor_report.get("latest"):
        return None

    all_competitor_kws = competitor_report["latest"].get("keywords", [])
    gaps = [
        kw for kw in all_competitor_kws
        if (kw["keyword"].lower() not in archangel_kws
            and len(kw["keyword"].split()) >= 2
            and kw.get("businesses", 0) >= 2
            and kw.get("category") != "Other")
    ][:3]

    return [
        _item(
            "opportunity", "competitor", "CONTENT_GAP",
            f'{g["businesses"]} competitors use "{g["keyword"]}" ({g["category"]}) — no Archangel content. Add to pipeline.',
            "View Opportunities", "/opportunities"
        )
        for g in gaps
    ]


def rule_content_velocity():
    today = date.today()
    posts_this_month = (
        db.session.query(WebflowPost)
        .filter(WebflowPost.is_draft == False, WebflowPost.publish_date >= _month_start())
        .count()
    )
    target = config.MONTHLY_TARGETS.get(
        today.strftime("%B").lower(), config.MONTHLY_TARGETS["default"]
    )["posts"]
    if posts_this_month < 4:
        return _item(
            "warning", "content", "CONTENT_VELOCITY",
            f"Only {posts_this_month} blog posts published this month (target: {target}). Run the content engine.",
            "View Pipeline", "/content-pipeline"
        )


def rule_keyword_queue_low():
    try:
        with open(config.KEYWORDS_JSON_PATH) as f:
            keywords = json.load(f)
    except Exception:
        return None
    generated = [k for k in keywords if k.get("status") == "generated"]
    pending = [k for k in keywords if k.get("status") == "pending"]
    if not generated:
        return _item(
            "opportunity", "content", "KEYWORD_QUEUE_LOW",
            f"No posts in 'generated' state. Run the content engine on {len(pending)} pending keywords.",
            "View Pipeline", "/content-pipeline"
        )


def rule_ads_impression_share_lost_budget():
    if config.AD_STRATEGY_RULES["av_status"] != "focus":
        return None
    since = date.today() - timedelta(days=14)
    rows = (
        db.session.query(GoogleAdsCampaignDaily)
        .filter(GoogleAdsCampaignDaily.location == "AV", GoogleAdsCampaignDaily.date >= since,
                GoogleAdsCampaignDaily.search_budget_lost_is.isnot(None))
        .order_by(GoogleAdsCampaignDaily.date.desc())
        .all()
    )
    if not rows:
        return None
    avg_lost = sum(r.search_budget_lost_is for r in rows) / len(rows)
    if avg_lost >= 0.20:
        return _item(
            "opportunity", "ads", "ADS_IS_LOST_BUDGET_AV",
            f"Apple Valley is losing {avg_lost*100:.0f}% of impression share to budget limits "
            f"(14-day avg). There's headroom to spend more productively here.",
            "View Paid Ads", "/performance"
        )


def rule_attribution_coverage_low():
    from engines import attribution
    summary = attribution.summary(days=30)
    if summary["total_bookings"] < 5:
        return None  # not enough volume for the coverage % to be meaningful
    if summary["gclid_coverage_pct"] < 30:
        return _item(
            "warning", "ads", "ATTRIBUTION_COVERAGE_LOW",
            f"Only {summary['gclid_coverage_pct']:.0f}% of this month's bookings have a gclid "
            f"attached — CPA/ROAS is being computed on Google's self-reported conversions, not "
            f"actual leads. Check the Webflow/Calendly tracking snippet and /webhook/calendly.",
            "View Bookings", "/bookings"
        )


def rule_clio_token_expiring():
    status = clio_conn.token_status()
    if not status["exists"]:
        return _item(
            "critical", "clio", "CLIO_TOKEN_MISSING",
            "No Clio token found — Clio data (bookings, phones) will not sync. "
            "Run clio_auth_setup.py to authorize.",
        )
    if status["has_refresh_token"]:
        return None  # auto-refreshes; no action needed
    days_left = status["days_left"]
    if days_left is not None and days_left <= 5:
        urgency = "critical" if days_left <= 0 else "warning"
        when = "has expired" if days_left <= 0 else f"expires in {days_left:.0f} day(s)"
        return _item(
            urgency, "clio", "CLIO_TOKEN_EXPIRING",
            f"Clio token {when} and has no refresh_token — it will not auto-renew. "
            "Re-run clio_auth_setup.py locally, then update CLIO_TOKEN_JSON on Railway "
            "(and clear the old file on the Railway volume so it reseeds).",
        )


def rule_phone_leads_uncalled():
    """Speed to lead: guide leads who left a phone number and haven't been marked called."""
    from models import LeadMagnetSignup
    pending = (db.session.query(LeadMagnetSignup)
               .filter(LeadMagnetSignup.phone != "", LeadMagnetSignup.phone.isnot(None),
                       LeadMagnetSignup.called_at.is_(None),
                       LeadMagnetSignup.created_at >= datetime.utcnow() - timedelta(days=14))
               .order_by(LeadMagnetSignup.created_at.desc()).all())
    if not pending:
        return None
    newest = pending[0]
    who = newest.name or newest.email
    if len(pending) == 1:
        msg = f"{who} downloaded a guide and left a phone number. Call today and offer a consultation."
    else:
        msg = f"{len(pending)} guide leads left a phone number and haven't been called yet, newest {who}."
    return _item("critical", "leads", "phone_leads_uncalled", msg,
                 cta_text="See leads", cta_url=f"/roadmap#c-{newest.campaign_key}")


# ── Engine runner ─────────────────────────────────────────────────────────────

ALL_RULES = [
    rule_ads_high_cpa,
    rule_ads_no_data,
    rule_booking_behind,
    rule_gmb_no_post_sd,
    rule_gmb_no_post_av,
    rule_gmb_review_stale,
    rule_gsc_low_hanging,
    rule_content_gap,
    rule_content_velocity,
    rule_keyword_queue_low,
    rule_ads_impression_share_lost_budget,
    rule_attribution_coverage_low,
    rule_clio_token_expiring,
    rule_phone_leads_uncalled,
]


# Dismissing an alert hides it for this long, so it doesn't come back the next morning.
DISMISS_COOLDOWN = timedelta(days=7)
NEVER_SNOOZE = {"phone_leads_uncalled"}  # cleared by marking leads called instead


def run_all():
    snoozed = {r for (r,) in db.session.query(ActionItem.rule_id)
               .filter(ActionItem.is_dismissed == True,
                       ActionItem.dismissed_at >= datetime.utcnow() - DISMISS_COOLDOWN).distinct()}
    raw_items = []
    for rule_fn in ALL_RULES:
        try:
            result = rule_fn()
            if result is None:
                continue
            if isinstance(result, list):
                raw_items.extend(result)
            else:
                raw_items.append(result)
        except Exception:
            pass

    before = {i.rule_id: i.message for i in ActionItem.query.filter(
        ActionItem.is_dismissed == False, ActionItem.severity.in_(("critical", "warning"))).all()}
    db.session.execute(db.delete(ActionItem).where(ActionItem.is_dismissed == False))

    raw_items = [i for i in raw_items if i["rule_id"] in NEVER_SNOOZE or i["rule_id"] not in snoozed]
    still = {i["rule_id"] for i in raw_items} | snoozed
    from models import FixLog
    for rule_id, message in before.items():
        if rule_id not in still:  # the condition behind the alert is gone
            db.session.add(FixLog(key=rule_id, title=message, how="auto", detail="Cleared on the daily check"))
    for item_data in raw_items:
        db.session.add(ActionItem(**item_data))

    db.session.commit()
    return len(raw_items)


def get_all(dismissed=False):
    q = db.session.query(ActionItem)
    if not dismissed:
        q = q.filter_by(is_dismissed=False)
    items = q.order_by(ActionItem.generated_at.desc()).all()
    items.sort(key=lambda x: SEVERITY_RANK.get(x.severity, 9))
    return items
