"""30-day micro-campaign roadmap (Nov 23 - Dec 20, 2026).

Each weekly campaign = one blog + one landing page + one Google Ads campaign +
one lead magnet + one Aspen email sequence, all built on the same pain point
and the same creative. Topics come from 12 months of GA4 blog traffic and 16
months of Search Console queries (pulled 2026-11-20).

Spend stays in Apple Valley / High Desert (SD budget paused). Content follows
the 90/10 rule: probate traffic is used as the hook, but every offer sells
estate planning (living trusts, wills). No "free consultation" language in
landing pages or emails.
"""

BOOKING_URL = "https://calendly.com/slatham-archangeltrust"
SITE = "https://www.archangeltrust.com"
DASHBOARD_URL = "https://aa-dash.up.railway.app"
FIRM_NAME = "ArchAngel Trust and Probate Services"
REVIEWERS = ["Victoria", "Chris"]
APPROVER = "Victoria"
REVIEWER_EMAILS = {"Victoria": "vmartin@archangeltrust.com", "Chris": "cmartin@archangeltrust.com"}
NOTIFY_EMAIL = "Turboboomproduction@gmail.com"
OFFICE_PHONE = "(760) 946-2233"
OFFICE_PHONE_TEL = "+17609462233"

CONSULT_EXPLAINER = ("What happens in a consultation: about an hour with Victoria P. Martin, in the Apple Valley office or "
                     "by video; what to bring; you leave knowing what you need; the consultation fee is credited toward "
                     "your plan if you go ahead (no dollar amounts, never 'free'). Consult CTA.")
PROOF_GOAL = ("2-3 real Google reviews (Jordan supplies the quotes; first name and last initial only; add \"Testimonials "
              "don't guarantee a similar outcome.\"). Don't cite a star rating unless Jordan supplies it.")

# After a campaign sequence ends, leads move here (Aspen tag nurture-evergreen) so a
# procrastinated decision isn't dropped after two weeks.
EVERGREEN_SEQUENCE = [
    {"month": 1, "subject": "The one estate planning question we hear most", "goal": "Answer it in plain language; link one recent blog post; P.S. consult link"},
    {"month": 2, "subject": "What changes when you buy or refinance a home", "goal": "Why the deed needs to stay in the trust; link a blog post; P.S. consult link"},
    {"month": 3, "subject": "Naming guardians for your kids", "goal": "What happens if no guardian is named; link a blog post; P.S. consult link"},
    {"month": 4, "subject": "Your beneficiary forms can override your will", "goal": "Check retirement accounts and life insurance; link a blog post; P.S. consult link"},
    {"month": 5, "subject": "If a parent's health is changing", "goal": "Powers of attorney and healthcare directives; link a blog post; P.S. consult link"},
    {"month": 6, "subject": "Still thinking it over?", "goal": "Short, warm check-in from Victoria; invite a reply or a consultation; then end the sequence"},
]
REMINDER_DAYS = 2

# Owner approval drives the whole timeline: nothing for a campaign (landing page, ads,
# emails) is built until Victoria approves its blog (Chris may also review and comment),
# and the approved blog is then the master document for every figure, process and
# consequence the campaign states.
DRAFTS_SENT = "2026-11-23"
REVIEW_NOTE = ("All four drafts go to Victoria and Chris in one email on Mon Nov 23 (Thanksgiving week), so they "
               "can read in one sitting or spread it out. Victoria's approval releases each campaign; Chris can "
               "comment too. Each approval date leaves 6-14 days of review time, and Victoria gets a reminder "
               "2 days before any date she hasn't decided on. After approval: 2 days to bring the landing page, "
               "ads, guide and emails in line with the approved blog, then 3 days for the Aspen agent to build. "
               "If an approval slips, that campaign's launch slips by the same amount. The others keep going.")
GEO = "Apple Valley, Victorville, Hesperia, Barstow (+15 mi) — SD paused"

