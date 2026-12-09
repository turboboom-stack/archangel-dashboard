"""Focus mode: one-step-at-a-time views for a campaign launch and for urgent fixes.

Each step is a plain dict the focus template renders:
  key        RoadmapTask key that records it as done (None for alert steps)
  title      what to do, as an instruction
  eyebrow    the kind of work ("Copy into Aspen", "We prepared this", ...)
  why        one sentence on why it matters
  do         up to four short instructions
  kind       read | auto | copy | ads | checklist | wait
  done       bool
  locked     reason it can't be done yet, or None
  prompts    [{"label", "text"}] copy-ready text
  links      [{"label", "url"}]
  checklist  [str] boxes that must all be ticked before "Done" unlocks
"""

from datetime import date, timedelta

import config
import roadmap_plan as plan


def _step(key, title, eyebrow, why, do=None, kind="read", done=False, locked=None,
          prompts=None, links=None, checklist=None, **extra):
    return {"key": key, "title": title, "eyebrow": eyebrow, "why": why, "do": do or [], "kind": kind,
            "done": done, "locked": locked, "prompts": prompts or [], "links": links or [],
            "checklist": checklist or [], **extra}


def noindex_prompt(c):
    return (f"Please take the landing page {plan.SITE}{c['landing_page']['slug']} live: remove noindex, add it to "
            f"the sitemap, and keep it out of the main navigation. Then link the blog post "
            f"/blog/{c['new_blog']['slug']} to it if that link isn't there yet. Send me the live link when done.")


