"""Archangel Command Center — main Flask application."""

import calendar
import hashlib
import hmac
import json
import os
import re
from datetime import datetime, date, timedelta
from flask import Flask, render_template, request, jsonify, flash, redirect, url_for, abort
from models import db, CacheMetadata, ClioBooking, ActionItem, AdRecommendation
import config

app = Flask(__name__)
app.config["SQLALCHEMY_DATABASE_URI"] = f"sqlite:///{os.path.join(config.DATA_DIR, 'dashboard.db')}"
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["SECRET_KEY"] = config.SECRET_KEY
app.config["MAX_CONTENT_LENGTH"] = 16 * 1024 * 1024

db.init_app(app)

with app.app_context():
    db.create_all()
    # Add columns introduced after initial deploy (SQLite ALTER TABLE)
    from sqlalchemy import text
    with db.engine.connect() as _conn:
        _existing = {row[1] for row in _conn.execute(text("PRAGMA table_info(clio_bookings)"))}
        for _col, _typedef in [
            ("gclid",       "VARCHAR(256)"),
            ("email",       "VARCHAR(256)"),
            ("phone",       "VARCHAR(64)"),
            ("lsa_lead_id", "VARCHAR(128)"),
            ("lsa_charged", "BOOLEAN"),
        ]:
            if _col not in _existing:
                _conn.execute(text(f"ALTER TABLE clio_bookings ADD COLUMN {_col} {_typedef}"))

        _existing_cp = {row[1] for row in _conn.execute(text("PRAGMA table_info(campaign_packages)"))}
        for _col, _typedef in [
            ("landing_page_mode",   "VARCHAR(16) DEFAULT 'existing'"),
            ("landing_page_prompt", "TEXT"),
            ("current_step",        "INTEGER DEFAULT 0"),
            ("deployed_at",         "DATETIME"),
        ]:
            if _col not in _existing_cp:
                _conn.execute(text(f"ALTER TABLE campaign_packages ADD COLUMN {_col} {_typedef}"))

        _existing_ai = {row[1] for row in _conn.execute(text("PRAGMA table_info(action_items)"))}
        if _existing_ai and "dismissed_at" not in _existing_ai:
            _conn.execute(text("ALTER TABLE action_items ADD COLUMN dismissed_at DATETIME"))

        _existing_lm = {row[1] for row in _conn.execute(text("PRAGMA table_info(lead_magnet_signups)"))}
        if _existing_lm and "called_at" not in _existing_lm:
            _conn.execute(text("ALTER TABLE lead_magnet_signups ADD COLUMN called_at DATETIME"))

        _existing_ra = {row[1] for row in _conn.execute(text("PRAGMA table_info(roadmap_ads)"))}
        if _existing_ra and "campaign_resource" not in _existing_ra:
            _conn.execute(text("ALTER TABLE roadmap_ads ADD COLUMN campaign_resource VARCHAR(256)"))

        _existing_bd = {row[1] for row in _conn.execute(text("PRAGMA table_info(blog_drafts)"))}
        for _col, _typedef in [
            ("review_token",       "VARCHAR(64)"),
            ("sent_for_review_at", "DATETIME"),
            ("reminder_sent_at",   "DATETIME"),
            ("revision_of",        "INTEGER"),
        ]:
            if _col not in _existing_bd:
                _conn.execute(text(f"ALTER TABLE blog_drafts ADD COLUMN {_col} {_typedef}"))
        _conn.commit()

    # Every blog draft carries the not-legal-advice note at the end (added Dec 2026; idempotent).
    from models import BlogDraft as _BlogDraft
    from engines import blog_writer as _bw
    for _d in _BlogDraft.query.filter(_BlogDraft.body_html.isnot(None)).all():
        _new = _bw.with_disclaimer(_d.body_html)
        if _new != _d.body_html:
            _d.body_html = _new
        if (_d.error or "").startswith("Check these figures"):
            _odd = _bw.unverified_amounts(_d.body_html)
            _d.error = ("Check these figures before sending for approval: "
                        + ", ".join(f"${a:,}" for a in _odd)) if _odd else None
    db.session.commit()
    from engines import site_checks as _sc
    _sc.backfill()

# Start background scheduler and immediately kick off a full data refresh
from engines import cache_manager
cache_manager.start(app)
cache_manager.trigger_now(app)


# ── Helpers ───────────────────────────────────────────────────────────────────

def _month_start():
    return date.today().replace(day=1)


def _current_target():
    month = date.today().strftime("%B").lower()
    return config.MONTHLY_TARGETS.get(month, config.MONTHLY_TARGETS["default"])


# ── Routes ────────────────────────────────────────────────────────────────────

def _compute_wins(target, bookings_count, live_cpa, gmb_data, clio_data):
    wins = []
    if bookings_count >= target["bookings"] * 0.8:
        pct = round(bookings_count / target["bookings"] * 100)
        wins.append(f"Bookings are at {pct}% of this month's goal ({bookings_count} of {target['bookings']}).")
    if live_cpa is not None and live_cpa <= target["cpa_max"]:
        wins.append(f"Google Ads CPA is ${live_cpa:.0f}, under the ${target['cpa_max']} target.")
    sd_gmb = gmb_data.get("SD")
    if sd_gmb and sd_gmb.calls > 0:
        wins.append(f"San Diego Google Business Profile generated {sd_gmb.calls} calls in the last 28 days.")
    if clio_data and clio_data.get("status") == "ok" and clio_data.get("revenue_30d", 0) > 0:
        wins.append(f"${clio_data['revenue_30d']:,.0f} billed in the last 30 days.")
    return wins[:3]


@app.route("/")
def overview():
    from connectors import webflow_connector, gmb_connector, gsc_connector, google_ads_connector, \
        google_ads_api_connector, ga4_connector, clio_connector
    from engines import action_items as ai, briefing

    if not db.session.query(ActionItem).filter_by(is_dismissed=False).first():
        ai.run_all()

    wf_data = webflow_connector.get_cached(month_start=_month_start())
    gmb_data = gmb_connector.get_cached()
    gsc_data = gsc_connector.get_cached()
    ads_data = google_ads_connector.get_cached()
    ads_api_data = google_ads_api_connector.get_cached(days=14)
    ga4_data  = ga4_connector.get_cached()
    clio_data = clio_connector.get_cached()

    target = _current_target()
    bookings_count = (
        db.session.query(ClioBooking)
        .filter(ClioBooking.booking_date >= _month_start())
        .count()
    )

    latest_snap = ads_data["snapshots"][-1] if ads_data["snapshots"] else None

    # Prefer live campaign-level CPA once Ads API data exists; fall back to CSV snapshot.
    live_cpa = None
    if ads_api_data["campaigns"]:
        total_spend = sum(c["spend"] for c in ads_api_data["campaigns"])
        total_conv = sum(c["conversions"] for c in ads_api_data["campaigns"])
        if total_conv > 0:
            live_cpa = round(total_spend / total_conv, 2)

    sd_gmb = gmb_data.get("SD")
    all_items = ai.get_all()
    concerns = [i for i in all_items if i.severity in ("critical", "warning")][:3]
    opportunities = [i for i in all_items if i.severity == "opportunity"][:3]
    wins = _compute_wins(target, bookings_count, live_cpa, gmb_data, clio_data)
    briefing_text, briefing_error = briefing.get_or_generate(app)

    sources = {k: CacheMetadata.get(k) for k in
               ("webflow", "gmb", "gsc", "google_ads", "google_ads_api", "ga4", "clio")}

    today = date.today()
    days_in_month = calendar.monthrange(today.year, today.month)[1]
    pace_count = round(target["bookings"] * today.day / days_in_month)

    return render_template(
        "overview.html",
        target=target,
        bookings_count=bookings_count,
        posts_this_month=wf_data["published_this_month"],
        latest_snap=latest_snap,
        live_cpa=live_cpa,
        sd_gmb=sd_gmb,
        gsc_summary=gsc_data["summary"],
        ga4=ga4_data,
        clio=clio_data,
        wins=wins,
        concerns=concerns,
        opportunities=opportunities,
        briefing_text=briefing_text,
        briefing_error=briefing_error,
        sources=sources,
        today=today,
        days_in_month=days_in_month,
        pace_count=pace_count,
        month_name=today.strftime("%B"),
        is_stub=config.STUBS,
    )


@app.route("/consultant")
def consultant():
    from models import CampaignPackage
    packages = db.session.query(CampaignPackage).order_by(CampaignPackage.created_at.desc()).limit(10).all()
    return render_template("consultant.html", packages=packages)


@app.route("/consultant/<int:pkg_id>")
def consultant_review(pkg_id):
    from engines import campaign_builder
    from models import CampaignPackage
    pkg = db.session.get(CampaignPackage, pkg_id)
    if not pkg:
        return jsonify({"error": "Not found"}), 404
    steps = campaign_builder.get_steps(pkg)
    return render_template(
        "consultant_review.html", pkg=pkg, steps=steps, total_steps=len(steps),
        keyword_count=len(json.loads(pkg.keywords_json or "[]")),
        headline_count=len(json.loads(pkg.headlines_json or "[]")),
    )


