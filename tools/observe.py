#!/usr/bin/env python3
"""Site observability without client-side tracking (stdlib only). See OBSERVE.md.

    python3 tools/observe.py logs FILE...            # nginx combined logs -> per-day traffic JSON
    python3 tools/observe.py health [--watch PATH]   # site up, deploy age, data freshness -> JSON
    python3 tools/observe.py links                   # channel and source links that look broken -> JSON
    python3 tools/observe.py report --daily|--weekly [--logs FILE...] [--watch PATH]
                                                     # text for Telegram; --daily prints nothing when all is well

Traffic counts exclude bots (by user agent) and the IPs in FT_OBSERVE_IGNORE_IPS (comma-separated: own machines).
"Humans" = distinct IPs that sent the page's count request (/assets/hi.txt, sent by JavaScript once a page is visible): real visitors.
Page views are split three ways: by humans · by declared bots · unverified (no count request: scrapers that fetch HTML only, no-JS readers).
"""
import datetime as dt
import json
import os
import re
import sys
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = "https://freetokens.fyi"
STALE_DAYS = 7  # a live lane not re-checked for this long is due for a re-check (shown on the site too)
UA = {"User-Agent": "freetokens-observe/1 (+https://freetokens.fyi)"}

LINE = re.compile(r'(\S+) \S+ \S+ \[(\d+/\w+/\d+):[^\]]+\] "(\S+) (\S+)[^"]*" (\d+) \S+ "([^"]*)" "([^"]*)"(?: (\S+) (\S+))?')  # optional tail: nginx $http_dnt $http_sec_gpc (missing header -> -)
# paths only freetokens serves: used to pick our lines out of kafu's shared log (before 2026-10-08 the site had no log of its own)
SITE_PATH = re.compile(r"^/zh(\?|$)|^/(zh/)?(models/|channels/|makers|offers|lanes|timeline|methodology|blog|about|assets/(data|common)\.js|assets/hi\.txt|feed\.xml|og\.png|llms\.txt)")  # /zh: Chinese pages (ADR-010)
BEACON = "/assets/hi.txt"  # the count request (build.py BEACON_SNIPPET)
POOLED_IP_VIEWS = 8  # a beaconed IP with >= this many page views in one day is a fetch pool, not a person: 2026-12-03 logged 41 IPs sharing one Chrome UA, 9-18 pages each, 375 beaconed views that never reached PostHog, which halved the coverage line (POSTHOG-1209)
BOT = re.compile(r"(?i)bot|crawl|spider|slurp|preview|facebookexternal|curl|python|wget|go-http|headless|playwright|httpx|axios|"
                 r"node-fetch|scrapy|ahrefs|semrush|petal|bytespider|gpt|claude|perplexity|anthropic|cohere|google-|feedfetcher|"
                 r"lighthouse|monitor|freetokens-")
GENERIC_BOT = re.compile(r"(?i)seek|discovery|fetcher|reader|\+https?://|^(?!Mozilla/)")  # a link in the UA or a non-browser UA: some bot or tool we have no name for
WP_PROBE = re.compile(r"^/(wp-|wordpress|xmlrpc\.php)")  # scanner noise: WP probe paths, excluded from unknown_ua denoise (2026-10-20)
GOOGLE_REF_HOST = re.compile(r"(?i)^(?:www\.|m\.)?google\.[a-z]{2,}(?:\.[a-z]{2,})?$")  # a Google search referrer host (google.com, www.google.co.uk, …); news.google and look-alikes stay out on purpose
try:  # community list (tools/crawler-patterns.json, MIT): catches declared crawlers our short list misses
    CRAWLERS = re.compile("|".join(json.loads((Path(__file__).resolve().parent / "crawler-patterns.json").read_text())["patterns"]))
except Exception:
    CRAWLERS = re.compile(r"(?!x)x")
FEED_SUBS = re.compile(r"(?i)(\d+) (?:subscribers?|readers?)")
LLM_BOTS = ["GPTBot", "OAI-SearchBot", "ChatGPT-User", "ClaudeBot", "Claude-User", "Claude-SearchBot", "anthropic-ai",
            "PerplexityBot", "Perplexity-User", "Google-Extended", "Applebot-Extended", "Bytespider", "CCBot", "cohere-ai",
            "meta-externalagent", "Amazonbot", "DuckAssistBot", "MistralAI-User", "OpenCode-User"]
SEARCH_BOTS = ["Googlebot", "bingbot", "YandexBot", "Baiduspider", "DuckDuckBot", "Applebot", "Sogou", "360Spider"]
AI_READERS = ("ChatGPT-User", "Perplexity-User", "Claude-User")  # the three the weekly week-on-week row counts (2026-10-27)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def hop(url, timeout=20):
    """One request without following redirects -> (status, Location or '')."""
    req = urllib.request.Request(url, headers=UA, method="HEAD")
    try:
        with urllib.request.build_opener(_NoRedirect).open(req, timeout=timeout) as r:
            return r.status, ""
    except urllib.error.HTTPError as e:
        return e.code, e.headers.get("Location", "")