def campaign_steps(c, done, current, master, prompts, ads_ctx, launch_done_at, qa_lead):
    k = c["key"]
    d = lambda tid: f"{k}-{tid}" in done
    top_kw = ", ".join(kw.strip('[]"') for kw in c["ads"]["keywords"][:3])
    steps = [
        _step(f"{k}-strategy", "Know what we're building", "Read, 1 minute",
              "Everything after this repeats one promise, so start with it.",
              kind="read", done=d("strategy"),
              summary=[("The problem", c["pain"]), ("Our promise", c["hook"]),
                       ("People searching", top_kw),
                       ("What we'll build", f"A blog post, the {c['landing_page']['slug']} landing page, "
                                            f"{c['lead_magnet']['title']}, a {len(c['sequence'])}-email sequence "
                                            f"and its own Google Ads campaign"),
                       ("Launch", c["dates"])]),
    ]

    # Blog draft to the owners
    if master and not (current and current.sent_for_review_at):
        send = _step(f"{k}-send", "Send the blog draft to Victoria & Chris", "Done",
                     "Approved directly, so it didn't need emailing.", kind="auto", done=True)
    elif current and current.sent_for_review_at:
        send = _step(f"{k}-send", "Send the blog draft to Victoria & Chris", "Done automatically",
                     "The approved blog becomes the source of truth for everything else.",
                     kind="auto", done=True,
                     do=[f"Sent {current.sent_for_review_at.strftime('%b')} {current.sent_for_review_at.day}."])
    elif current and current.status in ("draft", "in_review"):
        send = _step(f"{k}-send", "Send the blog draft to Victoria & Chris", "One click",
                     "Nothing for this campaign can be built until the owners approve the blog.",
                     do=["Skim the draft (2 minutes)", "Click Send for review",
                         "Already have the OK? Click Approve instead and skip ahead"],
                     kind="auto", done=False, send_draft_id=current.id, approve_draft_id=current.id,
                     links=[{"label": "Open the draft", "url": f"/roadmap/blog/{current.id}"}])
    else:
        send = _step(f"{k}-send", "Write the blog draft, then send it to Victoria & Chris", "One click",
                     "Nothing for this campaign can be built until the owners approve the blog.",
                     do=["Click Write the draft (takes about a minute)", "Skim it, then send it for review"],
                     kind="auto", done=False, generate_key=k)
    steps.append(send)

    if master:
        approve = _step(f"{k}-approved", "Get Victoria's approval", "Done automatically",
                        "Approved. Every figure on the page, guide, ads and emails now comes from this blog.",
                        kind="auto", done=True,
                        links=[{"label": "Open the approved blog", "url": f"/roadmap/blog/{master.id}"}])
    else:
        approve = _step(f"{k}-approved", "Get Victoria's approval", "Waiting on Victoria",
                        "This step finishes on its own when she approves on the review page.",
                        kind="wait", done=False,
                        do=["Nothing to do unless she approved by phone, email or in person",
                            "If she did, click Approve so this step completes"],
                        approve_draft_id=current.id if current and current.status != "generating" else None,
                        links=[{"label": "Open the draft", "url": f"/roadmap/blog/{current.id}"}] if current else [])
    steps.append(approve)

    steps += [
        _step(f"{k}-reconcile", "Check the plan matches the approved blog", "Review, 5 minutes",
              "If the ads or page promise something the blog doesn't say, the attorney review is wasted.",
              kind="checklist", done=d("reconcile"),
              checklist=["Every dollar figure in the ads and landing page appears in the approved blog",
                         "The steps of the process match the blog",
                         "Nothing promises a result (\"you will avoid probate\") or quotes our prices"],
              links=[{"label": "Open the approved blog", "url": f"/roadmap/blog/{master.id}"}] if master else []),
        _step(f"{k}-blog-live", "Publish the blog", "Copy into Aspen",
              "The blog is what Google ranks and what the guide and ads point back to.",
              do=["Copy the prompt", "Paste it into the Aspen agent", "When Aspen says it's live, open the link and check it"],
              kind="copy", done=d("blog-live"),
              prompts=[{"label": "Publish prompt", "text": prompts["publish"]}] if prompts.get("publish") else []),
        _step(f"{k}-magnet", "Create the guide PDF", "Copy into Aspen",
              "The guide is what turns a visitor into a lead you can follow up with.",
              do=["Copy the guide prompt into Aspen", "Review the PDF it sends back",
                  "Optional: copy the materials prompt for the email banner, GMB post and flyer"],
              kind="copy", done=d("magnet"),
              prompts=[{"label": "Guide PDF prompt", "text": prompts["pdf"]},
                       {"label": "Materials prompt (optional)", "text": prompts["materials"]}]),
        _step(f"{k}-lp", "Build the landing page", "Copy into Aspen",
              "This is where the ad clicks land. It stays hidden (noindex) until launch.",
              do=["Copy the prompt into Aspen", "Open the preview link on your phone",
                  "Check the booking button and the form both work"],
              kind="copy", done=d("lp"),
              prompts=[{"label": "Landing page prompt", "text": prompts["lp"]}]),
        _step(f"{k}-aspen", "Build the email sequence", "Copy into Aspen",
              "Most people download the guide before they're ready. These emails bring them back to book.",
              do=["Copy the prompt into Aspen", "Make sure \"Form submitted\" is an exit condition",
                  "Send yourself the test email"],
              kind="copy", done=d("aspen"),
              prompts=[{"label": "Email sequence prompt", "text": prompts["email"]}]),
        _step(f"{k}-ads", "Approve the Google Ads campaign", "We prepared this",
              "The whole campaign is drafted from the plan: budget, dates, locations, bidding, ad group, "
              "keywords, ad and extras. You review and approve. It's created paused.",
              kind="ads", done=d("ads"), ads=ads_ctx),
        _step(f"{k}-qa", "Test the whole path before spending money", "Check, 10 minutes",
              "A broken form or missing tag means paying for clicks we can't see or follow up on.",
              kind="checklist", done=d("qa"), qa_lead=qa_lead,
              checklist=["Submit the landing page form with your own email",
                         "The lead shows up here (use Check now below)",
                         "The Day 0 email with the guide arrives",
                         "Book a test consultation with the same email, and no more nurture emails arrive",
                         "GA4 Realtime shows the form_submit event"]),
        _step(f"{k}-launch", "Go live", "Two switches",
              "Turn on the ads and make the page public at the same time.",
              do=["Turn on the campaign (button below, or in Google Ads)",
                  "Copy the go-live prompt into Aspen"],
              kind="copy", done=d("launch"), ads_enable=ads_ctx,
              prompts=[{"label": "Go-live prompt", "text": noindex_prompt(c)}]),
    ]

    review_on = launch_done_at.date() + timedelta(days=7) if launch_done_at else None
    steps.append(_step(
        f"{k}-review", "Day-7 check", "Review, 10 minutes",
        "Catch wasted spend early. Don't move budget yet: a week is too little data to judge.",
        kind="checklist", done=d("review"),
        locked=(f"Opens {review_on.strftime('%b')} {review_on.day}, 7 days after launch."
                if review_on and date.today() < review_on else None),
        checklist=["Search terms: add anything off-topic as a negative keyword",
                   "Ads: none disapproved",
                   "Landing page: conversions are being recorded",
                   "Log this week's numbers on the campaign's Report tab"],
        links=[{"label": "Open the Report tab", "url": f"/roadmap#c-{k}"}]))

    # Sequential gate: a step is locked until every earlier step is done.
    blocked = False
    for s in steps:
        if blocked and not s["done"] and not s["locked"]:
            s["locked"] = "Finish the step before this one first."
        if not s["done"]:
            blocked = True
    return steps