@app.route("/api/consultant/generate", methods=["POST"])
def generate_campaign_package():
    from engines import campaign_builder
    data = request.get_json() or {}

    try:
        budget_monthly = float(data.get("budget_monthly", 0))
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": "Invalid budget"}), 400

    if budget_monthly <= 0:
        return jsonify({"ok": False, "error": "Budget must be greater than 0"}), 400
    if not data.get("goal"):
        return jsonify({"ok": False, "error": "Goal is required"}), 400
    if not data.get("location"):
        return jsonify({"ok": False, "error": "Location is required"}), 400

    if campaign_builder.is_running():
        return jsonify({"ok": False, "error": "Already generating a campaign — check back in a moment"}), 409

    started = campaign_builder.generate_background(
        app,
        goal=data.get("goal"),
        goal_freeform=data.get("goal_freeform", ""),
        budget_monthly=budget_monthly,
        location=data.get("location"),
        keyword_direction=data.get("keyword_direction", ""),
        landing_page_mode=data.get("landing_page_mode", "existing"),
        landing_page_preference=data.get("landing_page_preference", ""),
    )
    if not started:
        return jsonify({"ok": False, "error": "Already generating a campaign — check back in a moment"}), 409
    return jsonify({"ok": True, "status": "started"})


@app.route("/api/consultant/status")
def consultant_status():
    from engines import campaign_builder
    result = campaign_builder.get_last_result()
    return jsonify({"running": campaign_builder.is_running(), **result})


@app.route("/api/consultant/<int:pkg_id>/approve", methods=["POST"])
def approve_campaign_package(pkg_id):
    from models import CampaignPackage
    pkg = db.session.get(CampaignPackage, pkg_id)
    if not pkg:
        return jsonify({"error": "Not found"}), 404
    pkg.status = "approved"
    pkg.reviewed_at = datetime.utcnow()
    db.session.commit()
    return jsonify({"ok": True, "status": pkg.status})


@app.route("/api/consultant/<int:pkg_id>/reject", methods=["POST"])
def reject_campaign_package(pkg_id):
    from models import CampaignPackage
    pkg = db.session.get(CampaignPackage, pkg_id)
    if not pkg:
        return jsonify({"error": "Not found"}), 404
    pkg.status = "rejected"
    pkg.reviewed_at = datetime.utcnow()
    db.session.commit()
    return jsonify({"ok": True, "status": pkg.status})


@app.route("/api/consultant/<int:pkg_id>/advance-step", methods=["POST"])
def advance_campaign_step(pkg_id):
    from engines import campaign_builder
    from models import CampaignPackage
    pkg = db.session.get(CampaignPackage, pkg_id)
    if not pkg:
        return jsonify({"error": "Not found"}), 404
    if pkg.status != "approved":
        return jsonify({"ok": False, "error": "Campaign must be approved first"}), 400
    total_steps = len(campaign_builder.get_steps(pkg))
    if pkg.current_step >= total_steps:
        return jsonify({"ok": False, "error": "All steps already complete"}), 400
    pkg.current_step += 1
    db.session.commit()
    return jsonify({"ok": True, "current_step": pkg.current_step, "total_steps": total_steps})


@app.route("/api/consultant/<int:pkg_id>/deploy", methods=["POST"])
def deploy_campaign_package(pkg_id):
    from engines import campaign_builder
    from models import CampaignPackage
    pkg = db.session.get(CampaignPackage, pkg_id)
    if not pkg:
        return jsonify({"error": "Not found"}), 404
    total_steps = len(campaign_builder.get_steps(pkg))
    if pkg.current_step < total_steps:
        return jsonify({"ok": False, "error": "Finish all the setup steps first"}), 400
    pkg.deployed_at = datetime.utcnow()
    db.session.commit()
    return jsonify({"ok": True, "deployed_at": pkg.deployed_at.isoformat()})


@app.route("/api/briefing/generate", methods=["POST"])
def generate_briefing():
    from engines import briefing
    text, error = briefing.generate(app)
    if error and not text:
        return jsonify({"ok": False, "error": error}), 500
    return jsonify({"ok": True, "text": text})


@app.route("/paid-ads")
def paid_ads():
    return redirect(url_for("performance"))


@app.route("/performance")
def performance():
    from connectors import google_ads_connector, google_ads_api_connector, gmb_connector
    from engines import attribution
    data = google_ads_connector.get_cached()
    ads_api_data = google_ads_api_connector.get_cached(days=14)
    gmb_data = gmb_connector.get_cached()
    meta = CacheMetadata.get("google_ads")
    api_meta = CacheMetadata.get("google_ads_api")

    pending     = db.session.query(AdRecommendation).filter_by(status="pending").order_by(AdRecommendation.created_at.desc()).all()
    awaiting    = db.session.query(AdRecommendation).filter_by(status="approved").order_by(AdRecommendation.reviewed_at.desc()).all()
    implemented = db.session.query(AdRecommendation).filter_by(status="implemented").order_by(AdRecommendation.implemented_at.desc()).all()

    return render_template(
        "performance.html", **data, meta=meta, api_meta=api_meta,
        campaigns=ads_api_data["campaigns"],
        wasted_search_terms=ads_api_data["wasted_search_terms"],
        attribution=attribution.summary(days=30),
        sd_gmb=gmb_data.get("SD"), av_gmb=gmb_data.get("AV"),
        pending=pending, awaiting=awaiting, implemented=implemented,
        today=date.today(),
    )


@app.route("/gmb")
def gmb():
    from connectors import gmb_connector
    data = gmb_connector.get_cached()
    meta = CacheMetadata.get("gmb")
    return render_template("gmb.html", sd=data.get("SD"), av=data.get("AV"),
                           meta=meta, is_stub=config.STUBS["gmb"], today=date.today())


@app.route("/seo")
def seo():
    return redirect(url_for("opportunities"))


@app.route("/competitor-intel")
def competitor_intel():
    return redirect(url_for("opportunities"))


@app.route("/opportunities")
def opportunities():
    from connectors import gsc_connector, webflow_connector, seo_db_connector, \
        competitor_reports_connector, keywords_connector
    from models import OpportunityIdea

    gsc_data = gsc_connector.get_cached()
    wf_data = webflow_connector.get_cached()
    seo_data = seo_db_connector.fetch()
    report_data = competitor_reports_connector.fetch()
    kw_data = keywords_connector.fetch()
    ideas = db.session.query(OpportunityIdea).order_by(OpportunityIdea.category).all()

    return render_template(
        "opportunities.html",
        queries=gsc_data["queries"],
        summary=gsc_data["summary"],
        blog_count=wf_data["published_count"],
        is_stub=config.STUBS["gsc"],
        seo_data=seo_data,
        report_data=report_data,
        kw_data=kw_data,
        ideas=ideas,
    )


@app.route("/api/opportunities/generate", methods=["POST"])
def generate_opportunities():
    from engines import opportunity_finder
    if opportunity_finder.is_running():
        return jsonify({"ok": False, "error": "Already generating — check back in a moment"}), 409
    started = opportunity_finder.generate_background(app)
    if not started:
        return jsonify({"ok": False, "error": "Already generating — check back in a moment"}), 409
    return jsonify({"ok": True, "status": "started"})


@app.route("/api/opportunities/status")
def opportunities_status():
    from engines import opportunity_finder
    return jsonify({"running": opportunity_finder.is_running(), "error": opportunity_finder.get_last_error()})


@app.route("/content-pipeline")
def content_pipeline():
    from connectors import webflow_connector
    wf_data = webflow_connector.get_cached(month_start=_month_start())
    meta = CacheMetadata.get("webflow")
    return render_template("content_pipeline.html",
                           published=wf_data["published"],
                           drafts=wf_data["drafts"],
                           meta=meta)


@app.route("/bookings")
def bookings():
    all_bookings = (
        db.session.query(ClioBooking)
        .order_by(ClioBooking.booking_date.desc())
        .all()
    )
    target = _current_target()
    count = (
        db.session.query(ClioBooking)
        .filter(ClioBooking.booking_date >= _month_start())
        .count()
    )
    from connectors import clio_connector
    clio_data = clio_connector.get_cached()
    return render_template("bookings.html", bookings=all_bookings,
                           count=count, target=target, today=date.today().isoformat(),
                           clio=clio_data)


@app.route("/guide")
def guide():
    return render_template("guide.html")


@app.route("/ad-strategy")
def ad_strategy():
    return redirect(url_for("performance"))


def _latest_reviews(draft_id):
    from models import BlogReview
    latest = {}
    for r in BlogReview.query.filter_by(draft_id=draft_id).order_by(BlogReview.created_at).all():
        latest[r.reviewer] = r
    return latest


def _refresh_review_status(draft):
    """Victoria's latest decision sets the status; Chris's notes are advisory."""
    import roadmap_plan as plan
    approver = _latest_reviews(draft.id).get(plan.APPROVER)
    draft.status = approver.decision if approver else "in_review"
    draft.updated_at = datetime.utcnow()