# Every roadmap campaign becomes its own Google Ads search campaign, drafted in full for
# Jordan's approval and created PAUSED. Per-campaign values (name, budget_day, end) live
# in each campaign's "ads" block; everything shared lives here.
ADS_CAMPAIGN = {
    "locations": ["Apple Valley, California", "Victorville, California", "Hesperia, California",
                  "Barstow, California"],
    "location_rule": "People in or regularly in these places (not people only searching about them)",
    "language": "English",
    "networks": "Google Search only (no search partners, no Display)",
    "bidding": "Maximize clicks",
    "cpc_cap": 8.00,
    "bidding_note": ("Maximize clicks with an $8 cap to start: conversion tracking only went live Dec 9, so "
                     "Google has no conversion history to bid on yet. Switch to Maximize conversions after "
                     "about 15 conversions."),
    "goals": "Account defaults: Submit lead form + Book appointment (Phone click and Contact Us are secondary)",
    "sitelinks": [
        {"text": "Living Trusts", "d1": "Avoid probate for your family", "d2": "Fund your trust the right way",
         "url": "/services/living-trusts"},
        {"text": "Estate Planning", "d1": "Wills, trusts, POAs, directives", "d2": "One complete plan",
         "url": "/services/estate-planning"},
        {"text": "About Our Firm", "d1": "Apple Valley attorneys", "d2": "Serving the High Desert",
         "url": "/about"},
        {"text": "Common Questions", "d1": "Plain-language answers", "d2": "Trusts, wills and probate",
         "url": "/faqs"},
    ],
    "callouts": ["15+ Years Experience", "Local Apple Valley Office", "Video Consults Available",
                 "Plain-Language Advice"],
    "call": OFFICE_PHONE,
}

DATA_AS_OF = "2026-11-20"

FINDINGS = [
    {
        "severity": "warning",
        "title": "GA4 missed Oct 12 - Nov 15; recording again since Nov 16",
        "detail": "The tag (G-X5TNYWXNXM, property 390363293) is now on every page and sessions are back to "
                  "~30/day. Oct-Nov GA4 numbers undercount, so compare against Search Console for that window. "
                  "Still missing: a calendly_booked event (the site sends form_submit and phone_click only).",
    },
    {
        "severity": "danger",
        "title": "No Google Ads conversion tag on the site",
        "detail": "Every page loads only the GA4 tag G-X5TNYWXNXM - no AW- "
                  "conversion tag. Paid search fell from 96 sessions (Sep) to ~0 (Nov). Fix before any new spend.",
    },
    {
        "severity": "warning",
        "title": "6 near-duplicate probate posts cannibalize each other",
        "detail": "when-probate-is-required / -not-required / -needed / -not-needed / -necessary / is-not-required. "
                  "Consolidate into the winner (/blog/when-probate-is-not-required-california) with 301s.",
    },
    {
        "severity": "info",
        "title": "Owner approval sets the pace",
        "detail": "Each campaign's blog goes to Victoria and Chris first. Once Victoria approves, it becomes the master "
                  "document: the landing page, ads, guide and emails are rewritten to match it, then built by the Aspen agent.",
    },
    {
        "severity": "info",
        "title": "Blogs are the organic engine",
        "detail": "1,093 of the blog's sessions in 12 months came from Organic Search. 5 posts drive 85% of blog "
                  "traffic, and they rank on page 1 (avg. position 6.6-7.8).",
    },
]

# 12-month GA4 pageviews + 16-month GSC clicks / impressions / avg position
TOP_BLOGS = [
    {"slug": "when-probate-is-not-required-california", "views": 551, "clicks": 179, "impr": 11892, "pos": 6.8, "campaign": "avoid-probate"},
    {"slug": "are-probate-records-public-california", "views": 248, "clicks": 168, "impr": 17309, "pos": 6.6, "campaign": "privacy"},
    {"slug": "when-probate-is-required-california", "views": 200, "clicks": 94, "impr": 17088, "pos": 8.9, "campaign": "avoid-probate"},
    {"slug": "who-pays-probate-attorney-fees-california", "views": 115, "clicks": 89, "impr": 11371, "pos": 7.8, "campaign": "avoid-probate"},
    {"slug": "what-is-the-best-trust-to-avoid-probate", "views": 79, "clicks": 62, "impr": 10433, "pos": 6.9, "campaign": "living-trust"},
    {"slug": "are-probate-sales-cash-only", "views": 38, "clicks": 33, "impr": 3677, "pos": 4.0, "campaign": None},
    {"slug": "when-to-start-estate-planning", "views": 13, "clicks": 7, "impr": 3518, "pos": 13.3, "campaign": "new-year"},
    {"slug": "how-to-set-up-a-living-trust-in-san-diego-california", "views": 16, "clicks": 7, "impr": 744, "pos": 10.1, "campaign": "living-trust"},
]