def url_contract():
    """Every page is /x (no .html, no trailing slash; only the root keeps its slash). Sitemap URLs must answer 200
    directly; their variants must reach them in exactly one 301; nothing may loop (2026-10-12 /zh/ <-> /zh)."""
    from concurrent.futures import ThreadPoolExecutor
    problems = []
    xml = get(SITE + "/sitemap.xml")[1].decode()
    locs = sorted(set(re.findall(r"<loc>([^<]+)</loc>", xml)))
    with ThreadPoolExecutor(16) as ex:
        for u, (st, loc) in zip(locs, ex.map(hop, locs)):
            if st != 200:
                problems.append(f"sitemap URL {u[len(SITE):] or '/'} answers {st} {loc}".rstrip())
    samples = ["/", "/lanes", "/models/space-bunny", "/zh", "/zh/models/space-bunny"]
    for canon in samples:
        base = canon.rstrip("/")
        variants = ["/index.html", "/index"] if canon == "/" else [base + "/", base + ".html", base + "/index.html"]
        for v in variants:
            url, chain = SITE + v, []
            for _ in range(3):
                st, loc = hop(url)
                chain.append(st)
                if st not in (301, 302, 307, 308):
                    break
                url = loc if loc.startswith("http") else SITE + loc
            if chain != [301, 200] or url != SITE + canon:
                problems.append(f"{v} -> {url[len(SITE):] or '/'} via {chain} (want one 301 to {canon})")
    return {"sitemap_urls": len(locs), "problems": problems}


def get(url, timeout=30, head=False):
    req = urllib.request.Request(url, headers=UA, method="HEAD" if head else "GET")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, (b"" if head else r.read())


# ---------- logs ----------

def fam(ua):
    u = ua.lower()  # mobile first: Android/iPhone go to mobile even when they contain Chrome (weekly-report convention)
    if "android" in u or "iphone" in u or "ipad" in u or "mobile" in u: return "mobile"
    if "firefox" in u or "fxios" in u: return "firefox"
    if "edg" in u: return "edge"
    if "chrome" in u or "chromium" in u or "crios" in u: return "chrome"
    return "other"


def is_google_referrer(ref):
    """True when the request's (self-reported) Referer is a Google search host. A referrer is typed by the
    browser and can be forged, so this is a clue about where a request claims to have come from, not a Google
    search click (that is what the Search Console API reports)."""
    h = re.match(r"https?://(?:[^/?#]*@)?([^/?#:]+)", ref)
    return bool(h and GOOGLE_REF_HOST.match(h.group(1).lower()))


