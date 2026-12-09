"""Turn a roadmap campaign's ad plan into its own Google Ads search campaign, for Jordan to approve.

Everything (budget, bidding, locations, dates, ad group, keywords, ad, sitelinks, callouts,
call asset) is drafted from roadmap_plan and shown for review first. Two paths:
- editor_csv(): a Google Ads Editor import file (works without the API).
- create()/enable(): the Google Ads API. create() is preceded by a validate_only dry run and
  makes the campaign PAUSED; enable() turns the campaign and its ad group on at launch.
"""

import csv
import io
import re
from datetime import date

import config
import roadmap_plan as plan

ENGLISH = "languageConstants/1000"


def _keyword(raw):
    raw = raw.strip()
    if raw.startswith("[") and raw.endswith("]"):
        return raw[1:-1], "EXACT"
    if raw.startswith('"') and raw.endswith('"'):
        return raw[1:-1], "PHRASE"
    return raw, "BROAD"


def _path(slug):
    words = [w.capitalize() for w in re.split(r"[-/]+", slug) if w]
    out = ""
    for w in words:
        nxt = f"{out}-{w}" if out else w
        if len(nxt) > 15:
            break
        out = nxt
    return out


def spec(c):
    a, shared = c["ads"], plan.ADS_CAMPAIGN
    start = max(date.fromisoformat(c["launch"]), date.today()).isoformat()
    return {
        "campaign": f"AV | {c['name']}",
        "budget_day": a["budget_day"],
        "start": start,
        "end": a.get("end"),
        "bidding": shared["bidding"],
        "cpc_cap": shared["cpc_cap"],
        "bidding_note": shared["bidding_note"],
        "locations": shared["locations"],
        "location_rule": shared["location_rule"],
        "language": shared["language"],
        "networks": shared["networks"],
        "goals": shared["goals"],
        "sitelinks": [{**s, "url": f"{plan.SITE}{s['url']}"} for s in shared["sitelinks"]],
        "callouts": shared["callouts"],
        "call": shared["call"],
        "ad_group": a["ad_group"],
        "keywords": [_keyword(k) for k in a["keywords"]],
        "negatives": [n.lstrip("-").strip() for n in a.get("negatives", [])],
        "headlines": a["headlines"][:15],
        "descriptions": a["descriptions"][:4],
        # ?src=ads: Google cached a stale "destination not working" verdict for the bare
        # /plan-for-2027 URL (Dec 2026); a distinct URL gets a fresh check. Same page.
        "final_url": f"{plan.SITE}{c['landing_page']['slug']}?src=ads",
        "url_suffix": f"utm_source=google&utm_medium=cpc&utm_campaign={c['key']}",
        "path1": _path(c["landing_page"]["slug"]),
    }


def problems(s):
    out = [f'Headline over 30 characters: "{h}" ({len(h)})' for h in s["headlines"] if len(h) > 30]
    out += [f'Description over 90 characters: "{d}" ({len(d)})' for d in s["descriptions"] if len(d) > 90]
    if len(s["headlines"]) < 3:
        out.append("Needs at least 3 headlines")
    if len(s["descriptions"]) < 2:
        out.append("Needs at least 2 descriptions")
    # Jordan, Dec 2026: no fee/pricing language and no promises about what the firm does for a
    # client (e.g. "Flat-Fee Estate Plans", "we fund your trust").
    banned = re.compile(r"free consult|specialist|expert|guarantee|\bbest\b|#1|flat[- ]?fee|"
                        r"\b(our|low|no|fixed|set|one|upfront|transparent) fees?\b|pric|afford|cheap|low[- ]cost|"
                        r"discount|included|\bwe (fund|handle|file|do)\b|fund your trust", re.I)
    ad_text = (s["headlines"] + s["descriptions"] + s["callouts"]
               + [t for x in s["sitelinks"] for t in (x["text"], x["d1"], x["d2"])])
    out += [f'Banned wording: "{t}"' for t in ad_text if banned.search(t)]
    out += [f'Sitelink text over 25 characters: "{x["text"]}"' for x in s["sitelinks"] if len(x["text"]) > 25]
    out += [f'Sitelink line over 35 characters: "{t}"' for x in s["sitelinks"] for t in (x["d1"], x["d2"]) if len(t) > 35]
    out += [f'Callout over 25 characters: "{t}"' for t in s["callouts"] if len(t) > 25]
    if s["end"] and s["end"] < s["start"]:
        out.append(f"End date {s['end']} is before the start date {s['start']}")
    return out