# ── Alerts ──────────────────────────────────────────────────────────────────────

_SETUP_AUTH = "python3 automations/google-auth-setup/setup_auth.py"

SOURCE_FIXES = {
    "google_ads_api": _step(
        None, "Reconnect Google Ads to the dashboard", "Urgent fix, 10 minutes",
        "Without it the dashboard can't see spend or conversions, and it can't create your ads for approval.",
        do=["On your Mac, delete automations/google-auth-setup/token.json",
            f"Run {_SETUP_AUTH} and approve every permission (it already asks for Google Ads)",
            "Copy the whole new token.json into the GOOGLE_TOKEN_JSON variable on Railway",
            "Back here, click Refresh all"],
        kind="checklist", checklist=["New token created", "GOOGLE_TOKEN_JSON updated on Railway", "Refreshed, and Google Ads API shows a date"]),
    "clio": _step(
        None, "Reconnect Clio", "Urgent fix, 5 minutes",
        "Bookings come from Clio. While it's disconnected, the booking count is wrong.",
        do=["On your Mac, run python3 marketing-dashboard/clio_auth_setup.py",
            "Copy the new clio_token.json into CLIO_TOKEN_JSON on Railway", "Click Refresh all"],
        kind="checklist", checklist=["New Clio token created", "CLIO_TOKEN_JSON updated on Railway", "Refreshed, and Clio shows a date"]),
}
_GOOGLE_SOURCE_FIX = _step(
    None, "Reconnect Google", "Urgent fix, 10 minutes",
    "This Google data source stopped syncing, so its numbers on the dashboard are stale.",
    do=["On your Mac, delete automations/google-auth-setup/token.json",
        f"Run {_SETUP_AUTH} and approve every permission",
        "Copy the new token.json into GOOGLE_TOKEN_JSON on Railway", "Click Refresh all"],
    kind="checklist", checklist=["New token created", "GOOGLE_TOKEN_JSON updated on Railway", "Refreshed, and the source shows a date"])