def parse_logs(files):
    ignore = {x.strip() for x in os.environ.get("FT_OBSERVE_IGNORE_IPS", "").split(",") if x.strip()}
    days = defaultdict(lambda: {"views": 0, "visitors": set(), "browsers": set(), "humans": set(), "beacons": 0, "view_ips": Counter(), "unknown_ua": Counter(), "feed_subs": {}, "pages": Counter(), "referrers": Counter(),
                                "llm_bots": Counter(), "search_bots": Counter(), "other_bots": 0, "feed": 0, "llms_txt": 0,
                                 "ai_user_pages": Counter(), "ai_user_bots": Counter(), "ai_landings": Counter(), "famviews": Counter(),
                                 "google_ref_ip": Counter(), "dnt_view_ip": Counter()})  # Google-referring page views per IP, so the day's beacon set can split verified/unverified
    USER_FETCH = ("ChatGPT-User", "Perplexity-User", "Claude-User", "MistralAI-User", "OpenCode-User")  # an assistant reading a page for a person, live
    for f in files:
        own_log = "freetokens" in Path(f).name  # site-specific log: every line is ours; shared log: our paths only
        for line in open(f, errors="ignore"):
            m = LINE.match(line)
            if not m:
                continue
            ip, day, _, path, status, ref, ua, dnt, _gpc = m.groups()
            own_ref = "freetokens.fyi" in ref
            if not own_log and not SITE_PATH.match(path) and not own_ref:
                continue
            d = days[dt.datetime.strptime(day, "%d/%b/%Y").date().isoformat()]
            llm = next((b for b in LLM_BOTS if b.lower() in ua.lower()), None)
            srch = next((b for b in SEARCH_BOTS if b.lower() in ua.lower()), None)
            if llm:
                d["llm_bots"][llm] += 1
                if llm in USER_FETCH and SITE_PATH.match(path):  # only our own paths: scanners fake this user agent
                    d["ai_user_pages"][path.split("?")[0]] += 1; d["ai_user_bots"][llm] += 1
                continue
            if srch:
                d["search_bots"][srch] += 1; continue
            named = BOT.search(ua) or CRAWLERS.search(ua)
            if named or GENERIC_BOT.search(ua):
                d["other_bots"] += 1
                if not named and not WP_PROBE.match(path.split("?")[0]):
                    d["unknown_ua"][ua[:90]] += 1  # weekly report lists these so they get a name
                if path.split("?")[0] == "/feed.xml" and (n := FEED_SUBS.search(ua)):  # feed readers report their subscriber count
                    reader = re.split(r"[/ (;]", ua, 1)[0][:40]
                    d["feed_subs"][reader] = max(int(n.group(1)), d["feed_subs"].get(reader, 0))
                continue
            if ip in ignore:
                continue
            p = path.split("?")[0]
            src = re.search(r"utm_source=([a-z.]+)", path)
            if src and src.group(1) in ("chatgpt.com", "perplexity", "perplexity.ai", "claude.ai", "copilot.com", "gemini.google.com"):
                d["ai_landings"][f"{p} ← {src.group(1)}"] += 1
            if p == "/feed.xml": d["feed"] += 1
            if p == "/llms.txt": d["llms_txt"] += 1
            if p == BEACON:
                d["humans"].add(ip); d["beacons"] += 1; continue
            if p.startswith("/assets/data.js"):  # old proxy for "ran the JavaScript"; kept one week next to humans for comparison
                d["browsers"].add(ip); continue
            if status.startswith("2") and not p.startswith("/assets") and not p.startswith("/ph/") and p not in ("/favicon.svg", "/robots.txt"):
                d["views"] += 1; d["visitors"].add(ip); d["pages"][p] += 1; d["view_ips"][ip] += 1; d["famviews"][(fam(ua), ip)] += 1
                if dnt == "1": d["dnt_view_ip"][ip] += 1
                if is_google_referrer(ref): d["google_ref_ip"][ip] += 1  # same-IP-same-day beacon split is done in the output pass below
                if ref not in ("", "-") and not own_ref and "freetoken.fyi" not in ref:  # typo-squat scanner ref denoised (2026-10-20)
                    d["referrers"][re.sub(r"^https?://(www\.)?([^/]+).*", r"\2", ref)] += 1
    out = {}
    for k, d in sorted(days.items()):
        pooled = {ip for ip, n in d["view_ips"].items() if n >= POOLED_IP_VIEWS and ip in d["humans"]}
        hv = sum(n for ip, n in d["view_ips"].items() if ip in d["humans"] and ip not in pooled)
        pv = sum(n for ip, n in d["view_ips"].items() if ip in pooled)
        dhv = sum(n for ip, n in d["dnt_view_ip"].items() if ip in d["humans"] and ip not in pooled)  # same human_views caliber
        fhv = {f: sum(n for (ff, ip), n in d["famviews"].items() if ff == f and ip in d["humans"] and ip not in pooled) for f in ("chrome", "firefox", "edge", "mobile")}
        grf = sum(d["google_ref_ip"].values())  # all page views whose referrer was Google (a browser-supplied string, not a search click)
        grfv = sum(n for ip, n in d["google_ref_ip"].items() if ip in d["humans"] and ip not in pooled)  # beacon-verified, same POOLED_IP_VIEWS call as human_views
        grfp = sum(n for ip, n in d["google_ref_ip"].items() if ip in pooled)  # dropped as fetch-pool: pooled IP is not a person even with a Google referrer
        out[k] = {"views": d["views"], "visitors": len(d["visitors"]), "browsers": len(d["browsers"]),
                  "humans": len(d["humans"]), "human_views": hv, "dnt_human_views": dhv, "fam_human_views": fhv, "pooled_views": pv, "pooled_ips": len(pooled),
                  "unverified_views": d["views"] - hv - pv, "beacons": d["beacons"],
                  "google_ref_views": grf, "google_ref_verified": grfv, "google_ref_pooled": grfp, "google_ref_unverified": grf - grfv - grfp,
                  "feed_subscribers": d["feed_subs"], "unknown_bots": d["unknown_ua"].most_common(10),
                  "top_pages": d["pages"].most_common(8), "referrers": d["referrers"].most_common(8),
                  "llm_bots": dict(d["llm_bots"]), "search_bots": dict(d["search_bots"]), "other_bots": d["other_bots"],
                  "feed": d["feed"], "llms_txt": d["llms_txt"],
                  "ai_user_pages": d["ai_user_pages"].most_common(10), "ai_landings": d["ai_landings"].most_common(10),
                  "ai_user_bots": dict(d["ai_user_bots"]), "ai_landing_hits": sum(d["ai_landings"].values())}  # exact totals for the week-on-week row (the two lists above are capped at 10)
    return out


# ---------- health ----------

def lanes_stale(today=None):
    today = today or dt.date.today()
    out = []
    for l in json.loads((ROOT / "data/lanes.json").read_text()):
        if l["status"] in ("live", "overdue"):
            age = (today - dt.date.fromisoformat(l["checked"]["date"][:10])).days
            if age > STALE_DAYS:
                out.append({"lane": l["id"], "checked": l["checked"]["date"], "days": age})
    return sorted(out, key=lambda x: -x["days"])