def editor_csv(c):
    """Google Ads Editor import: Account > Import > From file. The campaign is Paused."""
    s = spec(c)
    cols = (["Campaign", "Campaign Type", "Networks", "Budget", "Budget type", "Bid Strategy Type",
             "Max CPC Bid Limit", "Campaign Status", "Start Date", "End Date", "Final URL suffix", "Language", "Location",
             "Ad group", "Ad group status", "Keyword", "Criterion Type", "Ad type"]
            + [f"Headline {i}" for i in range(1, 16)] + [f"Description {i}" for i in range(1, 5)]
            + ["Path 1", "Final URL", "Sitelink text", "Description line 1", "Description line 2",
               "Callout text", "Phone number", "Country of phone", "Status"])
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=cols)
    w.writeheader()
    camp = {"Campaign": s["campaign"]}
    w.writerow({**camp, "Campaign Type": "Search", "Networks": "Google search", "Budget": f"{s['budget_day']:.2f}",
                "Budget type": "Daily", "Bid Strategy Type": "Maximize clicks", "Max CPC Bid Limit": f"{s['cpc_cap']:.2f}",
                "Campaign Status": "Paused", "Start Date": s["start"], "End Date": s["end"] or "", "Final URL suffix": s["url_suffix"],
                "Language": "en"})
    for loc in s["locations"]:
        w.writerow({**camp, "Location": f"{loc}, United States"})
    for x in s["sitelinks"]:
        w.writerow({**camp, "Sitelink text": x["text"], "Description line 1": x["d1"], "Description line 2": x["d2"],
                    "Final URL": x["url"], "Status": "Enabled"})
    for t in s["callouts"]:
        w.writerow({**camp, "Callout text": t, "Status": "Enabled"})
    w.writerow({**camp, "Phone number": s["call"], "Country of phone": "US", "Status": "Enabled"})
    base = {**camp, "Ad group": s["ad_group"]}
    w.writerow({**base, "Ad group status": "Enabled"})
    for text, match in s["keywords"]:
        w.writerow({**base, "Keyword": text, "Criterion Type": match.capitalize(), "Status": "Enabled"})
    for text in s["negatives"]:
        w.writerow({**base, "Keyword": text, "Criterion Type": "Negative Broad"})
    ad = {**base, "Ad type": "Responsive search ad", "Path 1": s["path1"], "Final URL": s["final_url"], "Status": "Enabled"}
    ad.update({f"Headline {i}": h for i, h in enumerate(s["headlines"], 1)})
    ad.update({f"Description {i}": d for i, d in enumerate(s["descriptions"], 1)})
    w.writerow(ad)
    return buf.getvalue()


# ── Google Ads API ──────────────────────────────────────────────────────────────

def _client():
    from connectors.google_ads_api_connector import _get_client
    return _get_client()


def _geo_targets(client, names):
    """Resolve place names to geo target constants, failing loudly on any that don't match."""
    req = client.get_type("SuggestGeoTargetConstantsRequest")
    req.locale = "en"
    req.country_code = "US"
    req.location_names.names.extend(names)
    resp = client.get_service("GeoTargetConstantService").suggest_geo_target_constants(request=req)
    by_canonical = {sg.geo_target_constant.canonical_name.lower(): sg.geo_target_constant.resource_name
                    for sg in resp.geo_target_constant_suggestions}
    found, missing = [], []
    for name in names:
        canonical = ",".join(p.strip() for p in name.split(",")).lower() + ",united states"
        match = by_canonical.get(canonical)
        (found if match else missing).append(match or name)
    if missing:
        raise ValueError("Google Ads couldn't find these locations: " + ", ".join(missing))
    return found


def _op(client):
    return client.get_type("MutateOperation")