def _lead_to_booking(key):
    """Unique guide leads for a campaign, how many later booked (matched by email, any
    source), the rate and the median days from download to booking, plus phone leads."""
    from models import LeadMagnetSignup
    from statistics import median
    from zoneinfo import ZoneInfo
    from datetime import timezone
    signups = LeadMagnetSignup.query.filter_by(campaign_key=key).order_by(LeadMagnetSignup.created_at).all()
    first_by_email = {}
    for s in signups:
        if s.email:
            first_by_email.setdefault(s.email.strip().lower(), s)
    booked_days = []
    if first_by_email:
        rows = (db.session.query(db.func.lower(ClioBooking.email), db.func.min(ClioBooking.booking_date))
                .filter(db.func.lower(ClioBooking.email).in_(list(first_by_email)))
                .group_by(db.func.lower(ClioBooking.email)).all())
        pacific = ZoneInfo("America/Los_Angeles")
        for em, booked in rows:
            # signups are stored in UTC; booking dates are local calendar dates
            signed_up = first_by_email[em].created_at.replace(tzinfo=timezone.utc).astimezone(pacific).date()
            if booked and booked >= signed_up:
                booked_days.append((booked - signed_up).days)
    unique = len(first_by_email)
    phone_leads = [s for s in reversed(signups) if s.phone][:10]
    return {
        "unique_leads": unique,
        "booked_leads": len(booked_days),
        "lead_booking": len(booked_days) / unique if unique else None,
        "days_to_book": median(booked_days) if booked_days else None,
        "phone_leads": phone_leads,
    }


@app.route("/roadmap")
def roadmap():
    import roadmap_plan as plan
    from models import RoadmapTask, RoadmapMetric, LeadMagnetSignup, BlogDraft
    from engines import aspen_prompts

    done = {t.task_key for t in RoadmapTask.query.filter_by(done=True).all()}
    signups = dict(db.session.query(LeadMagnetSignup.campaign_key, db.func.count())
                   .group_by(LeadMagnetSignup.campaign_key).all())
    bookings = dict(db.session.query(ClioBooking.campaign, db.func.count())
                    .filter(ClioBooking.campaign.in_(list(plan.CAMPAIGN_KEYS)))
                    .group_by(ClioBooking.campaign).all())
    today = date.today()

    campaigns = []
    for c in plan.CAMPAIGNS:
        drafts = BlogDraft.query.filter_by(campaign_key=c["key"]).order_by(BlogDraft.created_at.desc()).all()
        current = next((d for d in drafts if d.status != "failed"), None)
        master = next((d for d in drafts if d.status in ("approved", "published")), None)
        if master:
            done.add(f"{c['key']}-approved")
        if current and current.sent_for_review_at:
            done.add(f"{c['key']}-send")
        tasks = plan.campaign_tasks(c["key"])
        metrics = RoadmapMetric.query.filter_by(campaign_key=c["key"]).order_by(RoadmapMetric.week_start).all()
        tot = {"impressions": sum(m.impressions or 0 for m in metrics), "clicks": sum(m.clicks or 0 for m in metrics),
               "cost": sum(m.cost or 0 for m in metrics), "lp_visits": sum(m.lp_visits or 0 for m in metrics)}
        tot["leads"] = signups.get(c["key"], 0)
        tot["bookings"] = bookings.get(c["key"], 0)
        tot.update(_lead_to_booking(c["key"]))
        tot["ctr"] = tot["clicks"] / tot["impressions"] if tot["impressions"] else None
        tot["lp_cvr"] = tot["leads"] / tot["lp_visits"] if tot["lp_visits"] else None
        tot["cpl"] = tot["cost"] / tot["leads"] if tot["leads"] else None
        due = date.fromisoformat(c["approval_due"])
        campaigns.append({
            **c, "tasks": tasks, "done_count": sum(k in done for k, _, _ in tasks),
            "metrics": metrics, "totals": tot, "drafts": drafts, "current": current, "master": master,
            "reviews": _latest_reviews(current.id) if current else {},
            "overdue": not master and today > due, "days_to_due": (due - today).days,
            "prompts": {
                "lp": aspen_prompts.landing_page(c, master),
                "email": aspen_prompts.email_sequence(c, master),
                "pdf": aspen_prompts.lead_magnet_pdf(c, master),
                "materials": aspen_prompts.supporting_materials(c, master),
                "publish": aspen_prompts.publish_blog(c, master) if master else None,
            },
        })

    from models import FixLog, LaunchBrief
    from engines import action_items as ai
    open_tasks = [t for t in plan.WEEK0_TASKS if t[0] not in done]
    open_items = [i for i in ai.get_all() if i.severity in ("critical", "warning")]
    fix_log = FixLog.query.order_by(FixLog.done_at.desc()).limit(100).all()
    awaiting = [c for c in campaigns if c["current"] and c["current"].status == "in_review" and c["current"].review_token]
    last_ping = max((c["current"].reminder_sent_at for c in awaiting if c["current"].reminder_sent_at), default=None)
    briefs = {b.campaign_key: b for b in LaunchBrief.query.order_by(LaunchBrief.created_at).all()}
    total_tasks = len(plan.all_task_keys())
    return render_template("roadmap.html", plan=plan, campaigns=campaigns, done=done,
                           evergreen_prompt=aspen_prompts.evergreen_sequence(),
                           open_tasks=open_tasks, open_items=open_items, fix_log=fix_log,
                           checked=CacheMetadata.get("site_checks").last_refreshed,
                           awaiting=awaiting, last_ping=last_ping, briefs=briefs,
                           total_done=len(done & set(plan.all_task_keys())),
                           total_tasks=total_tasks, today=today)


@app.route("/api/alerts/recheck", methods=["POST"])
def recheck_alerts():
    from engines import site_checks, action_items as ai
    ai.run_all()
    return jsonify({"ok": True, "closed": site_checks.run()})


# ── Focus mode ────────────────────────────────────────────────────────────────

def _campaign_or_404(key):
    import roadmap_plan as plan
    return next((c for c in plan.CAMPAIGNS if c["key"] == key), None) or abort(404)


def _ads_context(c):
    from models import RoadmapAds, GoogleAdsCampaignDaily
    from engines import ads_publisher
    s = ads_publisher.spec(c)
    src = CacheMetadata.get("google_ads_api")
    rec = RoadmapAds.query.filter_by(campaign_key=c["key"]).first()
    legacy = rec if rec and rec.ad_group_resource and not rec.campaign_resource else None
    legacy_parent = None
    if legacy and legacy.parent_campaign_id:
        row = GoogleAdsCampaignDaily.query.filter_by(campaign_id=legacy.parent_campaign_id).first()
        legacy_parent = row.campaign_name if row else legacy.parent_campaign_id
    return {"spec": s, "problems": ads_publisher.problems(s),
            "api_ready": bool(config.ADS_API_ENABLED and src.status == "ok"),
            "api_error": (src.error_msg or "")[:160] if src.status == "error" else "",
            "record": None if legacy else rec, "legacy": legacy, "legacy_parent": legacy_parent}


@app.route("/focus/campaign/<key>")
def focus_campaign(key):
    from models import RoadmapTask, BlogDraft, LeadMagnetSignup
    from engines import aspen_prompts, focus
    c = _campaign_or_404(key)
    done = {t.task_key for t in RoadmapTask.query.filter_by(done=True).all()}
    drafts = BlogDraft.query.filter_by(campaign_key=key).order_by(BlogDraft.created_at.desc()).all()
    current = next((d for d in drafts if d.status != "failed"), None)
    master = next((d for d in drafts if d.status in ("approved", "published")), None)
    prompts = {"lp": aspen_prompts.landing_page(c, master), "email": aspen_prompts.email_sequence(c, master),
               "pdf": aspen_prompts.lead_magnet_pdf(c, master), "materials": aspen_prompts.supporting_materials(c, master),
               "publish": aspen_prompts.publish_blog(c, master) if master else None}
    launch = RoadmapTask.query.filter_by(task_key=f"{key}-launch", done=True).first()
    qa_lead = (LeadMagnetSignup.query.filter_by(campaign_key=key)
               .order_by(LeadMagnetSignup.created_at.desc()).first())
    steps = focus.campaign_steps(c, done, current, master, prompts, _ads_context(c),
                                 launch.done_at if launch else None, qa_lead)
    start = next((i for i, s in enumerate(steps) if not s["done"]), len(steps) - 1)
    import roadmap_plan as plan
    return render_template("focus.html", mode="campaign", title=c["name"], subtitle=c["dates"],
                           steps=steps, start=start, campaign=c, plan=plan, exit_url=f"/roadmap#c-{key}")


@app.route("/focus/alerts")
def focus_alerts():
    import roadmap_plan as plan
    from models import RoadmapTask
    from engines import focus, action_items as ai
    done = {t.task_key for t in RoadmapTask.query.filter_by(done=True).all()}
    sources = {k: CacheMetadata.get(k) for k in
               ("google_ads_api", "clio", "ga4", "gsc", "gmb", "webflow")}
    items = [i for i in ai.get_all() if i.severity in ("critical", "warning")]
    rank = {"critical": 0, "warning": 1}
    alerts = sorted([focus.alert_step(i) for i in items], key=lambda s: rank.get(s["severity"], 2))
    steps = focus.source_error_steps(sources) + focus.week0_steps(done) + alerts
    want = request.args.get("item", type=int)
    start = next((n for n, s in enumerate(steps) if want and s.get("item_id") == want), 0)
    from models import LeadMagnetSignup
    uncalled = (LeadMagnetSignup.query.filter(LeadMagnetSignup.phone != "", LeadMagnetSignup.called_at.is_(None),
                                              LeadMagnetSignup.created_at >= datetime.utcnow() - timedelta(days=14))
                .order_by(LeadMagnetSignup.created_at.desc()).all())
    return render_template("focus.html", mode="alerts", title="Fix what's urgent",
                           subtitle=f"{len(steps)} item{'s' if len(steps) != 1 else ''}",
                           steps=steps, start=start, uncalled=uncalled, plan=plan, exit_url="/")