def zh_assets():
    """Shared assets (logos etc.) must load on zh pages too (2026-10-28: /zh/assets/* 404 took down every zh logo).
    Fetch the zh home plus the first zh model/channel pages linked from it, collect <img src> and url(...) targets,
    and report any same-origin address that does not answer 200."""
    from urllib.parse import urljoin
    problems = []
    try:
        home = get(SITE + "/zh")[1].decode("utf-8", "ignore")
    except Exception as e:
        return [f"cannot read /zh: {str(e)[:60]}"]
    models = re.findall(r'href="(/zh/models/[^"]+)"', home)
    channels = re.findall(r'href="(/zh/channels/[^"]+)"', home)
    pages = ["/zh"] + models[:1] + channels[:1]
    urls = set()
    for p in pages:
        try:
            html = get(SITE + p)[1].decode("utf-8", "ignore")
        except Exception as e:
            problems.append(f"{p} unreadable: {str(e)[:60]}")
            continue
        for src in re.findall(r'<img[^>]+src="([^"]+)"', html) + re.findall(r"url\(['\"]?([^)'\"]+)\)", html):
            if src.startswith("data:"):
                continue
            urls.add(urljoin(SITE + p, src))
    for u in sorted(urls):
        if not u.startswith(SITE):
            continue
        try:
            code = get(u, head=True)[0]
        except Exception as e:
            code = str(e)[:60]
        if code != 200:
            problems.append(f"{u[len(SITE):]} answers {code} (referenced from zh pages)")
    return problems


