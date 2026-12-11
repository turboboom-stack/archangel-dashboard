"""Background cache refresh manager using APScheduler."""

import logging
import threading
from apscheduler.schedulers.background import BackgroundScheduler

logger = logging.getLogger(__name__)
_scheduler = None


def _refresh_all(app):
    """Run all connectors and action items engine. Runs in a background thread."""
    import connectors.webflow_connector as wf
    import connectors.gmb_connector as gmb
    import connectors.gsc_connector as gsc
    import connectors.ga4_connector as ga4
    import connectors.clio_connector as clio
    import connectors.google_ads_api_connector as ads_api
    import engines.action_items as ai

    logger.info("Cache refresh started")
    try:
        wf.fetch(app)
        logger.info("Webflow: refreshed")
    except Exception as e:
        logger.error("Webflow refresh error: %s", e)

    try:
        gmb.fetch(app)
        logger.info("GMB: refreshed")
    except Exception as e:
        logger.error("GMB refresh error: %s", e)

    try:
        gsc.fetch(app)
        logger.info("GSC: refreshed")
    except Exception as e:
        logger.error("GSC refresh error: %s", e)

    try:
        ga4.fetch(app)
        logger.info("GA4: refreshed")
    except Exception as e:
        logger.error("GA4 refresh error: %s", e)

    try:
        clio.fetch(app)
        logger.info("Clio: refreshed")
    except Exception as e:
        logger.error("Clio refresh error: %s", e)

    try:
        ads_api.fetch(app)  # no-op until config.ADS_API_ENABLED (Phase 0 credentials)
        logger.info("Google Ads API: refreshed")
    except Exception as e:
        logger.error("Google Ads API refresh error: %s", e)

    try:
        with app.app_context():
            count = ai.run_all()
        logger.info("Action items: %d generated", count)
    except Exception as e:
        logger.error("Action items error: %s", e)

    try:
        from engines import site_checks
        closed = site_checks.run(app)
        logger.info("Site checks: closed %s", closed)
    except Exception as e:
        logger.error("Site checks error: %s", e)

    logger.info("Cache refresh complete")


def start(app):
    """Start the background scheduler for daily refresh at 6am."""
    global _scheduler
    if _scheduler and _scheduler.running:
        return

    _scheduler = BackgroundScheduler(daemon=True)
    _scheduler.add_job(
        func=lambda: _refresh_all(app),
        trigger="cron",
        hour=6,
        minute=0,
        id="daily_refresh",
        replace_existing=True,
    )
    from connectors import grow_connector
    _scheduler.add_job(
        func=lambda: grow_connector.sync(app),
        trigger="interval",
        hours=2,
        id="grow_status_sync",
        replace_existing=True,
    )
    from engines import review_mailer
    _scheduler.add_job(
        func=lambda: review_mailer.send_reminders(app),
        trigger="cron",
        hour=16,  # ~8-9am Pacific on Railway's UTC clock
        minute=0,
        id="approval_reminders",
        replace_existing=True,
    )
    from connectors import gmb_reviews
    _scheduler.add_job(
        func=lambda: gmb_reviews.sync(app, notify=True),
        trigger="cron",
        day_of_week="mon",
        hour=16,
        minute=15,
        id="weekly_reviews",
        replace_existing=True,
    )
    _scheduler.start()
    logger.info("Background scheduler started (daily refresh at 06:00)")


def trigger_now(app):
    """Run a full refresh immediately in a background thread."""
    t = threading.Thread(target=_refresh_all, args=(app,), daemon=True)
    t.start()