@app.route("/api/focus/ads/<key>/editor.csv")
def focus_ads_editor_csv(key):
    from engines import ads_publisher
    c = _campaign_or_404(key)
    body = ads_publisher.editor_csv(c)
    return app.response_class(body, mimetype="text/csv", headers={
        "Content-Disposition": f'attachment; filename="{key}-google-ads-editor.csv"'})


@app.route("/api/focus/ads/<key>/<action>", methods=["POST"])
def focus_ads_action(key, action):
    from models import RoadmapAds
    from engines import ads_publisher
    c = _campaign_or_404(key)
    record = RoadmapAds.query.filter_by(campaign_key=key).first()
    if action == "dry-run":
        return jsonify(ads_publisher.dry_run(c))
    if action == "create":
        if record and record.campaign_resource:
            return jsonify({"ok": False, "error": "This campaign was already created."}), 409
        result = ads_publisher.create(c)
        if result["ok"]:
            # A pre-Dec 9 row (ad group inside an existing campaign) is replaced by the new campaign.
            record = record or RoadmapAds(campaign_key=key)
            record.parent_campaign_id = None
            record.campaign_resource = result.get("campaign")
            record.ad_group_resource = result.get("ad_group")
            record.created_at = datetime.utcnow()
            record.enabled_at = None
            db.session.add(record)
            db.session.commit()
        return jsonify(result)
    if action == "enable":
        if not (record and record.campaign_resource):
            return jsonify({"ok": False, "error": "Create the campaign first."}), 409
        result = ads_publisher.enable(record.campaign_resource, record.ad_group_resource)
        if result["ok"]:
            record.enabled_at = datetime.utcnow()
            db.session.commit()
        return jsonify(result)
    abort(404)


@app.route("/api/focus/qa/<key>")
def focus_qa_check(key):
    from models import LeadMagnetSignup
    _campaign_or_404(key)
    lead = (LeadMagnetSignup.query.filter(LeadMagnetSignup.campaign_key == key,
                                          LeadMagnetSignup.created_at >= datetime.utcnow() - timedelta(hours=2))
            .order_by(LeadMagnetSignup.created_at.desc()).first())
    if not lead:
        return jsonify({"found": False})
    return jsonify({"found": True, "email": lead.email, "aspen_sent": bool(lead.aspen_sent)})


@app.route("/api/roadmap/task/<task_key>", methods=["POST"])
def toggle_roadmap_task(task_key):
    import roadmap_plan as plan
    from models import RoadmapTask
    from models import FixLog
    auto = {f"{c['key']}-{t}" for c in plan.CAMPAIGNS for t in ("approved", "send")}
    if task_key not in plan.all_task_keys() or task_key in auto:
        return jsonify({"error": "unknown task"}), 404
    task = RoadmapTask.query.filter_by(task_key=task_key).first() or RoadmapTask(task_key=task_key)
    was_done = bool(task.done)
    task.done = bool((request.get_json(silent=True) or {}).get("done"))
    task.done_at = datetime.utcnow() if task.done else None
    db.session.add(task)
    alert_titles = {k: t for k, t, _ in plan.WEEK0_TASKS}
    if task_key in alert_titles and task.done and not was_done:
        db.session.add(FixLog(key=task_key, title=alert_titles[task_key], how="manual", detail="Checked off by Jordan"))
    elif task_key in alert_titles and was_done and not task.done:
        last = FixLog.query.filter_by(key=task_key).order_by(FixLog.done_at.desc()).first()
        if last:
            db.session.delete(last)
    db.session.commit()
    return jsonify({"ok": True, "done": task.done})


@app.route("/api/roadmap/blog/<campaign_key>/generate", methods=["POST"])
def generate_blog_draft(campaign_key):
    import roadmap_plan as plan
    from models import BlogDraft
    from engines import blog_writer
    if campaign_key not in plan.CAMPAIGN_KEYS:
        return jsonify({"error": "unknown campaign"}), 404
    if BlogDraft.query.filter_by(campaign_key=campaign_key, status="generating").first():
        return jsonify({"error": "a draft is already being written"}), 409
    draft = blog_writer.start(app, campaign_key)
    return jsonify({"ok": True, "id": draft.id})


@app.route("/api/roadmap/blog/generate-all", methods=["POST"])
def generate_all_blog_drafts():
    """Write a draft for every campaign that doesn't have a usable one yet."""
    import roadmap_plan as plan
    from models import BlogDraft
    from engines import blog_writer
    started = []
    for c in plan.CAMPAIGNS:
        if not BlogDraft.query.filter(BlogDraft.campaign_key == c["key"], BlogDraft.status != "failed").first():
            started.append(blog_writer.start(app, c["key"]).id)
    return jsonify({"ok": True, "started": started})


def _email_for_review(drafts):
    """Give each draft a review link, email Victoria and Chris, and mark them sent only if the email went out."""
    import secrets
    from engines import review_mailer
    for d in drafts:
        d.review_token = d.review_token or secrets.token_urlsafe(24)
    try:
        review_mailer.send_request(drafts)
    except Exception as e:
        db.session.rollback()
        return jsonify({"error": f"Email failed, nothing was sent: {e}"}), 502
    for d in drafts:
        d.sent_for_review_at = datetime.utcnow()
        d.reminder_sent_at = None
        d.status = "in_review"
    db.session.commit()
    return jsonify({"ok": True, "sent": [d.id for d in drafts]})


@app.route("/api/roadmap/blog/<int:draft_id>/send", methods=["POST"])
def send_blog_for_review(draft_id):
    from models import BlogDraft
    draft = db.session.get(BlogDraft, draft_id) or abort(404)
    if draft.status not in ("draft", "in_review"):
        return jsonify({"error": f"draft is {draft.status}"}), 409
    if draft.error and not (request.get_json(silent=True) or {}).get("force"):
        return jsonify({"error": "Resolve the flagged figures first: " + draft.error}), 409
    return _email_for_review([draft])


@app.route("/api/roadmap/blog/send-all", methods=["POST"])
def send_all_blogs_for_review():
    """One email to Victoria and Chris with every unsent current draft."""
    import roadmap_plan as plan
    from models import BlogDraft
    drafts, missing, flagged = [], [], []
    for c in plan.CAMPAIGNS:
        current = BlogDraft.query.filter(BlogDraft.campaign_key == c["key"], BlogDraft.status != "failed") \
            .order_by(BlogDraft.created_at.desc()).first()
        if not current or current.status == "generating":
            missing.append(c["name"])
        elif current.status == "draft":
            drafts.append(current)
            if current.error:
                flagged.append(f"{c['name']}: {current.error}")
    if missing:
        return jsonify({"error": "These campaigns don't have a finished draft yet: " + ", ".join(missing)}), 409
    if not drafts:
        return jsonify({"error": "Every draft has already been sent."}), 409
    if flagged and not (request.get_json(silent=True) or {}).get("force"):
        return jsonify({"error": "Some drafts have flagged figures:\n" + "\n".join(flagged)}), 409
    return _email_for_review(drafts)


@app.route("/api/roadmap/blog/nudge", methods=["POST"])
def nudge_blog_approvals():
    """Email Victoria and Chris a reminder listing every post that was sent and still has no decision."""
    import roadmap_plan as plan
    from models import BlogDraft
    from engines import review_mailer
    pending = []
    for c in plan.CAMPAIGNS:
        current = BlogDraft.query.filter(BlogDraft.campaign_key == c["key"], BlogDraft.status != "failed") \
            .order_by(BlogDraft.created_at.desc()).first()
        if current and current.status == "in_review" and current.review_token:
            pending.append(current)
    if not pending:
        return jsonify({"error": "No posts are waiting on Victoria right now."}), 409
    note = ((request.get_json(silent=True) or {}).get("note") or "").strip()
    try:
        review_mailer.send_nudge(pending, note)
    except Exception as e:
        return jsonify({"error": f"Email failed, nothing was sent: {e}"}), 502
    for d in pending:
        d.reminder_sent_at = datetime.utcnow()
    db.session.commit()
    return jsonify({"ok": True, "sent": len(pending)})


@app.route("/api/roadmap/blog/<int:draft_id>/revise", methods=["POST"])
def revise_blog_draft(draft_id):
    from models import BlogDraft
    from engines import blog_writer
    draft = db.session.get(BlogDraft, draft_id) or abort(404)
    if BlogDraft.query.filter_by(campaign_key=draft.campaign_key, status="generating").first():
        return jsonify({"error": "a draft is already being written"}), 409
    new = blog_writer.start(app, draft.campaign_key, revise_from=draft)
    return jsonify({"ok": True, "id": new.id})


