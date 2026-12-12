"""observe.py referral reporting: the Google-referring split (beacon-verified vs unverified) and its guards.

The weekly report lists Google Search Console, the nginx Google-referring page views and PostHog apart, each on its
own window (DIAG 2026-11-09 recommendation 2). A request "coming from Google" is only a browser-supplied Referer, not
a search click, so a page view is called *verified* only when the same IP on the same day also sent the count request
(/assets/hi.txt). These are anonymous synthetic combined-log lines (RFC 5737 documentation addresses, no real IPs):
they cover with/without beacon, same-day correlation, Googlebot / asset / 404 / favicon exclusions, exclusion of the
own-machine IPs in FT_OBSERVE_IGNORE_IPS, and assert the pre-existing per-day stats have not moved.

Run: python3 tests/test_observe_referral.py (stdlib only, exit 0 = pass). Needs no network and no private files.
"""
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import observe

CHROME = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36"
GOOGLEBOT = "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)"
GSEARCH = "https://www.google.com/search?q=free+llm+api"
OWN = "198.51.100.5"  # documentation range B: stands in for a maintainer's own machine in FT_OBSERVE_IGNORE_IPS


def line(ip, path, status=200, ref="-", ua=CHROME, day="10/Nov/2026"):
    return f'{ip} - - [{day}:00:00:00 +0000] "GET {path} HTTP/1.1" {status} 512 "{ref}" "{ua}"\n'


def parse(lines, ignore=()):
    """Write the synthetic lines to a log named *freetokens* (own_log: every line is ours) and return parse_logs output."""
    old = os.environ.get("FT_OBSERVE_IGNORE_IPS")
    os.environ["FT_OBSERVE_IGNORE_IPS"] = ",".join(ignore)
    try:
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "freetokens.test.log"
            f.write_text("".join(lines))
            return observe.parse_logs([str(f)])
    finally:
        if old is None:
            os.environ.pop("FT_OBSERVE_IGNORE_IPS", None)
        else:
            os.environ["FT_OBSERVE_IGNORE_IPS"] = old


def invariants(d):
    assert d["human_views"] + d["pooled_views"] + d["unverified_views"] == d["views"], d
    assert d["google_ref_verified"] + d["google_ref_pooled"] + d["google_ref_unverified"] == d["google_ref_views"], d
    assert d["google_ref_verified"] <= d["human_views"] <= d["views"], d
    assert d["google_ref_views"] <= d["views"], d


def test_beacon_split_and_exclusions():
    """Same-day beacon makes a Google-referring view 'verified'; bot / asset / 404 / own-IP lines are not views."""
    days = parse([
        line("203.0.113.10", "/", ref=GSEARCH),                    # google-ref view (beacon arrives next line, still same day)
        line("203.0.113.10", "/assets/hi.txt?r=1"),                # count request -> 203.0.113.10 is a human that day
        line("203.0.113.11", "/models/cat-jam", ref=GSEARCH),      # google-ref view, no beacon that day -> unverified
        line("203.0.113.12", "/assets/hi.txt?r=2"),                # beacon -> human
        line("203.0.113.12", "/zh", ref="https://freetokens.fyi/"),  # own-site referrer: a human view, not a Google referral
        line("203.0.113.13", "/", ref="https://duckduckgo.com/?q=x"),  # other search engine: a referrer, not a Google one
        line("203.0.113.15", "/assets/app.css", ref=GSEARCH),      # 2xx asset with a Google ref: never a page view
        line("203.0.113.16", "/gone", status=404, ref=GSEARCH),    # 404 with a Google ref: never a page view
        line("203.0.113.14", "/", ref=GSEARCH, ua=GOOGLEBOT),      # Googlebot UA: a search bot, not a visitor
        line(OWN, "/", ref=GSEARCH),                              # own machine: excluded entirely
        line(OWN, "/assets/hi.txt?r=9"),                          # own machine beacon: excluded too
    ], ignore=[OWN])
    d = days["2026-11-10"]
    invariants(d)
    assert d["google_ref_views"] == 2 and d["google_ref_verified"] == 1 and d["google_ref_unverified"] == 1, d
    # the pre-existing per-day stats must not have moved: four page views, two humans (both beaconed), two unverified.
    assert d["views"] == 4 and d["visitors"] == 4, d
    assert d["humans"] == 2 and d["beacons"] == 2, d
    assert d["human_views"] == 2 and d["unverified_views"] == 2, d
    assert d["search_bots"].get("Googlebot") == 1, d
    assert dict(d["referrers"]) == {"google.com": 2, "duckduckgo.com": 1}, d  # the general referrer row still counts google.com
    assert d["feed"] == 0 and d["llms_txt"] == 0, d


def test_ignore_ips_only_exclusion_is_what_removes_own_traffic():
    """The same log without FT_OBSERVE_IGNORE_IPS must fold the own-machine lines back in (proves exclusion, not a bug)."""
    lines = [
        line("203.0.113.10", "/", ref=GSEARCH),
        line("203.0.113.10", "/assets/hi.txt?r=1"),
        line("203.0.113.11", "/models/cat-jam", ref=GSEARCH),
        line("203.0.113.12", "/assets/hi.txt?r=2"),
        line("203.0.113.12", "/zh", ref="https://freetokens.fyi/"),
        line("203.0.113.13", "/", ref="https://duckduckgo.com/?q=x"),
        line("203.0.113.15", "/assets/app.css", ref=GSEARCH),
        line("203.0.113.16", "/gone", status=404, ref=GSEARCH),
        line("203.0.113.14", "/", ref=GSEARCH, ua=GOOGLEBOT),
        line(OWN, "/", ref=GSEARCH),
        line(OWN, "/assets/hi.txt?r=9"),
    ]
    d = parse(lines, ignore=())["2026-11-10"]  # nothing excluded
    invariants(d)
    assert d["views"] == 5 and d["humans"] == 3 and d["beacons"] == 3, d  # own view + own beacon now counted
    assert d["human_views"] == 3 and d["unverified_views"] == 2, d
    assert d["google_ref_views"] == 3 and d["google_ref_verified"] == 2 and d["google_ref_unverified"] == 1, d