# Topic clusters from 500 GSC queries (16 months)
KEYWORD_CLUSTERS = [
    {"topic": "Living trust (commercial intent)", "impr": 5075, "clicks": 18, "note": "Highest buyer intent, but we rank 11-32. Ads fill the gap.",
     "top": ["living trust attorney (2,717 impr, pos 32)", "living trust near me (842, pos 18)", "california living trust attorney (611, pos 11)", "living trust lawyers near me (172, pos 17)"]},
    {"topic": "Estate planning (general + local)", "impr": 5361, "clicks": 29, "note": "Local + timing questions.",
     "top": ["trust attorney near me (3,167, pos 43)", "when to start estate planning (582, pos 13)", "probate attorney victorville (298, pos 8)", "at what point should someone start estate planning (160, pos 2)"]},
    {"topic": "Avoiding probate / when it's required", "impr": 4425, "clicks": 55, "note": "Our strongest organic cluster. Pain point = cost + delay.",
     "top": ["when is probate required in california (653, pos 11)", "when is probate required (359, pos 9)", "avoiding probate in california (329, pos 35)", "does a trust avoid probate (146, pos 3)"]},
    {"topic": "Probate records / privacy", "impr": 1619, "clicks": 8, "note": "Pain point = family affairs made public.",
     "top": ["are probate records public (591, pos 12)", "are wills public record in california (316, pos 10)", "are estates public record (180, pos 23)", "are trusts public record in california (14, pos 18)"]},
    {"topic": "Probate fees / cost", "impr": 353, "clicks": 2, "note": "Feeds the $ figure in the Avoid Probate creative.",
     "top": ["who pays probate attorney fees in california (147)", "california estate planning attorney fees (65)", "california probate attorney fees (17)"]},
]