@app.route("/api/roadmap/blog/<int:draft_id>/record-approval", methods=["POST"])
def record_blog_approval(draft_id):
    """Jordan logs an owner's approval that was given outside the dashboard (email, phone, in person).
    Saved like a review-page decision, marked as recorded by Jordan. Sends no email."""
    import roadmap_plan as plan
    from models import BlogDraft, BlogReview
    draft = db.session.get(BlogDraft, draft_id) or abort(404)
    if draft.status not in ("in_review", "changes_requested", "approved"):
        return jsonify({"error": f"a {draft.status} draft can't take an approval"}), 409
    data = request.get_json(silent=True) or {}
    reviewer = data.get("reviewer")
    if reviewer not in plan.REVIEWERS:
        return jsonify({"error": "unknown reviewer"}), 400
    how = (data.get("note") or "").strip()
    note = "Recorded by Jordan (approved outside the dashboard)" + (f": {how}" if how else "")
    db.session.add(BlogReview(draft_id=draft.id, reviewer=reviewer, decision="approved", note=note))
    db.session.flush()
    _refresh_review_status(draft)
    db.session.commit()
    return jsonify({"ok": True, "status": draft.status})


@app.route("/api/roadmap/blog/<int:draft_id>/approve", methods=["POST"])
def approve_blog_manually(draft_id):
    """Jordan approves a draft directly, whether or not it was ever emailed to the owners.
    Saved as the approver's decision, marked manual. Sends no email."""
    import roadmap_plan as plan
    from models import BlogDraft, BlogReview
    draft = db.session.get(BlogDraft, draft_id) or abort(404)
    if draft.status not in ("draft", "in_review", "changes_requested"):
        return jsonify({"error": f"a {draft.status} draft can't be approved"}), 409
    if draft.body_html is None or not draft.body_html.strip():
        return jsonify({"error": "this draft has no text yet"}), 409
    how = ((request.get_json(silent=True) or {}).get("note") or "").strip()
    note = "Approved manually in the dashboard by Jordan" + (f": {how}" if how else "")
    db.session.add(BlogReview(draft_id=draft.id, reviewer=plan.APPROVER, decision="approved", note=note))
    db.session.flush()
    _refresh_review_status(draft)
    db.session.commit()
    return jsonify({"ok": True, "status": draft.status})


@app.route("/api/roadmap/blog/<int:draft_id>/unapprove", methods=["POST"])
def unapprove_blog(draft_id):
    """Undo an approval given by mistake: removes the approver's approvals so the draft goes back
    to 'Not sent yet' (or 'With Victoria' if it was already emailed). Sends no email."""
    import roadmap_plan as plan
    from models import BlogDraft, BlogReview
    draft = db.session.get(BlogDraft, draft_id) or abort(404)
    if draft.status != "approved":
        return jsonify({"error": f"a {draft.status} draft isn't approved"}), 409
    BlogReview.query.filter_by(draft_id=draft.id, reviewer=plan.APPROVER, decision="approved").delete()
    db.session.flush()
    _refresh_review_status(draft)
    if draft.status == "in_review" and not draft.sent_for_review_at:
        draft.status = "draft"
    db.session.commit()
    return jsonify({"ok": True, "status": draft.status})


@app.route("/api/roadmap/blog/<int:draft_id>/edit", methods=["POST"])
def edit_blog_draft(draft_id):
    """Hand-edit a draft's title, meta description and body in place. Keeps the same draft and
    review link, so owners who already have the link see the edited text."""
    import re
    from models import BlogDraft
    from engines import blog_writer
    draft = db.session.get(BlogDraft, draft_id) or abort(404)
    if draft.status not in ("draft", "in_review", "changes_requested"):
        return jsonify({"error": f"a {draft.status} draft can't be edited"}), 409
    data = request.get_json(silent=True) or {}
    body = (data.get("body_html") or "").strip()
    if not body:
        return jsonify({"error": "the body can't be empty"}), 400
    title = (data.get("title") or "").strip()
    if title:
        draft.title = title
    if "meta_description" in data:
        draft.meta_description = (data.get("meta_description") or "").strip()
    body = blog_writer.with_disclaimer(body)
    draft.body_html = body
    draft.word_count = len(re.sub(r"<[^>]+>", " ", body).split())
    odd = blog_writer.unverified_amounts(body)
    draft.error = ("Check these figures before sending for approval: " + ", ".join(f"${a:,}" for a in odd)) if odd else None
    draft.updated_at = datetime.utcnow()
    db.session.commit()
    return jsonify({"ok": True, "word_count": draft.word_count, "error": draft.error})


@app.route("/api/roadmap/blog/<int:draft_id>/status", methods=["POST"])
def set_blog_draft_status(draft_id):
    from models import BlogDraft
    draft = db.session.get(BlogDraft, draft_id) or abort(404)
    if (request.get_json(silent=True) or {}).get("status") != "published" or draft.status != "approved":
        return jsonify({"error": "only an approved draft can be marked published"}), 400
    draft.status = "published"
    draft.updated_at = datetime.utcnow()
    db.session.commit()
    return jsonify({"ok": True})


@app.route("/roadmap/blog/<int:draft_id>")
def view_blog_draft(draft_id):
    import roadmap_plan as plan
    from models import BlogDraft
    from engines import aspen_prompts
    draft = db.session.get(BlogDraft, draft_id) or abort(404)
    campaign = next((c for c in plan.CAMPAIGNS if c["key"] == draft.campaign_key), None)
    review_url = f"{plan.DASHBOARD_URL}/review/{draft.review_token}" if draft.review_token else None
    publish_prompt = aspen_prompts.publish_blog(campaign, draft) if draft.status in ("approved", "published") else None
    return render_template("blog_draft.html", draft=draft, campaign=campaign, plan=plan,
                           reviews=_latest_reviews(draft.id), review_url=review_url, publish_prompt=publish_prompt)


@app.route("/review/<token>", methods=["GET", "POST"])
def review_blog(token):
    """Owner-facing review page: Chris and Victoria read the draft and approve or request changes."""
    import roadmap_plan as plan
    from models import BlogDraft, BlogReview
    draft = BlogDraft.query.filter_by(review_token=token).first() or abort(404)
    campaign = next((c for c in plan.CAMPAIGNS if c["key"] == draft.campaign_key), None)
    newer = BlogDraft.query.filter(BlogDraft.revision_of == draft.id, BlogDraft.review_token.isnot(None)).first()
    thanks = None
    if request.method == "POST" and draft.status in ("in_review", "changes_requested", "approved"):
        reviewer = request.form.get("reviewer")
        decision = request.form.get("decision")
        note = (request.form.get("note") or "").strip()
        if reviewer in plan.REVIEWERS and decision in ("approved", "changes_requested"):
            if decision == "changes_requested" and not note:
                flash("Please add a note describing the changes you'd like.", "danger")
            else:
                review = BlogReview(draft_id=draft.id, reviewer=reviewer, decision=decision, note=note)
                db.session.add(review)
                db.session.flush()
                _refresh_review_status(draft)
                db.session.commit()
                thanks = reviewer
                from engines import review_mailer
                review_mailer.notify_decision(draft, review)
    return render_template("blog_review.html", draft=draft, campaign=campaign, plan=plan,
                           reviews=_latest_reviews(draft.id), thanks=thanks, newer=newer)


# ── Launch brief for Chris ──────────────────────────────────────────────────

@app.route("/roadmap/<key>/brief")
def launch_brief_preview(key):
    """Open (creating if needed) the campaign's launch brief in preview, with a button to email it to Chris."""
    import secrets
    from models import LaunchBrief
    c = _campaign_or_404(key)
    brief = LaunchBrief.query.filter_by(campaign_key=c["key"]).order_by(LaunchBrief.created_at.desc()).first()
    if not brief:
        brief = LaunchBrief(campaign_key=c["key"], token=secrets.token_urlsafe(24))
        db.session.add(brief)
        db.session.commit()
    return redirect(url_for("launch_brief", token=brief.token, preview=1))


@app.route("/api/brief/<int:brief_id>/send", methods=["POST"])
def send_launch_brief(brief_id):
    import roadmap_plan as plan
    from models import LaunchBrief
    from engines import review_mailer
    brief = db.session.get(LaunchBrief, brief_id) or abort(404)
    c = _campaign_or_404(brief.campaign_key)
    note = ((request.get_json(silent=True) or {}).get("note") or "").strip()
    try:
        review_mailer.send_launch_brief(c, f"{plan.DASHBOARD_URL}/brief/{brief.token}", note)
    except Exception as e:
        return jsonify({"error": f"Email failed, nothing was sent: {e}"}), 502
    brief.sent_at = datetime.utcnow()
    db.session.commit()
    return jsonify({"ok": True})