def _operations(client, s):
    cid = config.GOOGLE_ADS_CUSTOMER_ID
    e = client.enums
    budget_res = client.get_service("CampaignBudgetService").campaign_budget_path(cid, "-1")
    camp_res = client.get_service("CampaignService").campaign_path(cid, "-2")
    ag_res = client.get_service("AdGroupService").ad_group_path(cid, "-3")
    asset_path = client.get_service("AssetService").asset_path
    ops = []

    op = _op(client)
    b = op.campaign_budget_operation.create
    b.resource_name = budget_res
    b.name = f"{s['campaign']} budget"
    b.amount_micros = int(s["budget_day"] * 1_000_000)
    b.delivery_method = e.BudgetDeliveryMethodEnum.STANDARD
    b.explicitly_shared = False
    ops.append(op)

    op = _op(client)
    cp = op.campaign_operation.create
    cp.resource_name = camp_res
    cp.name = s["campaign"]
    cp.status = e.CampaignStatusEnum.PAUSED
    cp.advertising_channel_type = e.AdvertisingChannelTypeEnum.SEARCH
    cp.campaign_budget = budget_res
    cp.final_url_suffix = s["url_suffix"]
    cp.target_spend.cpc_bid_ceiling_micros = int(s["cpc_cap"] * 1_000_000)
    cp.network_settings.target_google_search = True
    cp.network_settings.target_search_network = False
    cp.network_settings.target_content_network = False
    cp.network_settings.target_partner_search_network = False
    cp.geo_target_type_setting.positive_geo_target_type = e.PositiveGeoTargetTypeEnum.PRESENCE
    cp.contains_eu_political_advertising = e.EuPoliticalAdvertisingStatusEnum.DOES_NOT_CONTAIN_EU_POLITICAL_ADVERTISING
    cp.start_date_time = f"{s['start']} 00:00:00"
    if s["end"]:
        cp.end_date_time = f"{s['end']} 23:59:59"
    ops.append(op)

    for geo in _geo_targets(client, s["locations"]):
        op = _op(client)
        cc = op.campaign_criterion_operation.create
        cc.campaign = camp_res
        cc.location.geo_target_constant = geo
        ops.append(op)
    op = _op(client)
    cc = op.campaign_criterion_operation.create
    cc.campaign = camp_res
    cc.language.language_constant = ENGLISH
    ops.append(op)

    assets = ([("SITELINK", x) for x in s["sitelinks"]] + [("CALLOUT", t) for t in s["callouts"]]
              + [("CALL", s["call"])])
    for n, (field, data) in enumerate(assets):
        res = asset_path(cid, str(-10 - n))
        op = _op(client)
        a = op.asset_operation.create
        a.resource_name = res
        if field == "SITELINK":
            a.final_urls.append(data["url"])
            a.sitelink_asset.link_text = data["text"]
            a.sitelink_asset.description1 = data["d1"]
            a.sitelink_asset.description2 = data["d2"]
        elif field == "CALLOUT":
            a.callout_asset.callout_text = data
        else:
            a.call_asset.country_code = "US"
            a.call_asset.phone_number = data
        ops.append(op)
        op = _op(client)
        link = op.campaign_asset_operation.create
        link.campaign = camp_res
        link.asset = res
        link.field_type = getattr(e.AssetFieldTypeEnum, field)
        ops.append(op)

    op = _op(client)
    ag = op.ad_group_operation.create
    ag.resource_name = ag_res
    ag.name = s["ad_group"]
    ag.campaign = camp_res
    ag.status = e.AdGroupStatusEnum.ENABLED  # the campaign is paused, so nothing serves
    ag.type_ = e.AdGroupTypeEnum.SEARCH_STANDARD
    ops.append(op)

    for text, match in s["keywords"]:
        op = _op(client)
        crit = op.ad_group_criterion_operation.create
        crit.ad_group = ag_res
        crit.status = e.AdGroupCriterionStatusEnum.ENABLED
        crit.keyword.text = text
        crit.keyword.match_type = getattr(e.KeywordMatchTypeEnum, match)
        ops.append(op)

    for text in s["negatives"]:
        op = _op(client)
        crit = op.ad_group_criterion_operation.create
        crit.ad_group = ag_res
        crit.negative = True
        crit.keyword.text = text
        crit.keyword.match_type = e.KeywordMatchTypeEnum.BROAD
        ops.append(op)

    op = _op(client)
    aga = op.ad_group_ad_operation.create
    aga.ad_group = ag_res
    aga.status = e.AdGroupAdStatusEnum.ENABLED
    aga.ad.final_urls.append(s["final_url"])
    rsa = aga.ad.responsive_search_ad
    rsa.path1 = s["path1"]
    for h in s["headlines"]:
        asset = client.get_type("AdTextAsset")
        asset.text = h
        rsa.headlines.append(asset)
    for d in s["descriptions"]:
        asset = client.get_type("AdTextAsset")
        asset.text = d
        rsa.descriptions.append(asset)
    ops.append(op)
    return ops


def _mutate(client, ops, validate_only):
    req = client.get_type("MutateGoogleAdsRequest")
    req.customer_id = config.GOOGLE_ADS_CUSTOMER_ID
    req.mutate_operations.extend(ops)
    req.validate_only = validate_only
    return client.get_service("GoogleAdsService").mutate(request=req)