RULE_FIXES = {
    "phone_leads_uncalled": dict(eyebrow="Call today", why="People who leave a number expect a call. Same-day calls book far more often.",
                                 do=["Call each person below", "Offer a consultation time", "Mark each one called"], kind="leads"),
    "BOOKING_BEHIND": dict(eyebrow="Watch", why="Bookings are the goal everything else serves.",
                           do=["Check the leads waiting for a call first", "Then look at which campaign is closest to launch on the roadmap"],
                           links=[{"label": "Open the roadmap", "url": "/roadmap"}]),
    "ADS_HIGH_CPA": dict(eyebrow="Ads", why="Each booking is costing more than the target.",
                         do=["Open Performance", "Look for keywords with spend and no conversions", "Run the Ad Consultant's wasted-spend check before pausing anything"],
                         links=[{"label": "Open Performance", "url": "/performance"}]),
    "ADS_NO_DATA": dict(eyebrow="Ads", why="Without fresh numbers the ad advice is guessing.",
                        do=["In Google Ads, download last week's campaign report as CSV", "Upload it on Performance"],
                        links=[{"label": "Open Performance", "url": "/performance"}]),
    "ATTRIBUTION_COVERAGE_LOW": dict(eyebrow="Tracking", why="We can't tell which ads produce bookings, so Google is optimizing blind.",
                                     do=["Finish \"Install the Google Ads conversion tag\" in this queue", "Then check the Calendly links carry the click ID"]),
    "CLIO_TOKEN_MISSING": dict(eyebrow="Urgent fix", why="Bookings come from Clio.", do=SOURCE_FIXES["clio"]["do"], kind="checklist", checklist=SOURCE_FIXES["clio"]["checklist"]),
    "CLIO_TOKEN_EXPIRING": dict(eyebrow="Fix before it breaks", why="The Clio connection expires soon and can't renew itself.", do=SOURCE_FIXES["clio"]["do"], kind="checklist", checklist=SOURCE_FIXES["clio"]["checklist"]),
    "GMB_NO_POST_AV": dict(eyebrow="Google Business Profile", why="Weekly posts help the Apple Valley profile show up in Maps.",
                           do=["Copy the newest campaign's materials prompt from the roadmap into Aspen", "Post the GMB image and copy it returns"]),
    "GMB_NO_POST_SD": dict(eyebrow="Google Business Profile", why="San Diego ads are paused, so this is low priority.",
                           do=["Skip unless you're posting for Apple Valley anyway"]),
    "CONTENT_VELOCITY": dict(eyebrow="Content", why="Steady posts keep the site growing in search.",
                             do=["Open the content pipeline", "Publish the next approved post"], links=[{"label": "Open Content", "url": "/content-pipeline"}]),
}


def alert_step(item):
    """Turn an ActionItem into a focus step, with a fix guide when one exists."""
    fix = RULE_FIXES.get(item.rule_id, {})
    links = list(fix.get("links") or [])
    if not links and item.cta_url:
        links = [{"label": item.cta_text or "Open", "url": item.cta_url}]
    return _step(None, item.message, fix.get("eyebrow", item.category.title() if item.category else "Alert"),
                 fix.get("why", ""), do=fix.get("do"), kind=fix.get("kind", "read"),
                 checklist=fix.get("checklist"), links=links,
                 severity=item.severity, item_id=item.id, rule_id=item.rule_id)


def week0_steps(done):
    out = []
    for key, text, prompt in plan.WEEK0_TASKS:
        if key in done:
            continue
        out.append(_step(key, text, "Copy into Aspen" if prompt else "Setup",
                         "One of the site fixes everything else depends on.",
                         do=["Copy the prompt", "Paste it into the Aspen agent", "Mark done when Aspen confirms"] if prompt else [],
                         kind="copy" if prompt else "read",
                         prompts=[{"label": "Aspen prompt", "text": prompt}] if prompt else [],
                         severity="critical"))
    return out


def source_error_steps(sources):
    out = []
    for key, src in sources.items():
        if src.status != "error":
            continue
        fix = SOURCE_FIXES.get(key) or _GOOGLE_SOURCE_FIX
        out.append({**fix, "title": fix["title"] if key in SOURCE_FIXES else f"{fix['title']} ({key.replace('_', ' ').upper() if len(key) <= 4 else key.replace('_', ' ').title()})",
                    "severity": "critical", "detail": (src.error_msg or "")[:200]})
    return out