@app.route("/brief/<token>", methods=["GET", "POST"])
def launch_brief(token):
    """Chris's view: the live ad, landing page, guide and blog, steps to test the email sequence, and a reply box."""
    import roadmap_plan as plan
    from models import LaunchBrief
    from engines import ads_publisher, review_mailer
    brief = LaunchBrief.query.filter_by(token=token).first() or abort(404)
    c = _campaign_or_404(brief.campaign_key)
    preview = bool(request.args.get("preview"))
    thanks = False
    if request.method == "POST":
        response = request.form.get("response")
        notes = (request.form.get("notes") or "").strip()
        if response not in ("good", "notes") or (response == "notes" and not notes):
            flash("Please add your notes so we know what to change.", "danger")
        else:
            brief.response, brief.notes, brief.responded_at = response, notes, datetime.utcnow()
            db.session.commit()
            review_mailer.notify_brief_response(c, brief)
            thanks = True
    elif not preview and not brief.viewed_at:
        brief.viewed_at = datetime.utcnow()
        db.session.commit()
    return render_template("launch_brief.html", brief=brief, c=c, plan=plan, spec=ads_publisher.spec(c),
                           preview=preview, thanks=thanks)


@app.route("/reviews")
def reviews():
    from models import GmbReview
    from connectors import gmb_reviews
    rows = GmbReview.query.order_by(GmbReview.review_time.desc()).all()
    pending = [r for r in rows if r.status == "needs_reply"]
    pending.sort(key=lambda r: (r.stars or 5, -(r.review_time.timestamp() if r.review_time else 0)))
    return render_template("reviews.html", pending=pending,
                           done=[r for r in rows if r.status != "needs_reply"],
                           locations=gmb_reviews.LOCATION_NAMES, meta=CacheMetadata.get("gmb_reviews"))


@app.route("/api/reviews/sync", methods=["POST"])
def sync_reviews():
    import threading
    from connectors import gmb_reviews

    threading.Thread(target=gmb_reviews.sync, args=(app,), daemon=True).start()
    return jsonify({"ok": True})


@app.route("/api/reviews/<int:review_id>/post", methods=["POST"])
def post_review_reply(review_id):
    from models import GmbReview
    from connectors import gmb_reviews
    row = db.session.get(GmbReview, review_id) or abort(404)
    text_ = ((request.get_json(silent=True) or {}).get("reply") or "").strip()
    if not text_:
        return jsonify({"error": "Reply is empty"}), 400
    if re.search(r"free consult", text_, re.I):
        return jsonify({"error": 'Remove "free consultation" before posting'}), 400
    try:
        gmb_reviews.post_reply(row, text_)
    except Exception as e:
        row.error = str(e)
        db.session.commit()
        return jsonify({"error": str(e)}), 502
    db.session.commit()
    return jsonify({"ok": True})


@app.route("/api/reviews/<int:review_id>/redraft", methods=["POST"])
def redraft_review_reply(review_id):
    from models import GmbReview
    from connectors import gmb_reviews
    row = db.session.get(GmbReview, review_id) or abort(404)
    try:
        row.reply_draft = gmb_reviews.draft_reply(row, (request.get_json(silent=True) or {}).get("guidance"))
        row.error = gmb_reviews.check(row.reply_draft)
    except Exception as e:
        return jsonify({"error": str(e)}), 502
    db.session.commit()
    return jsonify({"ok": True, "reply": row.reply_draft, "warning": row.error})


@app.route("/api/reviews/<int:review_id>/skip", methods=["POST"])
def skip_review(review_id):
    from models import GmbReview
    row = db.session.get(GmbReview, review_id) or abort(404)
    row.status = "needs_reply" if row.status == "skipped" else "skipped"
    db.session.commit()
    return jsonify({"ok": True, "status": row.status})


@app.route("/api/roadmap/metric", methods=["POST"])
def save_roadmap_metric():
    import roadmap_plan as plan
    from models import RoadmapMetric
    f = request.form
    key = f.get("campaign_key")
    if key not in plan.CAMPAIGN_KEYS:
        flash("Unknown campaign.", "danger")
        return redirect(url_for("roadmap"))
    week = date.fromisoformat(f.get("week_start"))
    m = RoadmapMetric.query.filter_by(campaign_key=key, week_start=week).first() or RoadmapMetric(campaign_key=key, week_start=week)
    m.impressions = int(f.get("impressions") or 0)
    m.clicks = int(f.get("clicks") or 0)
    m.cost = float(f.get("cost") or 0)
    m.lp_visits = int(f.get("lp_visits") or 0)
    db.session.add(m)
    db.session.commit()
    flash("Weekly metrics saved.", "success")
    return redirect(url_for("roadmap") + f"#c-{key}")


SITE_ORIGINS = {"https://www.archangeltrust.com", "https://archangeltrust.com"}


def _site_cors(resp):
    resp = app.make_response(resp)
    origin = request.headers.get("Origin", "")
    if origin in SITE_ORIGINS:
        resp.headers["Access-Control-Allow-Origin"] = origin
        resp.headers["Access-Control-Allow-Methods"] = "POST, OPTIONS"
        resp.headers["Access-Control-Allow-Headers"] = "Content-Type"
        resp.headers["Access-Control-Max-Age"] = "86400"
        resp.headers["Vary"] = "Origin"
    return resp


@app.route("/webhook/lead-magnet", methods=["POST", "OPTIONS"])
def lead_magnet_webhook():
    """Lead-magnet form submission -> log it and forward to Aspen with properties.campaign
    so Aspen starts that campaign's sequence.

    The Aspen-built site posts straight from the visitor's browser (CORS, no secret: a
    secret in public JS isn't one). Other callers (old Webflow site webhooks, which can't
    send custom headers) still need ?key= when LEAD_WEBHOOK_SECRET is set."""
    if request.method == "OPTIONS":
        return _site_cors(app.response_class(status=204))
    return _site_cors(_lead_magnet())


def _lead_magnet():
    import roadmap_plan as plan
    from models import LeadMagnetSignup
    from connectors import aspen_connector

    from_site = request.headers.get("Origin", "") in SITE_ORIGINS
    secret = os.environ.get("LEAD_WEBHOOK_SECRET") or config._env.get("LEAD_WEBHOOK_SECRET", "")
    if secret and not from_site and not hmac.compare_digest(request.args.get("key", ""), secret):
        return jsonify({"error": "Unauthorized"}), 401

    body = request.get_json(silent=True) or request.form.to_dict()
    data = (body.get("payload") or {}).get("data") or body.get("data") or body
    fields = {k.lower().strip(): v for k, v in data.items() if isinstance(v, str)}
    email = (fields.get("email") or fields.get("email address") or "").strip()
    if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        return jsonify({"error": "A valid email is required"}), 400
    name = fields.get("name") or fields.get("full name") or ""
    phone = fields.get("phone") or fields.get("phone number") or ""
    campaign = (fields.get("campaign") or request.args.get("campaign") or "").strip()
    if campaign not in plan.CAMPAIGN_KEYS:
        campaign = "unknown"

    # A double-click or a second download within a day isn't a new lead.
    if email:
        recent = (LeadMagnetSignup.query
                  .filter(db.func.lower(LeadMagnetSignup.email) == email.lower(),
                          LeadMagnetSignup.campaign_key == campaign,
                          LeadMagnetSignup.created_at >= datetime.utcnow() - timedelta(hours=24))
                  .first())
        if recent:
            return jsonify({"received": True, "campaign": campaign, "duplicate": True})

    first, _, last = name.partition(" ")
    camp = next((c for c in plan.CAMPAIGNS if c["key"] == campaign), None)
    sent = aspen_connector.send_contact_created(
        email, first_name=first, last_name=last,
        properties={"campaign": campaign, "source": "lead_magnet", "phone": phone},
        tags=[camp["name"]] if camp else None,  # e.g. "Plan Before 2027", so staff see where the lead came from
    )
    signup = LeadMagnetSignup(campaign_key=campaign, email=email, name=name, phone=phone, aspen_sent=bool(sent))
    db.session.add(signup)
    db.session.commit()
    if phone:
        from engines import action_items as ai
        ai.run_all()  # puts "call this lead" on Home right away
        _alert_phone_lead(signup, plan)
    return jsonify({"received": True, "campaign": campaign, "aspen_sent": bool(sent)})


def _alert_phone_lead(signup, plan):
    """Internal speed-to-lead alert to staff (never to the lead): a guide lead who left a
    phone number is open to a call today."""
    from connectors import gmail_connector
    from html import escape
    to = os.environ.get("LEAD_ALERT_EMAIL") or config._env.get("LEAD_ALERT_EMAIL") or plan.NOTIFY_EMAIL
    camp = next((c for c in plan.CAMPAIGNS if c["key"] == signup.campaign_key), None)
    guide = camp["lead_magnet"]["title"] if camp else "a guide"
    who = signup.name or signup.email
    text = (f"{who} downloaded {guide} and left a phone number: {signup.phone}\n"
            f"Email: {signup.email}\nCampaign: {signup.campaign_key}\n\n"
            f"Suggested: call today and offer a consultation, then mark it called: "
            f"{plan.DASHBOARD_URL}/roadmap#c-{signup.campaign_key}")
    html = "<p>" + escape(text).replace("\n", "<br>") + "</p>"
    try:
        gmail_connector.send(to, f"Call today: new guide lead {who}", html, text)
    except Exception:
        app.logger.exception("Phone-lead alert failed for signup %s", signup.id)