def _describe_op(op):
    """Name the piece of the campaign a mutate operation creates, for error messages."""
    kind = type(op).pb(op).WhichOneof("operation")
    if kind == "asset_operation":
        a = op.asset_operation.create
        if a.sitelink_asset.link_text:
            return f'sitelink "{a.sitelink_asset.link_text}"'
        if a.callout_asset.callout_text:
            return f'callout "{a.callout_asset.callout_text}"'
        return f'call button {a.call_asset.phone_number}'
    if kind == "ad_group_criterion_operation":
        k = op.ad_group_criterion_operation.create.keyword
        return f'{"negative " if op.ad_group_criterion_operation.create.negative else ""}keyword "{k.text}"'
    if kind == "ad_group_ad_operation":
        return "the ad (headlines/descriptions)"
    return kind.replace("_operation", "").replace("_", " ")


def _error_text(exc, ops=None):
    failure = getattr(exc, "failure", None)
    if failure is None:
        return str(exc)[:500]
    parts = []
    for e in failure.errors:
        where = ""
        for el in e.location.field_path_elements:
            if el.field_name == "mutate_operations" and ops is not None and el.index < len(ops):
                where = _describe_op(ops[el.index])
        topics = []
        for t in e.details.policy_finding_details.policy_topic_entries:
            texts = [x for ev in t.evidences for x in ev.text_list.texts]
            for ev in t.evidences:
                d = ev.destination_not_working
                if d.expanded_url or d.last_checked_date_time:
                    bits = [d.expanded_url, f"device {d.device.name.lower()}" if d.device else "",
                            f"HTTP {d.http_error_code}" if d.http_error_code else "",
                            f"DNS {d.dns_error_type.name.lower()}" if d.dns_error_type else "",
                            f"last checked {d.last_checked_date_time}" if d.last_checked_date_time else ""]
                    texts.append(" · ".join(b for b in bits if b))
            topics.append(f'{t.topic} ({t.type_.name.lower()})' + (f' triggered by "{", ".join(texts)}"' if texts else ""))
        pv = e.details.policy_violation_details
        if pv.key.policy_name:
            topics.append(f'{pv.key.policy_name} triggered by "{pv.key.violating_text}"')
        msg = e.message
        if topics:
            msg += " Policy: " + "; ".join(topics) + "."
        parts.append(f"{where}: {msg}" if where else msg)
    return " | ".join(dict.fromkeys(parts))[:900]


def dry_run(c):
    """Ask Google to check everything without creating anything."""
    s = spec(c)
    if problems(s):
        return {"ok": False, "error": "Fix these first: " + "; ".join(problems(s))}
    try:
        client = _client()
        ops = _operations(client, s)
        _mutate(client, ops, validate_only=True)
        return {"ok": True}
    except Exception as e:
        return {"ok": False, "error": _error_text(e, locals().get("ops"))}


def create(c):
    """Create the whole campaign. The campaign is PAUSED."""
    check = dry_run(c)
    if not check["ok"]:
        return check
    try:
        client = _client()
        ops = _operations(client, spec(c))
        resp = _mutate(client, ops, validate_only=False)
        out = {"ok": True}
        for r in resp.mutate_operation_responses:
            if r.campaign_result.resource_name and "campaign" not in out:
                out["campaign"] = r.campaign_result.resource_name
            if r.ad_group_result.resource_name and "ad_group" not in out:
                out["ad_group"] = r.ad_group_result.resource_name
        return out
    except Exception as e:
        return {"ok": False, "error": _error_text(e, locals().get("ops"))}


def enable(campaign_resource, ad_group_resource):
    """Turn on the campaign and its ad group."""
    from google.api_core import protobuf_helpers
    try:
        client = _client()
        cid = config.GOOGLE_ADS_CUSTOMER_ID
        if campaign_resource:
            op = client.get_type("CampaignOperation")
            op.update.resource_name = campaign_resource
            op.update.status = client.enums.CampaignStatusEnum.ENABLED
            client.copy_from(op.update_mask, protobuf_helpers.field_mask(None, op.update._pb))
            client.get_service("CampaignService").mutate_campaigns(customer_id=cid, operations=[op])
        op = client.get_type("AdGroupOperation")
        op.update.resource_name = ad_group_resource
        op.update.status = client.enums.AdGroupStatusEnum.ENABLED
        client.copy_from(op.update_mask, protobuf_helpers.field_mask(None, op.update._pb))
        client.get_service("AdGroupService").mutate_ad_groups(customer_id=cid, operations=[op])
        return {"ok": True}
    except Exception as e:
        return {"ok": False, "error": _error_text(e)}