# CA Probate Code §10800/§10810 statutory fees on a $450K High Desert home:
# 4% of first $100K + 3% of next $100K + 2% of next $250K = $12,000 attorney + $12,000 executor = $24,000.
_CAMPAIGNS = [
    {
        "key": "avoid-probate",
        "week": 2,
        "dates": "Launch Dec 16",
        "approval_due": "2026-12-04", "launch": "2026-12-16",
        "name": "Avoid Probate",
        "pain": "California probate takes 12-18 months, is public, and statutory fees on a $450K High Desert home add up to ~$24,000, paid out of what your family inherits.",
        "hook": "A living trust keeps your home out of probate court.",
        "source_blogs": ["when-probate-is-not-required-california", "when-probate-is-required-california", "who-pays-probate-attorney-fees-california"],
        "new_blog": {"title": "California Probate Fees: 2026 Statutory Cost Breakdown", "slug": "how-much-does-probate-cost-california",
                     "target_kw": "california probate fees", "angle": "Walk through §10810 statutory fees with 3 home-value examples ($350K / $450K / $800K), then show the living-trust alternative. CTA to the guide."},
        "landing_page": {"primary_cta": "book", "slug": "/avoid-probate", "headline": "Keep Your Home Out of Probate Court",
                         "sub": "California probate can cost your family $24,000+ and take over a year. A living trust avoids it. Here's how.",
                         "sections": ["The real cost of probate (fee table with $350K/$450K/$650K examples)",
                                      "3 steps to avoid probate: 1) inventory assets 2) create and fund a living trust 3) name successors",
                                      "What happens without a plan (12-18 months, court filings, public record)",
                                      "Why Archangel: 15+ years, 4.8 stars on Google, Apple Valley office",
                                      "Lead magnet form + Book a Consultation button"]},
        "lead_magnet": {"title": "The California Probate-Avoidance Guide", "format": "6-page PDF",
                        "contents": "Probate fee table, 5 assets that skip probate, living-trust funding checklist, 3 family case studies.",
                        "bridge": "Your funding check: if any box on the funding checklist is unchecked, your home may still go through probate. Bring this page to your consultation."},
        "ads": {
            "ad_group": "AV | Avoid Probate",
            "keywords": ["[how to avoid probate in california]", "\"avoid probate california\"", "\"living trust to avoid probate\"",
                         "\"does a trust avoid probate\"", "\"when is probate required in california\"", "[probate attorney victorville]",
                         "\"avoid probate apple valley\""],
            "negatives": ["-cash", "-buy", "-house for sale", "-forms", "-diy", "-free", "-jobs", "-court records search"],
            "headlines": ["Avoid Probate in California", "Probate Could Cost $24,000+", "Keep Your Home Out of Court",
                          "Avoid Probate in 3 Steps", "Living Trust Attorney", "Apple Valley Estate Planning",
                          "Get the Free Probate Guide", "15+ Years | 4.8 Stars", "Protect What You Leave Behind",
                          "Book Your Consultation", "Skip 12-18 Months of Probate", "High Desert Trust Attorneys"],
            "descriptions": ["Probate can take 12-18 months and cost $24K+ on a typical home. A living trust avoids it.",
                             "Download our California Probate-Avoidance Guide. Fees, steps, and a funding checklist.",
                             "15+ years helping High Desert families avoid probate. 4.8 stars on Google.",
                             "Talk to an estate planning attorney in Apple Valley. Book your consultation today."],
            "budget_day": 10,
        },
        "sequence": [
            {"day": 0, "subject": "Your California Probate-Avoidance Guide", "goal": "Deliver PDF + 1-line intro to Victoria"},
            {"day": 2, "subject": "What probate actually costs a High Desert family", "goal": "Fee math on a $450K home; why it comes out of the inheritance"},
            {"day": 5, "subject": "\"We thought a will was enough\"", "goal": "Story: will still goes through probate; trust doesn't"},
            {"day": 8, "subject": "The 3 questions to answer before you build a trust", "goal": "Objection handling: cost, time, complexity"},
            {"day": 10, "subject": "What a consultation with us looks like", "goal": CONSULT_EXPLAINER},
            {"day": 12, "subject": "Should we look at your situation together?", "goal": "Direct consult CTA + " + PROOF_GOAL},
            {"day": 14, "subject": "Last note on probate (for now)", "goal": "Soft close; then move them to the evergreen monthly nurture"},
        ],
    },
    {
        "key": "living-trust",
        "week": 3,
        "dates": "Launch Dec 21",
        "approval_due": "2026-12-09", "launch": "2026-12-21",
        "name": "Living Trust",
        "pain": "People searching \"living trust attorney\" are ready to buy, but we rank 11-32 for these terms. They don't know what a trust costs or whether they need one instead of a will.",
        "hook": "Know exactly what a living trust costs, what's in it, and whether you need one, before you call.",
        "source_blogs": ["what-is-the-best-trust-to-avoid-probate", "do-i-need-a-living-trust-or-a-will-in-california", "how-to-set-up-a-living-trust-in-san-diego-california"],
        "new_blog": {"title": "Living Trust vs. Will in California: Which Do You Actually Need?", "slug": "living-trust-vs-will-california",
                     "target_kw": "living trust vs will california", "angle": "Side-by-side table (cost, probate, privacy, incapacity). Decision checklist. CTA to the checklist download."},
        "landing_page": {"primary_cta": "book", "slug": "/living-trust", "headline": "Your Living Trust, Done Right",
                         "sub": "Avoid probate, protect your family, and keep your affairs private, with a firm that has done this for more than 15 years.",
                         "sections": ["Trust vs will comparison table", "What's included: trust, pour-over will, POA, healthcare directive",
                                      "The process in 3 steps (consult, draft and sign, fund)", "FAQs: cost, timing, \"do I have enough assets?\"",
                                      "Reviews + Book a Consultation"]},
        "lead_magnet": {"title": "Living Trust vs. Will: The 10-Minute Checklist", "format": "2-page PDF",
                        "contents": "10 yes/no questions that tell you if you need a trust, plus a document checklist to bring to your consult.",
                        "bridge": "Your score: 3 or more 'yes' answers usually means a living trust fits better than a will alone. Bring this checklist and the document list to your consultation."},
        "ads": {
            "ad_group": "AV | Living Trust",
            "keywords": ["[living trust attorney]", "\"living trust attorney near me\"", "\"living trust lawyer\"", "[living trust near me]",
                         "\"california living trust attorney\"", "\"living trust victorville\"", "\"living trust apple valley\""],
            "negatives": ["-diy", "-template", "-free", "-online", "-legalzoom", "-forms", "-pdf", "-jobs"],
            "headlines": ["Living Trust Attorney", "Avoid Probate With a Trust", "Trust or Will? Find Out Fast",
                          "Apple Valley Trust Attorney", "Get the 10-Minute Checklist", "15+ Years | 4.8 Stars",
                          "Protect Your Family's Home", "Book Your Consultation", "Trusts, Wills & POAs",
                          "Local High Desert Attorney", "Keep Your Estate Private", "Your Trust, Done Right"],
            "descriptions": ["A living trust avoids probate, protects your family, and keeps your affairs private.",
                             "Not sure if you need a trust or a will? Take our 10-minute checklist and find out.",
                             "Trust, pour-over will, power of attorney and healthcare directive. One plan.",
                             "Apple Valley estate planning attorney with 15+ years experience. Book today."],
            "budget_day": 10,
        },
        "sequence": [
            {"day": 0, "subject": "Your Living Trust vs. Will checklist", "goal": "Deliver PDF + how to score it"},
            {"day": 2, "subject": "What actually goes into a living trust", "goal": "Explain the 4-document package"},
            {"day": 5, "subject": "The step most trusts skip (and why it matters)", "goal": "Funding the trust; DIY failure mode"},
            {"day": 8, "subject": "What does a living trust cost?", "goal": "Cost framing vs probate cost (link to Avoid Probate LP)"},
            {"day": 11, "subject": "What a consultation with us looks like", "goal": CONSULT_EXPLAINER + " Include the document checklist from the guide."},
            {"day": 13, "subject": "Ready to get yours started?", "goal": "Consult CTA + " + PROOF_GOAL},
            {"day": 15, "subject": "What's holding up your trust?", "goal": "Reply-to-engage: \"What's holding you back?\" Then move them to the evergreen monthly nurture"},
        ],
    },
    {
        "key": "privacy",
        "week": 4,
        "dates": "Launch Jan 6",
        "approval_due": "2026-12-11", "launch": "2027-01-06",
        "name": "Keep It Private",
        "pain": "Probate files are public. Anyone can look up what you owned, what you owed, and who inherited. Scammers and \"we buy houses\" investors do.",
        "hook": "A trust keeps your family's business out of public court records.",
        "source_blogs": ["are-probate-records-public-california"],
        "new_blog": {"title": "Are Trusts Public Record in California? (And Why It Matters)", "slug": "are-trusts-public-record-california",
                     "target_kw": "are trusts public record in california", "angle": "Contrast probate's public file with a private trust. Real examples of what's visible. CTA to the privacy checklist."},
        "landing_page": {"primary_cta": "guide", "slug": "/keep-it-private", "headline": "Keep Your Family's Affairs Out of Public Record",
                         "sub": "Probate files are public: assets, debts, heirs. A living trust keeps it private.",
                         "sections": ["What a probate file reveals (example redacted docket)", "Who reads them: investors, scammers, estranged relatives",
                                      "How a trust keeps it private", "Checklist download + Book a Consultation"]},
        "lead_magnet": {"title": "The Estate Privacy Checklist", "format": "1-page PDF",
                        "contents": "8 things that become public in probate and the document that keeps each private.",
                        "bridge": "Count your 'public' items: 3 or more means your family's details would end up in a court file anyone can read. A consultation shows which documents keep each one private."},
        "ads": {
            "ad_group": "AV | Privacy",
            "keywords": ["\"are probate records public\"", "\"are wills public record\"", "\"keep estate private\"",
                         "\"are trusts public record\"", "\"private estate planning\""],
            "negatives": ["-search", "-lookup", "-find", "-court records", "-genealogy", "-free"],
            "headlines": ["Probate Records Are Public", "Keep Your Estate Private", "A Trust Stays Private",
                          "Protect Your Family's Privacy", "Get the Privacy Checklist", "Apple Valley Trust Attorney",
                          "15+ Years | 4.8 Stars", "Book Your Consultation", "Avoid Public Probate Court"],
            "descriptions": ["Probate files show your assets, debts and heirs to anyone who looks. A trust doesn't.",
                             "Download the Estate Privacy Checklist: 8 things that go public in probate.",
                             "High Desert estate planning attorney. Living trusts that keep your affairs private."],
            "budget_day": 5,
        },
        "sequence": [
            {"day": 0, "subject": "Your Estate Privacy Checklist", "goal": "Deliver PDF"},
            {"day": 3, "subject": "What a stranger can learn from a probate file", "goal": "Concrete, clearly labeled hypothetical example (never a real family's file)"},
            {"day": 6, "subject": "Wills are public. Trusts aren't.", "goal": "Explain the difference simply"},
            {"day": 8, "subject": "What a consultation with us looks like", "goal": CONSULT_EXPLAINER},
            {"day": 10, "subject": "Protecting your family's privacy", "goal": "Consult CTA + " + PROOF_GOAL},
            {"day": 14, "subject": "One more thing about privacy", "goal": "Soft close; then move them to the evergreen monthly nurture"},
        ],
    },
    {
        "key": "new-year",
        "week": 1,  # moved up at Chris's suggestion: year-end timing matters most for this one
        "dates": "Launch Dec 9",
        "approval_due": "2026-12-02", "launch": "2026-12-09",
        "name": "Plan Before 2027",
        "pain": "\"When should I start estate planning?\" is a top question (800+ impressions). The holidays bring families together and these conversations come up. Most people put it off.",
        "hook": "Start 2027 with your estate plan done.",
        "source_blogs": ["when-to-start-estate-planning", "estate-planning-checklist", "what-are-common-estate-planning-mistakes"],
        "new_blog": {"title": "5 Estate Planning Moves to Make Before the New Year", "slug": "estate-planning-before-new-year",
                     "target_kw": "when to start estate planning", "angle": "Year-end checklist: beneficiaries, trust funding, guardians, POA, family talk over the holidays. CTA to the 2027 checklist."},
        "landing_page": {"primary_cta": "guide", "slug": "/plan-for-2027", "headline": "Start 2027 With Your Estate Plan Done",
                         "sub": "Book in December and we'll have your plan drafted in the new year.",
                         "sections": ["Why now: family time, tax year, health changes", "The 2027 checklist preview",
                                      "What's in a complete plan", "Limited January signing slots + Book a Consultation"]},
        "lead_magnet": {"title": "The 2027 Estate Planning Checklist", "format": "2-page PDF",
                        "contents": "12-item checklist + a holiday family-conversation guide.",
                        "bridge": "Any item you marked 'not sure' is exactly what we cover in a consultation. Bring this checklist with you."},
        "ads": {
            "ad_group": "AV | Plan Before 2027",
            "keywords": ["\"when to start estate planning\"", "\"estate planning checklist\"", "\"estate planning attorney near me\"",
                         "\"estate planning apple valley\"", "\"will and trust attorney\""],
            "negatives": ["-free", "-template", "-diy", "-jobs", "-course"],
            "headlines": ["Start 2027 With a Plan", "Estate Planning Checklist", "Plan Before the New Year",
                          "Apple Valley Estate Planning", "Wills, Trusts & POAs", "15+ Years | 4.8 Stars",
                          "Book Your Consultation", "January Signing Slots Open", "Protect Your Family in 2027",
                          "Keep Your Home Out of Probate", "Name Guardians for Your Kids", "Flat-Fee Estate Plans",
                          "Serving Victorville & Hesperia", "Will or Trust? We'll Explain", "Don't Leave a Mess for Family"],
            "descriptions": ["Get the 2027 Estate Planning Checklist: 12 steps to protect your family this year.",
                             "Book in December, sign in January. Apple Valley estate planning attorney, 15+ years.",
                             "Wills, living trusts, POAs and healthcare directives, explained in plain language.",
                             "Flat-fee plans, and we fund your trust so your home actually stays out of probate."],
            "budget_day": 20,
            "end": "2026-12-31",  # the offer is "book in December"
        },
        "sequence": [
            {"day": 0, "subject": "Your 2027 Estate Planning Checklist", "goal": "Deliver PDF"},
            {"day": 2, "subject": "A holiday conversation worth having", "goal": "Family conversation guide"},
            {"day": 6, "subject": "The 3 most common estate planning mistakes", "goal": "Link to blog; build urgency"},
            {"day": 8, "subject": "What a consultation with us looks like", "goal": CONSULT_EXPLAINER},
            {"day": 10, "subject": "January signing slots", "goal": "Scarcity + consult CTA"},
            {"day": 12, "subject": "What families tell us afterward", "goal": PROOF_GOAL},
            {"day": 14, "subject": "Happy New Year from Archangel", "goal": "Soft close; then move them to the evergreen monthly nurture"},
        ],
    },
]

