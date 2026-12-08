"""Copy-ready prompts for the Aspen agent, which builds and edits archangeltrust.com.

Once a campaign's blog is approved by the owners it is the master document: every
prompt that builds campaign assets embeds it and tells Aspen to take figures,
process steps and consequences from it and nowhere else.
"""

import re

import roadmap_plan as plan


def _plain(html):
    text = re.sub(r"</(p|li|h2|h3)>", "\n", html or "")
    text = re.sub(r"<h2[^>]*>", "\n## ", text)
    text = re.sub(r"<h3[^>]*>", "\n### ", text)
    text = re.sub(r"<li[^>]*>", "- ", text)
    text = re.sub(r"<[^>]+>", "", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def _master_block(master):
    if not master:
        return ("SOURCE OF TRUTH: not approved yet. Don't build this page until the blog below is approved by "
                "the owners; this prompt will be regenerated with the approved text.")
    return (f"SOURCE OF TRUTH: the blog below was approved by the owners. It is the master document. "
            f"Every figure, fee, timeline, legal step and consequence on this page must match it exactly. "
            f"If the page outline below conflicts with the approved blog, the blog wins. Don't add facts that "
            f"aren't in it.\n\n=== APPROVED BLOG: {master.title} ===\n{_plain(master.body_html)}\n=== END APPROVED BLOG ===")


def landing_page(c, master=None):
    lp, lm = c["landing_page"], c["lead_magnet"]
    utm = f"utm_source=google&utm_medium=cpc&utm_campaign={c['key']}"
    sections = "\n".join(f"{i}. {s}" for i, s in enumerate(lp["sections"], 1))
    headlines = ", ".join(f'"{h}"' for h in c["ads"]["headlines"][:4])
    booking = f"{plan.BOOKING_URL}?{utm}"
    if lp.get("primary_cta") == "book":
        hero_buttons = f"""- Primary button: "Book Your Consultation" → {booking}
- Secondary button: "Get {lm['title']}" (scrolls to the form)
- These visitors searched for an attorney, so booking comes first. Put the guide form under the fold with a short \
"Not ready to book? Get the guide instead" heading."""
    else:
        hero_buttons = f"""- Primary button: "Get {lm['title']}" (scrolls to the form)
- Secondary button: "Schedule a Consultation" → {booking}"""
    thank_you = f"""{booking}&name={{name}}&email={{email}}"""
    return f"""Please build a new landing page on archangeltrust.com for our "{c['name']}" Google Ads campaign.

URL: {plan.SITE}{lp['slug']}
Status: set to noindex and leave it out of the main navigation until I confirm launch ({c['launch']}).

DESIGN: Match our existing service pages exactly, using /services/living-trusts as the template: same header, footer, \
Manrope font, colors, button style, spacing and mobile layout. Remove the main navigation menu from this page (keep the \
logo and phone number) so visitors stay focused on the offer. Must load fast and look right on a phone first.

MESSAGE MATCH: People arrive from ads saying things like {headlines}. The headline must repeat that promise.

HERO
- H1: {lp['headline']}
- Subhead: {lp['sub']}
{hero_buttons}
- Tap-to-call line under the buttons: "Prefer to talk? Call {plan.OFFICE_PHONE}" as a tel:{plan.OFFICE_PHONE_TEL} link that \
fires GA4 event phone_click.
- Trust line under the buttons: "15+ years · 4.8 stars on Google · Apple Valley office"

PAGE SECTIONS (top to bottom)
{sections}

LEAD FORM ({'below the fold, and repeated at the bottom' if lp.get('primary_cta') == 'book' else 'in the hero on desktop, directly under it on mobile, and repeat at the bottom'})
- Heading: "Get {lm['title']}" ({lm['format']})
- Beside the form: a cover mockup of the guide and 3-5 "What's inside" bullets drawn from: {lm['contents']}
- Fields: Name, Email, Phone. Under the phone field: "Add your phone if you'd like a call from our office (optional)".
- Button: "Send me the guide" (not "Submit"). Disable it and show a loading state while sending; show a clear error \
message if the send fails. Validate the email inline and suggest a fix for obvious typos (gmial.com, yaho.com).
- Under the button: "We'll email it to you. No spam; unsubscribe anytime. We never share your information."
- Hidden field: campaign = {c['key']} (also capture gclid and utm_* from the URL into hidden fields)
- On submit: POST the form to our dashboard webhook {plan.DASHBOARD_URL}/webhook/lead-magnet (JSON, fields as named above) \
so the lead goes to Aspen tagged campaign={c['key']}.
- Fire GA4 event form_submit (form_name="{c['key']}") and the Google Ads conversion on success.

THANK-YOU STATE (replaces the form after a successful submit; also serve it at {lp['slug']}/thank-you, noindex)
1. "Your guide is on its way. Download it now:" with the link {plan.SITE}/guides/{c['key']}.pdf
2. Heading: "Want us to look at your situation?" and 3 short bullets on what a consultation is: about an hour with \
Victoria P. Martin; in the Apple Valley office or by video; you leave knowing what you need. No prices, never "free".
3. Button "Choose a consultation time" → {thank_you}, filling name and email from the form they just submitted.
4. "Prefer to talk? Call {plan.OFFICE_PHONE}" as a tel:{plan.OFFICE_PHONE_TEL} link (fires phone_click).

COPY RULES
- Firm name: {plan.FIRM_NAME}. Attorney: Victoria P. Martin.
- Never say "free consultation". Use "Schedule a Consultation" or "Book Your Consultation". (The guide is free; you can say that.)
- Don't quote what we charge for a trust.
- Plain, warm language for California homeowners and families. Short paragraphs, scannable.

SEO / TRACKING
- Title tag: {lp['headline']} | {plan.FIRM_NAME}
- Meta description: {lp['sub'][:155]}
- GA4 + Google Ads tags must be on this page.
- Link to the supporting blog post once it's live: /blog/{(master.slug if master else c['new_blog']['slug'])}

{_master_block(master)}

When it's built, send me the preview link and a screenshot of the mobile view."""


def publish_blog(c, draft):
    return f"""Please publish this approved blog post on archangeltrust.com/blog. It was approved by the owners, \
so publish the text exactly as written (fix formatting only, no wording changes).

- URL: /blog/{draft.slug}
- Title (H1): {draft.title}
- Meta description: {draft.meta_description}
- Author: {plan.FIRM_NAME}
- Category: {'Estate Planning' if c['key'] != 'avoid-probate' else 'Probate & Estate Planning'}
- Keep every internal link as written. The links to {c['landing_page']['slug']} go to a campaign landing page.
- Add a callout box after the 2nd section and at the end: "Get {c['lead_magnet']['title']}" → {c['landing_page']['slug']}
- Also add that same callout to these existing posts: {', '.join('/blog/' + s for s in c['source_blogs'])}

=== POST BODY (HTML) ===
{draft.body_html}
=== END ==="""


def lead_magnet_pdf(c, master=None):
    lm = c["lead_magnet"]
    utm = f"utm_source=guide&utm_medium=pdf&utm_campaign={c['key']}"
    return f"""Please create a downloadable PDF for our "{c['name']}" campaign: {lm['title']}.

FORMAT: {lm['format']}, US Letter, designed to read well on a phone screen and to print cleanly in black and white.
CONTENTS: {lm['contents']}

STRUCTURE
- Cover (for a guide of 1-2 pages, a title band at the top of page 1 instead): the title, a one-line promise ("{c['hook']}"), our logo, and "Prepared by {plan.FIRM_NAME}".
- Body: the contents above, as scannable sections with headings, short paragraphs, tables and checkboxes where they fit.
- Second-to-last page, "What your answers mean": {lm.get('bridge', 'a short page that turns the reader\'s answers into a clear next step')}
- Last page: "Ready to put this in place?" with a short paragraph, a "Schedule a Consultation" button linking to \
{plan.BOOKING_URL}?{utm}, our phone number, the Apple Valley office address and archangeltrust.com.
- Footer on every page: {plan.FIRM_NAME} · archangeltrust.com · page number.
- Small print at the end: "This guide is general information about California law, not legal advice for your situation."

DESIGN: Match archangeltrust.com (same logo, Manrope font, colors and button style as /services/living-trusts). Clean, \
plenty of white space, no stock photos of gavels or courtrooms.

RULES
- Every figure, fee, deadline and legal step must come from the approved blog below. Don't add facts that aren't in it.
- Any family example is a clearly labeled hypothetical ("Example: a couple with a $450,000 home..."), never presented \
as a real client.
- Never say "free consultation". Don't quote what we charge.

DELIVERY: Host the PDF on the site at {plan.SITE}/guides/{c['key']}.pdf (not linked from the main navigation). That \
link is used on the {c['landing_page']['slug']} thank-you message and in the Day 0 email of the "{c['name']}" sequence. \
Send me the PDF to review before anything links to it.

{_master_block(master).replace('this page', 'this guide').replace("build this page", "create this guide")}"""


def supporting_materials(c, master=None):
    lm = c["lead_magnet"]
    blog_slug = master.slug if master else c["new_blog"]["slug"]
    return f"""Please create the supporting materials for our "{c['name']}" campaign. Use the same look as \
{lm['title']} (the campaign's guide PDF) and archangeltrust.com, so everything reads as one campaign.

1. EMAIL HEADER: a 600x200 banner for the top of every email in the "{c['name']}" sequence, with the guide title \
and our logo. Light enough to read in dark-mode inboxes.
2. GOOGLE BUSINESS PROFILE POST (Apple Valley profile): a 1200x900 image plus 80-120 words of post copy based on \
the blog's main point, with a "Learn more" button linking to {plan.SITE}/blog/{blog_slug}.
3. SOCIAL POST: a 1080x1080 image and a short caption (under 60 words) for Facebook/Instagram sharing the blog \
link {plan.SITE}/blog/{blog_slug}. Headline idea: "{c['hook']}"
4. OFFICE HANDOUT: a one-page printable flyer for the front desk with the guide's top 3 takeaways and a QR code \
to {plan.SITE}{c['landing_page']['slug']}?utm_source=print&utm_medium=flyer&utm_campaign={c['key']}.

Rules: figures and claims come only from the approved blog below. Never say "free consultation" (the guide itself \
is free; you can say that). Don't quote what we charge. Send me everything to review before it's posted or printed.

{_master_block(master).replace('this page', 'these materials').replace("build this page", "create these materials")}"""


EMAIL_RULES = f"""RULES FOR EVERY EMAIL
- One job per email and one primary button. Day 0's button is the guide download. Teaching emails link to the blog \
or guide, with the consultation as a plain P.S. link only. Offer emails use a "Choose a consultation time" button.
- Booking links prefill the reader: {plan.BOOKING_URL}?name={{{{first_name}}}}&email={{{{email}}}}&utm_source=aspen&utm_medium=email&utm_campaign=<campaign>
- Subject line 40-60 characters, plain and specific. No fake "Re:"/"Fwd:", no emoji, no em dashes.
- Preview text 90-140 characters that adds to the subject instead of repeating it. Write one for each email.
- Open with the reason you're writing. No "I hope this finds you well", "just checking in" or "in today's world".
- Avoid "it's not X, it's Y" contrasts, "no X, no Y, no Z" lists and colon reveals. Plain, warm English for families.
- Length: 150-250 words for teaching emails; under 120 for Day 0 and offer emails.
- Sign off as Victoria P. Martin, Attorney, {plan.FIRM_NAME}. Reply-to goes to a monitored firm inbox, never no-reply.
- Footer: {plan.FIRM_NAME}, 16191 Kamana Rd, Suite 202, Apple Valley, CA 92307, {plan.OFFICE_PHONE}, and an unsubscribe link.
- Never say "free consultation". Don't quote what we charge. Family examples are clearly labeled hypotheticals."""


def email_sequence(c, master=None):
    rows = "\n".join(f"- Day {e['day']}: subject \"{e['subject']}\": {e['goal']}" for e in c["sequence"])
    return f"""Please build an automated email sequence for the "{c['name']}" campaign.

Trigger: a contact is created with property campaign = "{c['key']}" (they downloaded {c['lead_magnet']['title']}).
Exit conditions: "Form submitted" (the dashboard sends a form_submitted event when they book a consultation) and unsubscribe.
At the end: add the tag nurture-evergreen so they move to the monthly evergreen sequence.
From: Victoria P. Martin, {plan.FIRM_NAME}.

Emails:
{rows}

The Day 0 email delivers the guide as a link to {plan.SITE}/guides/{c['key']}.pdf (the PDF is created separately; \
check that link works before turning the sequence on). Use the campaign's email header banner at the top of each email.

{EMAIL_RULES.replace('<campaign>', c['key'])}

For each email, send me back: subject, preview text, the primary button (label and link) and the body.

{_master_block(master).replace('this page', 'these emails').replace("build this page", "build these emails")}"""


def evergreen_sequence():
    rows = "\n".join(f"- Month {e['month']}: subject \"{e['subject']}\": {e['goal']}" for e in plan.EVERGREEN_SEQUENCE)
    return f"""Please build one monthly email sequence called "Evergreen nurture" for leads who finished a campaign \
sequence without booking.

Trigger: the tag nurture-evergreen is added (every campaign sequence adds it on its last email).
Cadence: one email a month for 6 months, then the sequence ends.
Exit conditions: "Form submitted" (sent when they book a consultation) and unsubscribe.
From: Victoria P. Martin, {plan.FIRM_NAME}.

Emails:
{rows}

For each email, pick one published post from archangeltrust.com/blog that fits the topic and link it as the main \
button. The consultation goes in a P.S. link only, except the Month 6 email.

{EMAIL_RULES.replace('<campaign>', 'evergreen')}

For each email, send me back: subject, preview text, the primary button (label and link) and the body."""