@app.route("/api/leads/<int:signup_id>/called", methods=["POST"])
def mark_lead_called(signup_id):
    from models import LeadMagnetSignup
    s = db.session.get(LeadMagnetSignup, signup_id) or abort(404)
    s.called_at = None if s.called_at else datetime.utcnow()
    db.session.commit()
    from engines import action_items as ai
    ai.run_all()
    return jsonify({"called": bool(s.called_at)})


# ── API endpoints ─────────────────────────────────────────────────────────────

@app.route("/api/ads/upload", methods=["POST"])
def upload_ads():
    f = request.files.get("report_file")
    if not f or not f.filename:
        return jsonify({"error": "No file provided"}), 400

    from connectors import google_ads_connector
    snap, err = google_ads_connector.save_upload(f.read(), f.filename)
    if err:
        return jsonify({"error": err}), 422

    from engines import action_items as ai
    ai.run_all()
    return jsonify({
        "ok": True,
        "snapshot_date": snap.snapshot_date.isoformat(),
        "period_start": snap.period_start.isoformat() if snap.period_start else None,
        "period_end": snap.period_end.isoformat() if snap.period_end else None,
        "spend": snap.total_spend,
        "cpa": snap.cpa,
    })


@app.route("/api/refresh/<source>", methods=["POST"])
def refresh_source(source):
    from connectors import webflow_connector, gmb_connector, gsc_connector
    from engines import action_items as ai, cache_manager as cm

    if source == "all":
        cm.trigger_now(app)
        return jsonify({"ok": True, "message": "Full refresh started in background"})
    elif source == "webflow":
        webflow_connector.fetch(app)
    elif source == "gmb":
        gmb_connector.fetch(app)
    elif source == "gsc":
        gsc_connector.fetch(app)
    elif source == "ga4":
        from connectors import ga4_connector
        ga4_connector.fetch(app)
    elif source == "clio":
        from connectors import clio_connector
        clio_connector.fetch(app)
    elif source == "grow":
        from connectors import grow_connector
        return jsonify({"ok": True, **grow_connector.sync(app)})
    else:
        return jsonify({"error": f"Unknown source: {source}"}), 400

    ai.run_all()
    return jsonify({"ok": True})


@app.route("/api/bookings/add", methods=["POST"])
def add_booking():
    data = request.get_json() or request.form
    try:
        booking_date = date.fromisoformat(data.get("booking_date", date.today().isoformat()))
    except ValueError:
        return jsonify({"error": "Invalid date"}), 400

    booking = ClioBooking(
        booking_date=booking_date,
        location=data.get("location", ""),
        source=data.get("source", ""),
        campaign=data.get("campaign", ""),
        notes=data.get("notes", ""),
    )
    db.session.add(booking)
    db.session.commit()

    from engines import action_items as ai
    ai.run_all()
    return jsonify({"ok": True, "id": booking.id})


@app.route("/api/action-items/dismiss/<int:item_id>", methods=["POST"])
def dismiss_action_item(item_id):
    item = db.session.get(ActionItem, item_id)
    if not item:
        return jsonify({"error": "Not found"}), 404
    item.is_dismissed = True
    item.dismissed_at = datetime.utcnow()
    from models import FixLog
    db.session.add(FixLog(key=item.rule_id, title=item.message, how="manual", detail="Dismissed by Jordan"))
    db.session.commit()
    return jsonify({"ok": True})


@app.route("/api/action-items/refresh", methods=["POST"])
def refresh_action_items():
    from engines import action_items as ai
    count = ai.run_all()
    return jsonify({"ok": True, "count": count})


@app.route("/api/recommendations", methods=["GET"])
def list_recommendations():
    recs = db.session.query(AdRecommendation).order_by(AdRecommendation.created_at.desc()).all()
    return jsonify([{
        "id": r.id,
        "created_at": r.created_at.isoformat(),
        "category": r.category,
        "priority": r.priority,
        "title": r.title,
        "recommendation": r.recommendation,
        "rationale": r.rationale,
        "status": r.status,
        "reviewed_at": r.reviewed_at.isoformat() if r.reviewed_at else None,
        "implemented_at": r.implemented_at.isoformat() if r.implemented_at else None,
        "implementation_notes": r.implementation_notes,
        "follow_up_date": r.follow_up_date.isoformat() if r.follow_up_date else None,
        "follow_up_notes": r.follow_up_notes,
        "instructions": r.instructions,
        "agent_version": r.agent_version,
    } for r in recs])


@app.route("/api/recommendations", methods=["POST"])
def create_recommendation():
    data = request.get_json()
    if not data or not data.get("title"):
        return jsonify({"error": "title is required"}), 400
    rec = AdRecommendation(
        category=data.get("category", "general"),
        priority=data.get("priority", "medium"),
        title=data["title"],
        recommendation=data.get("recommendation", ""),
        rationale=data.get("rationale", ""),
        agent_version=data.get("agent_version"),
    )
    db.session.add(rec)
    db.session.commit()
    return jsonify({"id": rec.id, "status": rec.status}), 201


@app.route("/api/recommendations/<int:rec_id>/approve", methods=["POST"])
def approve_recommendation(rec_id):
    rec = db.session.get(AdRecommendation, rec_id)
    if not rec:
        return jsonify({"error": "Not found"}), 404
    rec.status = "approved"
    rec.reviewed_at = datetime.utcnow()

    # Generate step-by-step Google Ads UI instructions via Claude
    try:
        from engines import claude_client
        rec.instructions = claude_client.call(
            system_prompt=(
                "You generate exact, numbered step-by-step instructions for making a specific "
                "change in the Google Ads web interface at ads.google.com. Be precise about "
                "menu names, button labels, and field values. Assume the user is already logged "
                "in. Return only the numbered steps, no preamble or closing remarks."
            ),
            user_prompt=(
                f"Generate step-by-step instructions to implement this Google Ads change:\n\n"
                f"Category: {rec.category}\n"
                f"Change: {rec.recommendation}\n"
                f"Rationale: {rec.rationale}\n\n"
                f"The account manages estate planning / probate campaigns in San Diego and Apple Valley, CA."
            ),
            max_tokens=400,
            cache_system=False,
        )
    except Exception as e:
        rec.instructions = f"(Could not generate instructions: {e})"

    db.session.commit()
    return jsonify({"ok": True, "id": rec.id, "status": rec.status, "instructions": rec.instructions})


@app.route("/api/recommendations/<int:rec_id>/reject", methods=["POST"])
def reject_recommendation(rec_id):
    rec = db.session.get(AdRecommendation, rec_id)
    if not rec:
        return jsonify({"error": "Not found"}), 404
    rec.status = "rejected"
    rec.reviewed_at = datetime.utcnow()
    db.session.commit()
    return jsonify({"ok": True, "id": rec.id, "status": rec.status})


@app.route("/api/recommendations/<int:rec_id>/implement", methods=["POST"])
def implement_recommendation(rec_id):
    rec = db.session.get(AdRecommendation, rec_id)
    if not rec:
        return jsonify({"error": "Not found"}), 404
    data = request.get_json() or {}
    rec.status = "implemented"
    rec.implemented_at = datetime.utcnow()
    rec.implementation_notes = data.get("implementation_notes", "")
    follow_up = data.get("follow_up_date")
    if follow_up:
        try:
            rec.follow_up_date = date.fromisoformat(follow_up)
        except ValueError:
            return jsonify({"error": "Invalid follow_up_date — use YYYY-MM-DD"}), 400
    db.session.commit()
    return jsonify({"ok": True, "id": rec.id, "status": rec.status})


@app.route("/api/recommendations/<int:rec_id>/follow-up", methods=["POST"])
def log_follow_up(rec_id):
    rec = db.session.get(AdRecommendation, rec_id)
    if not rec:
        return jsonify({"error": "Not found"}), 404
    data = request.get_json() or {}
    rec.follow_up_notes = data.get("notes", "")
    db.session.commit()
    return jsonify({"ok": True})


@app.route("/api/recommendations/analyze", methods=["POST"])
def trigger_analysis():
    from engines import ads_analyzer
    if ads_analyzer.is_running():
        return jsonify({"ok": False, "message": "Analysis already running"}), 409
    started = ads_analyzer.run_analysis_background(app)
    if not started:
        return jsonify({"ok": False, "message": "Analysis already running"}), 409
    return jsonify({"ok": True, "message": "Analysis started"})


@app.route("/api/summary/generate", methods=["POST"])
def generate_summary():
    from engines import weekly_summary
    text, err = weekly_summary.generate(app)
    if err:
        return jsonify({"error": err}), 500
    return jsonify({"ok": True, "summary": text})


@app.route("/api/bookings/backfill-phones", methods=["POST"])
def backfill_phones():
    from connectors.clio_connector import _paginate
    import re

    # Collect clio contact IDs that need a phone
    missing = (
        db.session.query(ClioBooking)
        .filter(ClioBooking.clio_id.isnot(None), ClioBooking.phone.is_(None))
        .all()
    )
    if not missing:
        return jsonify({"ok": True, "updated": 0, "message": "All bookings already have phones"})

    # Build a lookup: numeric_contact_id → booking row
    id_map = {}
    for b in missing:
        if b.clio_id and b.clio_id.startswith("contact-"):
            id_map[b.clio_id.replace("contact-", "")] = b

    updated = 0
    try:
        for contact in _paginate("contacts", {
            "fields": "id,primary_phone_number",
            "order":  "id(desc)",
            "limit":  200,
        }):
            cid = str(contact.get("id", ""))
            if cid not in id_map:
                continue
            raw_phone = contact.get("primary_phone_number") or ""
            if raw_phone:
                id_map[cid].phone = raw_phone
                updated += 1
            if updated >= len(id_map):
                break  # found all we needed
    except Exception as e:
        return jsonify({"ok": False, "error": str(e)}), 502

    db.session.commit()
    return jsonify({"ok": True, "updated": updated, "total_missing": len(missing)})