CAMPAIGNS = sorted(_CAMPAIGNS, key=lambda c: c["week"])

# Week 0 (Nov 23-27): site fixes happen in the Aspen builder, so each task carries a prompt
# for the Aspen agent.
WEEK0_TASKS = [
    ("w0-send", "Email all 4 blog drafts to Victoria & Chris (Timeline → Email drafts to Victoria & Chris)", None),
    ("w0-ga4", "Add the calendly_booked GA4 event (GA4 tag itself is fine)", """Please add one GA4 event to archangeltrust.com. The GA4 tag G-X5TNYWXNXM is correct and already loads on every page, so leave it and the existing page_view, form_submit and phone_click events as they are.

1. When an embedded Calendly booking completes (the calendly.event_scheduled window message), send a GA4 event named calendly_booked through the same gtag helper the site already uses for form_submit, with a page_path parameter for the page it happened on.
2. Fire it once per booking, not on every Calendly message.
3. Tell me which pages have a Calendly embed or link, so I know where bookings can be tracked."""),
    ("w0-ads-tag", "Install the Google Ads conversion tag", """Please add Google Ads conversion tracking to archangeltrust.com. There is currently no Google Ads (AW-) tag on the site.

1. Add the Google Ads global site tag (AW-<our Google Ads ID>; I'll paste it here) site-wide, alongside the GA4 tag.
2. Fire a conversion event when: (a) any consultation/lead form is submitted successfully, and (b) a Calendly booking completes (calendly.event_scheduled message).
3. Pass the gclid through: store the gclid URL parameter in a first-party cookie for 90 days, and add it to Calendly links as utm_content and to forms as a hidden 'gclid' field.
4. Tell me the conversion labels you set up so I can match them in Google Ads."""),
    ("w0-dedupe", "Consolidate the duplicate probate posts", """Please consolidate these overlapping blog posts on archangeltrust.com into one. Keep /blog/when-probate-is-not-required-california and set up permanent 301 redirects to it from:
- /blog/when-probate-is-not-needed
- /blog/when-probate-is-needed-california
- /blog/when-probate-is-necessary-california
- /blog/when-probate-is-required-california

Before redirecting, move any unique, useful sections from those posts into the kept post (no duplicate paragraphs). Update internal links that point at the old URLs. Tell me when the redirects are live."""),
    ("w0-clio", "Re-auth Clio (bookings last synced Sep 24) so campaign bookings show here", None),
    ("w0-aspen", "Agree with the Aspen agent: one email sequence per campaign, triggered by contact property campaign=<key>", None),
]

