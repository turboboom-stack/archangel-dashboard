"""Turn a roadmap campaign's ad plan into a Google Ads ad group, for Jordan to approve.

Two paths:
- editor_csv(): a Google Ads Editor import file (works without the API).
- create()/enable(): the Google Ads API. create() always makes the ad group PAUSED and
  is preceded by a validate_only dry run; enable() turns it on at launch.
"""

import csv
import io
import re

import config
import roadmap_plan as plan

DEFAULT_CPC = 8.00  # ad group default bid, used only by Manual CPC campaigns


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
    a = c["ads"]
    return {
        "ad_group": a["ad_group"],
        "keywords": [_keyword(k) for k in a["keywords"]],
        "negatives": [n.lstrip("-").strip() for n in a.get("negatives", [])],
        "headlines": a["headlines"][:15],
        "descriptions": a["descriptions"][:4],
        "final_url": f"{plan.SITE}{c['landing_page']['slug']}",
        "path1": _path(c["landing_page"]["slug"]),
        "cpc": DEFAULT_CPC,
    }


def problems(s):
    out = [f'Headline over 30 characters: "{h}" ({len(h)})' for h in s["headlines"] if len(h) > 30]
    out += [f'Description over 90 characters: "{d}" ({len(d)})' for d in s["descriptions"] if len(d) > 90]
    if len(s["headlines"]) < 3:
        out.append("Needs at least 3 headlines")
    if len(s["descriptions"]) < 2:
        out.append("Needs at least 2 descriptions")
    banned = re.compile(r"free consult|specialist|expert|guarantee|\bbest\b|#1", re.I)
    out += [f'Banned wording: "{t}"' for t in s["headlines"] + s["descriptions"] if banned.search(t)]
    return out


def editor_csv(c, campaign_name):
    """Google Ads Editor import: Account > Import > From file. Everything is Paused."""
    s = spec(c)
    cols = (["Campaign", "Ad group", "Max CPC", "Ad group status", "Keyword", "Criterion Type", "Ad type"]
            + [f"Headline {i}" for i in range(1, 16)] + [f"Description {i}" for i in range(1, 5)]
            + ["Path 1", "Final URL", "Status"])
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=cols)
    w.writeheader()
    base = {"Campaign": campaign_name, "Ad group": s["ad_group"]}
    w.writerow({**base, "Max CPC": f"{s['cpc']:.2f}", "Ad group status": "Paused"})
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


def _operations(client, s, parent_campaign_id):
    cid = config.GOOGLE_ADS_CUSTOMER_ID
    ag_res = client.get_service("AdGroupService").ad_group_path(cid, "-1")
    ops = []

    op = client.get_type("MutateOperation")
    ag = op.ad_group_operation.create
    ag.resource_name = ag_res
    ag.name = s["ad_group"]
    ag.campaign = client.get_service("CampaignService").campaign_path(cid, parent_campaign_id)
    ag.status = client.enums.AdGroupStatusEnum.PAUSED
    ag.type_ = client.enums.AdGroupTypeEnum.SEARCH_STANDARD
    ag.cpc_bid_micros = int(s["cpc"] * 1_000_000)
    ops.append(op)

    for text, match in s["keywords"]:
        op = client.get_type("MutateOperation")
        crit = op.ad_group_criterion_operation.create
        crit.ad_group = ag_res
        crit.status = client.enums.AdGroupCriterionStatusEnum.ENABLED
        crit.keyword.text = text
        crit.keyword.match_type = getattr(client.enums.KeywordMatchTypeEnum, match)
        ops.append(op)

    for text in s["negatives"]:
        op = client.get_type("MutateOperation")
        crit = op.ad_group_criterion_operation.create
        crit.ad_group = ag_res
        crit.negative = True
        crit.keyword.text = text
        crit.keyword.match_type = client.enums.KeywordMatchTypeEnum.BROAD
        ops.append(op)

    op = client.get_type("MutateOperation")
    aga = op.ad_group_ad_operation.create
    aga.ad_group = ag_res
    aga.status = client.enums.AdGroupAdStatusEnum.ENABLED  # the ad group itself stays paused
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


def _error_text(exc):
    failure = getattr(exc, "failure", None)
    if failure is not None:
        return "; ".join(e.message for e in failure.errors)[:500]
    return str(exc)[:500]


def dry_run(c, parent_campaign_id):
    """Ask Google to check everything without creating anything."""
    s = spec(c)
    if problems(s):
        return {"ok": False, "error": "Fix these first: " + "; ".join(problems(s))}
    try:
        client = _client()
        _mutate(client, _operations(client, s, parent_campaign_id), validate_only=True)
        return {"ok": True}
    except Exception as e:
        return {"ok": False, "error": _error_text(e)}


def create(c, parent_campaign_id):
    """Create the ad group, keywords, negatives and ad. The ad group is PAUSED."""
    check = dry_run(c, parent_campaign_id)
    if not check["ok"]:
        return check
    try:
        client = _client()
        resp = _mutate(client, _operations(client, spec(c), parent_campaign_id), validate_only=False)
        return {"ok": True, "ad_group": resp.mutate_operation_responses[0].ad_group_result.resource_name}
    except Exception as e:
        return {"ok": False, "error": _error_text(e)}


def enable(ad_group_resource):
    from google.api_core import protobuf_helpers
    try:
        client = _client()
        op = client.get_type("AdGroupOperation")
        op.update.resource_name = ad_group_resource
        op.update.status = client.enums.AdGroupStatusEnum.ENABLED
        client.copy_from(op.update_mask, protobuf_helpers.field_mask(None, op.update._pb))
        client.get_service("AdGroupService").mutate_ad_groups(
            customer_id=config.GOOGLE_ADS_CUSTOMER_ID, operations=[op])
        return {"ok": True}
    except Exception as e:
        return {"ok": False, "error": _error_text(e)}