def _normalize_phone(raw):
    """Strip all non-digits, return last 10 digits (US numbers)."""
    digits = re.sub(r"\D", "", str(raw or ""))
    return digits[-10:] if len(digits) >= 10 else digits


@app.route("/api/lsa/upload", methods=["POST"])
def upload_lsa():
    import csv, io

    f = request.files.get("lsa_file")
    if not f:
        return jsonify({"error": "No file provided"}), 400

    content = f.read().decode("utf-8-sig")  # strip BOM if present
    reader = csv.DictReader(io.StringIO(content))
    headers = [h.strip().lower() for h in (reader.fieldnames or [])]

    fields = reader.fieldnames or []

    # Detect phone column by name first, then fall back to sniffing column values
    phone_col = next(
        (h for h in fields
         if any(k in h.lower() for k in ["phone", "caller", "number", "tel", "customer"])),
        None,
    )
    # If still not found, pick the first column whose first value looks like a phone number
    if not phone_col:
        rows_preview = list(reader)
        for h in fields:
            sample = next((r.get(h, "") for r in rows_preview if r.get(h, "").strip()), "")
            if re.search(r"[\d\-\(\)\+]{7,}", sample):
                phone_col = h
                break
        reader = iter(rows_preview)  # reset iteration

    lead_id_col = next(
        (h for h in fields
         if any(k in h.lower() for k in ["lead id", "lead_id", "leadid", "id"])),
        None,
    )
    charged_col = next(
        (h for h in fields
         if any(k in h.lower() for k in ["charge", "billed", "status", "dispute"])),
        None,
    )

    if not phone_col:
        return jsonify({
            "error": "Could not find a phone column",
            "columns_found": fields,
        }), 422

    # Build phone → {lead_id, charged} map from the LSA sheet
    lsa_leads = {}
    for row in reader:
        raw = row.get(phone_col, "")
        norm = _normalize_phone(raw)
        if not norm:
            continue
        lead_id = row.get(lead_id_col, "").strip() if lead_id_col else ""
        charged_raw = row.get(charged_col, "").strip().lower() if charged_col else ""
        # Only "charged" (exact) counts as a billable lead — "not charged", "in review", etc. do not
        charged = charged_raw == "charged"
        lsa_leads[norm] = {"lead_id": lead_id, "charged": charged, "raw_phone": raw}

    if not lsa_leads:
        return jsonify({"error": "No valid phone numbers found in uploaded file"}), 422

    # Match against bookings that have a phone number
    bookings_with_phone = (
        db.session.query(ClioBooking)
        .filter(ClioBooking.phone.isnot(None))
        .all()
    )

    matched, already_matched = 0, 0
    for booking in bookings_with_phone:
        norm = _normalize_phone(booking.phone)
        if norm in lsa_leads:
            if booking.lsa_lead_id:
                already_matched += 1
            else:
                lead = lsa_leads[norm]
                booking.lsa_lead_id = lead["lead_id"] or norm
                booking.lsa_charged = lead["charged"]
                matched += 1

    db.session.commit()
    return jsonify({
        "ok": True,
        "lsa_leads_in_file": len(lsa_leads),
        "bookings_checked": len(bookings_with_phone),
        "newly_matched": matched,
        "already_matched": already_matched,
    })


@app.route("/webhook/clio", methods=["POST"])
def clio_webhook():
    secret = os.environ.get("CLIO_WEBHOOK_SECRET") or config._env.get("CLIO_WEBHOOK_SECRET", "")
    if secret:
        incoming = (request.headers.get("x-webhook-secret")
                    or request.headers.get("x-zapier-secret", ""))
        if incoming != secret:
            return jsonify({"error": "Unauthorized"}), 401

    body = request.get_json(silent=True) or request.form.to_dict()

    name = (body.get("name") or body.get("full_name") or body.get("contact_name")
            or " ".join(filter(None, [body.get("first_name"), body.get("last_name")]))
            or "Unknown")
    email = (body.get("email") or body.get("email_address")
             or body.get("contact_email") or "")
    phone = (body.get("phone") or body.get("phone_number")
             or body.get("contact_phone") or body.get("mobile") or "")
    source   = body.get("utm_source") or body.get("source") or "clio_webhook"
    campaign = body.get("utm_campaign") or body.get("campaign") or ""
    gclid    = body.get("gclid") or body.get("google_click_id") or ""
    notes    = (body.get("message") or body.get("notes")
                or body.get("description") or name)

    from engines import attribution
    booking, created = attribution.upsert_booking(
        email=email or None, phone=phone or None, gclid=gclid or None,
        campaign=campaign, source=source, notes=notes,
    )

    from engines import action_items as ai
    ai.run_all()

    return jsonify({"received": True, "id": booking.id, "created": created})


def _verify_calendly_signature(raw_body):
    """Calendly signs webhooks as 'Calendly-Webhook-Signature: t=<ts>,v1=<hmac>'.
    Verification is skipped (allowed through) if no signing key is configured —
    set CALENDLY_SIGNING_KEY once the webhook subscription is created in Calendly."""
    signing_key = os.environ.get("CALENDLY_SIGNING_KEY") or config._env.get("CALENDLY_SIGNING_KEY", "")
    if not signing_key:
        return True
    header = request.headers.get("Calendly-Webhook-Signature", "")
    parts = dict(p.split("=", 1) for p in header.split(",") if "=" in p)
    t, v1 = parts.get("t"), parts.get("v1")
    if not t or not v1:
        return False
    expected = hmac.new(
        signing_key.encode(), f"{t}.{raw_body.decode()}".encode(), hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(expected, v1)


@app.route("/webhook/calendly", methods=["POST"])
def calendly_webhook():
    if not _verify_calendly_signature(request.get_data()):
        return jsonify({"error": "Unauthorized"}), 401

    body = request.get_json(silent=True) or {}
    payload = body.get("payload", {}) or {}
    tracking = payload.get("tracking") or {}

    name = payload.get("name") or "Unknown"
    email = payload.get("email") or ""
    # gclid rides in utm_content — Calendly has no native gclid field. The Webflow-side
    # tracking snippet (see attribution plan) must inject it there on the booking link.
    gclid = tracking.get("utm_content") or ""
    campaign = tracking.get("utm_campaign") or ""
    source = tracking.get("utm_source") or "calendly"

    phone = ""
    for qa in (payload.get("questions_and_answers") or []):
        if "phone" in (qa.get("question") or "").lower():
            phone = qa.get("answer") or ""
            break

    from engines import attribution
    booking, created = attribution.upsert_booking(
        email=email or None, phone=phone or None, gclid=gclid or None,
        campaign=campaign, source=source, notes=f"Calendly booking: {name}",
    )

    # Booking ends whatever nurture sequence they're in: every sequence exits on form_submitted.
    if email and body.get("event") != "invitee.canceled":
        from connectors import aspen_connector
        aspen_connector.send_status_change_exit(email)

    from engines import action_items as ai
    ai.run_all()

    return jsonify({"received": True, "id": booking.id, "created": created})


@app.route("/api/attribution/summary")
def attribution_summary():
    from engines import attribution
    days = int(request.args.get("days", 30))
    return jsonify(attribution.summary(days=days))


@app.route("/api/conversions/export")
def export_conversions():
    import io, csv as _csv
    from flask import make_response

    conversion_action = os.environ.get("GOOGLE_ADS_CONVERSION_ACTION", "Clio Booking")
    bookings = (
        db.session.query(ClioBooking)
        .filter(ClioBooking.gclid.isnot(None))
        .order_by(ClioBooking.entered_at.desc())
        .all()
    )

    output = io.StringIO()
    writer = _csv.writer(output)
    writer.writerow(["Google Click ID", "Conversion Name", "Conversion Time",
                     "Conversion Value", "Conversion Currency"])
    for b in bookings:
        conv_time = (b.entered_at.strftime("%Y-%m-%d %H:%M:%S+00:00")
                     if b.entered_at else date.today().isoformat())
        writer.writerow([b.gclid, conversion_action, conv_time, "1", "USD"])

    response = make_response(output.getvalue())
    response.headers["Content-Type"] = "text/csv"
    response.headers["Content-Disposition"] = "attachment; filename=clio-conversions.csv"
    return response


@app.route("/api/debug/gsc")
def debug_gsc():
    try:
        from connectors.gsc_connector import _fetch_live
        queries, summary = _fetch_live()
        return jsonify({"ok": True, "queries": len(queries), "summary": summary})
    except Exception as e:
        import traceback
        return jsonify({"error": str(e), "trace": traceback.format_exc()}), 500


if __name__ == "__main__":
    app.run(debug=True, port=5001)