CAMPAIGN_TASK_TEMPLATE = [
    # (id, text, unlocked only after both owners approve the blog)
    ("strategy", "Read the campaign plan: problem, promise, what we'll build", False),
    ("send", "Send the blog draft to Victoria & Chris (one email for all four, from the Timeline)", False),
    ("approved", "Victoria approved the blog (updates automatically)", False),
    ("reconcile", "Bring the landing page, ad copy, guide and emails in line with the approved blog (figures, process, consequences)", True),
    ("blog-live", "Aspen agent: publish the approved blog (copy the prompt)", True),
    ("magnet", "Aspen agent: create the guide PDF from the approved blog (Guide & materials tab)", True),
    ("lp", "Aspen agent: build the landing page (copy the prompt)", True),
    ("aspen", "Aspen: build the email sequence from the approved blog, then test with a seed email", True),
    ("ads", "Google Ads: approve the drafted campaign (budget, dates, locations, keywords, ad, extras); created paused", True),
    ("qa", "QA: submit a test lead and confirm it shows in Aspen + here, and that conversions fire", True),
    ("launch", "Turn on the campaign, take the landing page off noindex", True),
    ("review", "Day-7 review: search terms, negatives, CTR, landing page conversion rate; log metrics", True),
]


def campaign_tasks(key):
    return [(f"{key}-{tid}", text.replace("<key>", key), gated) for tid, text, gated in CAMPAIGN_TASK_TEMPLATE]


def all_task_keys():
    keys = [k for k, _, _ in WEEK0_TASKS]
    for c in CAMPAIGNS:
        keys += [k for k, _, _ in campaign_tasks(c["key"])]
    return keys


CAMPAIGN_KEYS = {c["key"] for c in CAMPAIGNS}

TARGETS = {"lp_cvr": 0.10, "lead_to_booking": 0.15, "monthly_bookings": 40}