def health(watch_path=None):
    h = {"checked": dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"), "pages": {}, "problems": []}
    for p in ("/", "/lanes", "/timeline", "/makers", "/feed.xml", "/sitemap.xml", "/llms.txt", "/zh", "/zh/feed.xml"):
        try:
            h["pages"][p] = get(SITE + p, head=True)[0]
        except Exception as e:
            h["pages"][p] = str(e)[:60]
        if h["pages"][p] != 200:
            h["problems"].append(f"{p} answers {h['pages'][p]}")
    for p in ("/preview/__auth_probe__", "/zh/preview/__auth_probe__"):  # drafts behind basic auth (2026-10-13: /zh/preview/ shipped without auth); auth runs before file lookup so a missing path still answers 401
        try:
            code = get(SITE + p, head=True)[0]
        except urllib.error.HTTPError as e:
            code = e.code
        except Exception as e:
            code = str(e)[:60]
        h["pages"][p] = code
        if code != 401:
            h["problems"].append(f"{p} answers {code} without credentials (want 401): drafts would be public")
    for p in ("/feed.xml", "/zh/feed.xml"):  # a feed must parse and carry entries (2026-10-13: the English feed shipped as a bare header for days)
        try:
            root = ET.fromstring(get(SITE + p)[1])
            n = len(root.findall("{http://www.w3.org/2005/Atom}entry"))
            if n == 0:
                h["problems"].append(f"{p} has no entries")
        except Exception as e:
            h["problems"].append(f"{p} does not parse as XML: {str(e)[:60]}")
    try:  # the home page must be the deploy.sh build: prerendered, count request present, dataset in /assets (2026-10-11 a raw repo page went live)
        home = get(SITE + "/")[1].decode("utf-8", "ignore")
        words = len(re.sub(r"<[^>]+>", " ", re.sub(r"(?s)<script.*?</script>|<style.*?</style>", "", home)).split())
        h["home"] = {"kb": len(home) // 1024, "words_without_js": words, "count_request": BEACON in home, "shared_assets": "/assets/data.js" in home}
        if words < 1500:
            h["problems"].append(f"home page is not prerendered ({words} words without JavaScript): deploy with .private/deploy.sh")
        if BEACON not in home:
            h["problems"].append("home page has no count request: visitor counts will read zero")
        # identity is checked above (prerendered words, count request, shared assets); size only catches a runaway build.
        # 800 KB was hit by ordinary lane growth on 2026-12-10 (798 KB live, ~gzip 92 KB) and rolled back a good deploy,
        # so the ceiling is 1500 KB and slimming the home page is a separate ticket (VERIFY-1210 ruling)
        if len(home) > 1500 * 1024:
            h["problems"].append(f"home page is {len(home) // 1024} KB (expected under 1500): runaway build?")
    except Exception as e:
        h["problems"].append(f"cannot read the home page: {str(e)[:60]}")
    try:
        js = get(SITE + "/assets/data.js")[1].decode("utf-8", "ignore")
        built = re.search(r'"built":\s*"(\d{4}-\d{2}-\d{2})"', js).group(1)
        h["deployed_build"] = built
        local = json.loads((ROOT / "data/lanes.json").read_text())
        h["deploy_matches_repo"] = len(re.findall(r'"model_id"', js)) >= len(local)
    except Exception as e:
        h["problems"].append(f"cannot read the deployed data: {str(e)[:60]}")
    try:
        c = url_contract()
        h["sitemap_urls"] = c["sitemap_urls"]
        h["problems"] += c["problems"]
    except Exception as e:
        h["problems"].append(f"cannot check URLs: {str(e)[:60]}")
    h["problems"] += zh_assets()  # 2026-10-28: zh logos 404 via /zh/assets prefix; shared assets must load on zh pages
    h["stale_lanes"] = lanes_stale()
    today = dt.date.today()
    h["stale_offers"] = [o["id"] for o in json.loads((ROOT / "data/offers.json").read_text())
                         if o["status"] in ("live", "listed") and (today - dt.date.fromisoformat((o["checked"]["date"] if isinstance(o["checked"], dict) else o["checked"])[:10])).days > 14]
    if watch_path:
        try:
            w = json.loads(Path(watch_path).expanduser().read_text())
            age = (dt.datetime.now(dt.timezone.utc) - dt.datetime.fromisoformat(w["checked"])).total_seconds() / 3600
            h["watch_age_hours"] = round(age, 1)
            if age > 30:
                h["problems"].append(f"catalogue watch last ran {age:.0f} h ago")
            if w.get("errors"):
                h["problems"].append("catalogue watch could not read: " + "; ".join(w["errors"]))
        except Exception as e:
            h["problems"].append(f"catalogue watch output unreadable: {str(e)[:60]}")
    return h


# ---------- links ----------

def links():
    urls = set()
    for c in json.loads((ROOT / "data/channels.json").read_text()):
        urls |= {u for u in (c.get("links") or {}).values() if u}
        urls.add(c["source"]["url"])
    for l in json.loads((ROOT / "data/lanes.json").read_text()):
        if l["status"] in ("live", "listed", "overdue") and l["limits_stated"].get("source"):
            urls.add(l["limits_stated"]["source"])
    broken, blocked = [], []
    for u in sorted(urls):
        if not u.startswith("http"):
            continue
        try:
            code = get(u, timeout=25)[0]
        except urllib.error.HTTPError as e:
            code = e.code
        except Exception as e:
            code = str(e)[:40]
        if code in (401, 403, 429):
            blocked.append([u, code])  # bot protection, not a dead page
        elif code != 200:
            broken.append([u, code])
    return {"checked": len(urls), "broken": broken, "blocked_for_bots": blocked}


# ---------- search engines ----------

def gsc(days=7, site="sc-domain:freetokens.fyi"):
    """Google Search Console via the local gcloud user credentials (scope webmasters.readonly).
    Quota project: FT_GSC_QUOTA_PROJECT (default mellow-app-25eaf, where the Search Console API is enabled)."""
    import subprocess, urllib.parse
    tok = subprocess.run(["gcloud", "auth", "application-default", "print-access-token"], capture_output=True, text=True, timeout=60).stdout.strip()
    if not tok:
        return {"error": "no gcloud token (run gcloud auth application-default login with webmasters.readonly)"}
    end = dt.date.today() - dt.timedelta(days=2)  # Search Console data lags about two days
    start = end - dt.timedelta(days=days - 1)
    url = f"https://searchconsole.googleapis.com/webmasters/v3/sites/{urllib.parse.quote(site, safe='')}/searchAnalytics/query"
    hdr = {"Authorization": "Bearer " + tok, "Content-Type": "application/json",
           "x-goog-user-project": os.environ.get("FT_GSC_QUOTA_PROJECT", "mellow-app-25eaf")}
    def q(dims, n=10):
        body = json.dumps({"startDate": start.isoformat(), "endDate": end.isoformat(), "dimensions": dims, "rowLimit": n}).encode()
        with urllib.request.urlopen(urllib.request.Request(url, data=body, headers=hdr), timeout=60) as r:
            return json.load(r).get("rows", [])
    try:
        tot = q([], 1)
        return {"start": start.isoformat(), "end": end.isoformat(),
                "clicks": tot[0]["clicks"] if tot else 0, "impressions": tot[0]["impressions"] if tot else 0,
                "position": round(tot[0]["position"], 1) if tot else None,
                "queries": [(r["keys"][0], r["clicks"], r["impressions"]) for r in q(["query"])],
                "pages": [(r["keys"][0].replace("https://freetokens.fyi", "") or "/", r["clicks"], r["impressions"]) for r in q(["page"])]}
    except Exception as e:
        return {"error": str(e)[:120]}


def bing(site="https://freetokens.fyi/"):
    """Bing Webmaster Tools API (BING_WEBMASTER_API_KEY from the environment or chco .env)."""
    key = os.environ.get("BING_WEBMASTER_API_KEY")
    if not key:
        envf = Path.home() / "WorkflowUser/Code/Project/dimresearchcode/.env"
        if envf.exists():
            key = next((l.split("=", 1)[1].strip().strip('"') for l in envf.read_text().splitlines() if l.startswith("BING_WEBMASTER_API_KEY=")), None)
    if not key:
        return {"error": "no BING_WEBMASTER_API_KEY"}
    def call(m):
        with urllib.request.urlopen(f"https://ssl.bing.com/webmaster/api.svc/json/{m}?siteUrl={site}&apikey={key}", timeout=60) as r:
            return json.load(r).get("d") or []
    try:
        traffic, queries = call("GetRankAndTrafficStats")[-7:], call("GetQueryStats")
        return {"clicks": sum(x.get("Clicks", 0) for x in traffic), "impressions": sum(x.get("Impressions", 0) for x in traffic),
                "queries": sorted(((q.get("Query"), q.get("Clicks", 0), q.get("Impressions", 0)) for q in queries), key=lambda x: -x[2])[:6], "days": len(traffic)}
    except Exception as e:
        return {"error": str(e)[:120]}


def posthog(days=7, project=299433):
    """PostHog EU project "freetokens" (cookieless): page views, outbound clicks by host, feature events.
    Key: POSTHOG_PERSONAL_API_KEY (read) from the environment or chco .env."""
    key = os.environ.get("POSTHOG_PERSONAL_API_KEY")
    if not key:
        envf = Path.home() / "WorkflowUser/Code/Project/dimresearchcode/.env"
        if envf.exists():
            key = next((l.split("=", 1)[1].strip().strip('"') for l in envf.read_text().splitlines() if l.startswith("POSTHOG_PERSONAL_API_KEY=")), None)
    if not key:
        return {"error": "no POSTHOG_PERSONAL_API_KEY"}
    def hogql(q):
        body = json.dumps({"query": {"kind": "HogQLQuery", "query": q}}).encode()
        req = urllib.request.Request(f"https://eu.posthog.com/api/projects/{project}/query/", data=body,
                                     headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r).get("results", [])
    since = f"timestamp > now() - interval {int(days)} day"
    try:
        return {"events": hogql(f"select event, count() from events where {since} group by event order by count() desc limit 12"),
                "outbound": hogql(f"select properties.host, count() from events where event = 'outbound_click' and {since} group by properties.host order by count() desc limit 8"),
                "pages": hogql(f"select properties.$pathname, count() from events where event = '$pageview' and {since} group by properties.$pathname order by count() desc limit 6"),
                "browser": hogql(f"select properties.$browser, properties.$device_type, count() from events where event = '$pageview' and {since} group by properties.$browser, properties.$device_type limit 30")}
    except Exception as e:
        return {"error": str(e)[:120]}


# ---------- report ----------

def week_dir(log_files):
    """Where each week's four numbers are stored so next week can compare itself with this one: outside the repo,
    next to the logs the report was run on (freetokens-observe/weekly/<date>.json); FT_OBSERVE_SNAPSHOT_DIR overrides."""
    d = os.environ.get("FT_OBSERVE_SNAPSHOT_DIR") or (Path(log_files[0]).expanduser().resolve().parent if log_files else Path("~/scratch/DimResearchS/freetokens-observe"))
    return Path(d).expanduser() / "weekly"


def report(kind, log_files, watch_path):
    h = health(watch_path)
    lines = []
    if h["problems"]:
        lines.append("⚠️ " + " · ".join(h["problems"]))
    st = h["stale_lanes"]
    if kind == "weekly":
        lines.insert(0, f"📈 freetokens weekly · {dt.date.today().isoformat()}")
        if log_files:
            days = parse_logs(log_files)
            last = sorted(days)[-7:]
            tot = lambda k: sum(days[d][k] for d in last)
            pc = lambda a, b: f"{a / b:.0%}" if b else "n/a"
            pages, refs, llm, srch, aiu, ail = Counter(), Counter(), Counter(), Counter(), Counter(), Counter()
            for d in last:
                pages.update(dict(days[d]["top_pages"])); refs.update(dict(days[d]["referrers"]))
                aiu.update(dict(days[d]["ai_user_pages"])); ail.update(dict(days[d]["ai_landings"]))
                llm.update(days[d]["llm_bots"]); srch.update(days[d]["search_bots"])
            unk, subs = Counter(), {}
            for d in last:
                unk.update(dict(days[d]["unknown_bots"]))
                for r, n in days[d]["feed_subscribers"].items(): subs[r] = max(n, subs.get(r, 0))
            lines.append(f"Visitors (7 d): {tot('human_views')} page views by humans · {tot('unverified_views')} unverified · "
                         f"daily humans {', '.join(str(days[d]['humans']) for d in last)} · {tot('visitors')} IPs"
                         + (f" · {tot('pooled_views')} fetch-pool views from {max((days[d]['pooled_ips'] for d in last), default=0)} pool IP(s)/day excluded from the coverage denominator" if tot("pooled_views") else ""))
            lines.append("Top pages: " + ", ".join(f"{p} {n}" for p, n in pages.most_common(6)))
            lines.append("Referrers: " + (", ".join(f"{r} {n}" for r, n in refs.most_common(6)) or "none recorded"))
            lines.append("AI crawlers: " + (", ".join(f"{b} {n}" for b, n in llm.most_common()) or "none") +
                         " · search bots: " + (", ".join(f"{b} {n}" for b, n in srch.most_common(5)) or "none") +
                         f" · feed {tot('feed')} · llms.txt {tot('llms_txt')}"
                         + (" · feed subscribers: " + ", ".join(f"{r} {n}" for r, n in sorted(subs.items(), key=lambda x: -x[1])) if subs else ""))
            if unk:
                lines.append("Unnamed bots (add to observe.py if they recur): " + "; ".join(f"{u} ×{n}" for u, n in unk.most_common(5)))
            lines.append("Pages AI assistants read for someone: " + (", ".join(f"{p} {n}" for p, n in aiu.most_common(8)) or "none"))
            lines.append("Visitors who came from an AI answer: " + (", ".join(f"{p} {n}" for p, n in ail.most_common(6)) or "none"))
        ph = posthog()
        ev = {} if ph.get("error") else dict((e, n) for e, n in ph["events"])
        g = gsc()
        # Three "where readers come from" sources, kept apart on purpose: each measures a different thing over its own
        # window and they must not be added together. Return visitors are deliberately NOT estimated from IPs (PostHog
        # is memory-only, one NAT is one IP, one person spans several networks — OBSERVE.md §6).
        lines.append("Where readers come from — three sources, three windows (read apart, never summed; return visitors are not estimated from IPs):")
        if log_files:
            grf = sum(days[d]["google_ref_verified"] for d in last)
            gru = sum(days[d]["google_ref_unverified"] for d in last)
            grp = sum(days[d].get("google_ref_pooled", 0) for d in last)
            lines.append(f"  ① nginx Google-referring page views · {last[0][5:]}–{last[-1][5:]} (log window): {grf} beacon-verified · {gru} unverified"
                         " — a browser-supplied referrer, NOT a Google search click; 'verified' = that IP also sent the count request the same day (a log correlation, not a person-level match)")
            lines.append(f"     Google-referring views dropped as fetch-pool (same POOLED_IP_VIEWS call as human_views): {grp}")
        if g.get("error"):
            lines.append("  ② Google Search Console: unavailable (" + g["error"] + ")")
        else:
            lines.append(f"  ② Google Search Console · {g['start'][5:]}–{g['end'][5:]} (reported window, ~2-day lag): "
                         f"{g['clicks']} clicks · {g['impressions']} impressions · avg position {g['position'] or '—'}"
                         + (" · queries: " + ", ".join(f"{k} {c}/{i}" for k, c, i in g["queries"][:6]) if g["queries"] else " · queries hidden (too few)")
                         + (" · pages: " + ", ".join(f"{k} {i}" for k, c, i in g["pages"][:5]) if g["pages"] else ""))
        if ph.get("error"):
            lines.append("  ③ In-page (PostHog EU): unavailable (" + ph["error"] + ")")
        else:
            lines.append(f"  ③ In-page (PostHog EU) · last 7 days rolling: {ev.get('$pageview', 0)} page views · {ev.get('outbound_click', 0)} outbound clicks"
                         + (" → " + ", ".join(f"{h} {n}" for h, n in ph["outbound"]) if ph["outbound"] else "")
                         + " · features: " + (", ".join(f"{e} {n}" for e, n in ph["events"] if not e.startswith("$") and e != "outbound_click") or "none"))
            if log_files:  # PostHog coverage = PH $pageview ÷ log human_views; families split both sides (mobile first)
                phf = Counter()
                for br, t, n in ph.get("browser", []):
                    bl = (br or "").lower()
                    f = "mobile" if t == "Mobile" else ("firefox" if "firefox" in bl or "fxios" in bl else ("edge" if "edge" in bl or bl.startswith("edg") else ("chrome" if "chrome" in bl or "chromium" in bl else "other")))
                    phf[f] += n
                fhv = {f: sum(days[d]["fam_human_views"][f] for d in last) for f in ("chrome", "firefox", "edge", "mobile")}
                hv7 = tot("human_views")
                big = max((days[d]["human_views"] for d in last), default=0)  # one day must not silently carry the week (POSTHOG-1209: 2026-12-03 was 53%)
                skew = f" · ⚠️ {max(last, key=lambda d: days[d]['human_views'])} is {big / hv7:.0%} of the week" if hv7 and big / hv7 > 0.4 else ""
                lines.append(f"     PostHog coverage · {last[0][5:]}–{last[-1][5:]} (log window): {ev.get('$pageview', 0)}/{hv7} = {pc(ev.get('$pageview', 0), hv7)} · " +
                             " · ".join(f"{f} {pc(phf[f], fhv[f])} ({phf[f]}/{fhv[f]})" for f in ("chrome", "firefox", "edge", "mobile")) + skew)
        if log_files:  # coverage ceiling: visitors with DNT on are skipped by the front-end and send no event at all
            dhv7, hv7d = tot("dnt_human_views"), tot("human_views")
            lines.append(f"dnt human_views: {dhv7} ({(f'{dhv7 / hv7d:.0%}' if hv7d else '—')} of human_views)"
                         " — ceiling on measurable human traffic: visitors whose browser sends DNT are skipped by the front-end and send no event at all")
        cur = {"week": dt.date.today().isoformat(),
               "ai_answer_clicks": tot("ai_landing_hits") if log_files else None,
               "ai_assistant_reads": sum(days[d]["ai_user_bots"].get(bot, 0) for d in last for bot in AI_READERS) if log_files else None,
               "outbound_clicks": ev.get("outbound_click") if ev else None,
               "google_clicks": g.get("clicks"), "google_impressions": g.get("impressions"),
               # coverage denominator kept with the snapshot (POSTHOG-1209 §P4): same 7-day window and tot() calibre as the coverage line
               "human_views": tot("human_views") if log_files else None,
               "dnt_human_views": tot("dnt_human_views") if log_files else None,
               "fam_human_views": {f: sum(days[d]["fam_human_views"][f] for d in last) for f in ("chrome", "firefox", "edge", "mobile")} if log_files else None,
               "pooled_views": tot("pooled_views") if log_files else None}
        wd = week_dir(log_files)  # last week is the previous run's own snapshot: logs rotate after 14 days, PostHog and Search Console answer only for a rolling 7 days
        olds = sorted(p for p in wd.glob("*.json") if len(p.stem) == 10 and p.stem != cur["week"]) if wd.is_dir() else []
        prev = json.loads(olds[-1].read_text()) if olds and (dt.date.fromisoformat(olds[-1].stem) - dt.date.today()).days >= -20 else {}
        wd.mkdir(parents=True, exist_ok=True); sf = wd / (cur["week"] + ".json")
        keep = json.loads(sf.read_text()) if sf.exists() else {}  # a rerun that lost its logs or keys must not blank what an earlier run measured
        sf.write_text(json.dumps({**keep, **{k: v for k, v in cur.items() if v is not None}}))
        def wow(name, now, was):
            if now is None: return name + " n/a"
            if not was: return f"{name} {now:,}"
            return f"{name} {now:,} (last {was:,}, {100 * (now - was) / was:+.0f}%)"
        go = lambda v, p: "Google n/a" if v.get("google_clicks") is None else f"Google {v['google_clicks']}/{v['google_impressions']:,} clicks/impressions" + \
            ("" if p.get("google_clicks") is None else f" (last {p['google_clicks']}/{p['google_impressions']:,})")
        lines.append("Week vs last week: " + " · ".join(
            [wow("came from an AI answer", cur["ai_answer_clicks"], prev.get("ai_answer_clicks")),
             wow("AI assistant reads", cur["ai_assistant_reads"], prev.get("ai_assistant_reads")),
             wow("outbound clicks", cur["outbound_clicks"], prev.get("outbound_clicks")), go(cur, prev)]))
        b = bing()
        if b.get("error"):
            lines.append("Bing: unavailable (" + b["error"] + ")")
        else:
            lines.append("Bing: no data yet" if not b["days"] and not b["queries"] else
                         f"Bing ({b['days']} days): {b['clicks']} clicks · {b['impressions']} impressions" + (" · queries: " + ", ".join(f"{k} {c}/{i}" for k, c, i in b["queries"]) if b["queries"] else ""))
        lk = links()
        lines.append(f"Links: {len(lk['broken'])} broken of {lk['checked']}" + (": " + "; ".join(f"{u} ({c})" for u, c in lk["broken"][:8]) if lk["broken"] else ""))
        lines.append(f"Data: {len(st)} live lane(s) not re-checked for >{STALE_DAYS} days" + (": " + ", ".join(f"{x['lane']} ({x['days']} d)" for x in st[:12]) if st else ""))
        so = h.get("stale_offers", [])
        lines.append(f"Programs: {len(so)} not re-checked for >14 days" + (": " + ", ".join(so[:10]) if so else ""))
        lines.append(f"Deployed build {h.get('deployed_build', '?')} · site pages {'all 200' if not any(v != 200 for v in h['pages'].values()) else h['pages']}")
    elif st and dt.date.today().weekday() == 3:  # daily: stale data is a Thursday nudge, not a daily one
        lines.append(f"🕰️ {len(st)} live lane(s) due for a re-check (>{STALE_DAYS} days): " + ", ".join(x["lane"] for x in st[:12]))
    if lines and kind == "daily":
        lines.insert(0, f"freetokens health · {dt.date.today().isoformat()}")
    return "\n".join(lines)


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__); return 0
    cmd, rest = argv[0], argv[1:]
    opt = lambda k: rest[rest.index(k) + 1] if k in rest else None
    files = rest[rest.index("--logs") + 1:] if "--logs" in rest else ([a for a in rest if not a.startswith("--")] if cmd == "logs" else [])
    files = [f for f in files if not f.startswith("--") and Path(f).exists()]
    if cmd == "logs":
        print(json.dumps(parse_logs(files), ensure_ascii=False, indent=1))
    elif cmd == "health":
        print(json.dumps(health(opt("--watch")), ensure_ascii=False, indent=1))
    elif cmd == "links":
        print(json.dumps(links(), ensure_ascii=False, indent=1))
    elif cmd == "report":
        text = report("weekly" if "--weekly" in rest else "daily", files, opt("--watch"))
        if text:
            print(text)
    else:
        print(__doc__); return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