def test_beacon_correlation_is_same_day_only():
    """A beacon on a later day must not retro-verify an earlier day's Google-referring view (OBSERVE.md §3: per IP x day)."""
    days = parse([
        line("203.0.113.11", "/models/cat-jam", ref=GSEARCH, day="10/Nov/2026"),  # no beacon on the 10th
        line("203.0.113.11", "/assets/hi.txt?r=1", day="11/Nov/2026"),            # beacon on the 11th
        line("203.0.113.11", "/", ref=GSEARCH, day="11/Nov/2026"),                # google-ref view on the 11th
    ])
    a, b = days["2026-11-10"], days["2026-11-11"]
    invariants(a); invariants(b)
    assert a["humans"] == 0 and a["google_ref_views"] == 1 and a["google_ref_verified"] == 0 and a["google_ref_unverified"] == 1, a
    assert b["humans"] == 1 and b["google_ref_views"] == 1 and b["google_ref_verified"] == 1 and b["google_ref_unverified"] == 0, b


def test_no_google_referrer_and_special_paths_read_zero():
    """Direct / own-site / other-engine traffic yields zero Google-referrals; favicon and robots.txt are never views."""
    days = parse([
        line("203.0.113.20", "/", ref="-", day="12/Nov/2026"),                          # direct view, no beacon
        line("203.0.113.21", "/assets/hi.txt?r=1", day="12/Nov/2026"),                  # beacon
        line("203.0.113.21", "/zh", ref="https://freetokens.fyi/x", day="12/Nov/2026"),  # own-site view, human
        line("203.0.113.30", "/favicon.svg", ref=GSEARCH, day="12/Nov/2026"),          # favicon with a Google ref: not a view
        line("203.0.113.31", "/robots.txt", ref=GSEARCH, day="12/Nov/2026"),           # robots.txt with a Google ref: not a view
    ])
    d = days["2026-11-12"]
    invariants(d)
    assert d["views"] == 2 and d["humans"] == 1 and d["human_views"] == 1 and d["unverified_views"] == 1, d
    assert d["google_ref_views"] == 0 and d["google_ref_verified"] == 0 and d["google_ref_unverified"] == 0, d


def test_fetch_pool_beacon_drops_google_ref_verified():
    """A beaconed IP with >= POOLED_IP_VIEWS page views is a fetch pool: its Google-referring views are NOT verified.

    cpl caliber (FTOBSERVE-1211 §4.2): google_ref_verified uses the *same* POOLED_IP_VIEWS call as human_views — a
    pooled IP is not a person even with a Google referrer, so those views move to google_ref_pooled, off both verified
    and human_views. Without the beacon the pool would never be human_views; without this split a beacon would fake it.
    """
    pool = "203.0.113.40"  # a beaconed IP a scraper farm drove to POOLED_IP_VIEWS page views in one day
    lines = [line(pool, "/assets/hi.txt?r=40")] + [line(pool, "/", ref=GSEARCH) for _ in range(observe.POOLED_IP_VIEWS)]
    lines += [line("203.0.113.10", "/assets/hi.txt?r=1"), line("203.0.113.10", "/", ref=GSEARCH)]  # one real verified human
    d = parse(lines)["2026-11-10"]
    invariants(d)
    assert d["pooled_ips"] == 1 and d["pooled_views"] == observe.POOLED_IP_VIEWS, d
    assert d["human_views"] == 1, d  # only the non-pooled human's views; the pool's 8 land in pooled_views, not here
    # grfv exclusion: the pool also sent the count request, so a naive 'verified' would call all 9 views people.
    assert d["google_ref_views"] == observe.POOLED_IP_VIEWS + 1, d
    assert d["google_ref_verified"] == 1, d
    assert d["google_ref_pooled"] == observe.POOLED_IP_VIEWS, d
    assert d["google_ref_unverified"] == 0, d


def test_is_google_referrer_host_matching():
    yes = ["https://www.google.com/search?q=x", "https://google.fr/x", "https://www.google.co.uk/search",
           "http://google.de/", "https://m.google.com/", "https://www.google.com.hk/?q=1"]
    no = ["https://news.google.com/rss", "https://notgoogle.com/", "https://google.com.example.com/x",
          "https://duckduckgo.com/", "https://freetokens.fyi/", "-", "", "google.com"]
    assert [observe.is_google_referrer(r) for r in yes] == [True] * len(yes), yes
    assert [observe.is_google_referrer(r) for r in no] == [False] * len(no), no


def test_output_never_carries_a_raw_ip():
    """Referral counts are aggregated: no dotted-quad (real or synthetic) may surface in the JSON the report reads."""
    import json
    import re
    days = parse([line("203.0.113.10", "/", ref=GSEARCH), line("203.0.113.10", "/assets/hi.txt?r=1")], ignore=[OWN])
    assert re.search(r"\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}", json.dumps(days)) is None, "an IP leaked into parse_logs output"


def main():
    n = 0
    for k, f in sorted(globals().items()):
        if k.startswith("test_"):
            f()
            n += 1
            print("ok", k)
    print(f"ok: {n} tests")


if __name__ == "__main__":
    main()
