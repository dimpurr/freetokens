"""observe.py DNT/GPC log format P3: new nginx lines end with `$http_dnt $http_sec_gpc` (bare fields after the
UA quote: `"UA" 1 0`, missing header -> `-`); old lines end at the UA quote. Both formats coexist in the log for
60 days, so the parser must count old lines unchanged and expose `dnt_human_views` for DNT=1 human page views
(same beaconed, non-pooled IP caliber as human_views). The weekly report prints the DNT ceiling line.

These are anonymous synthetic combined-log lines (RFC 5737 documentation addresses, no real IPs).
Run: python3 tests/test_observe_dnt.py (stdlib only, exit 0 = pass). Needs no network and no private files.
"""
import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import observe

CHROME = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/121.0.0.0 Safari/537.36"


def old_line(ip, path, status=200, ref="-", ua=CHROME, day="10/Nov/2026"):
    return f'{ip} - - [{day}:00:00:00 +0000] "GET {path} HTTP/1.1" {status} 512 "{ref}" "{ua}"\n'


def new_line(ip, path, dnt, gpc, status=200, ref="-", ua=CHROME, day="10/Nov/2026"):
    return f'{ip} - - [{day}:00:00:00 +0000] "GET {path} HTTP/1.1" {status} 512 "{ref}" "{ua}" {dnt} {gpc}\n'


def parse(lines, ignore=()):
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


def mixed_lines(day="10/Nov/2026"):
    """Old lines (no suffix) + new DNT/GPC lines, hand-counted:
      .10 old: beacon + 2 page views            -> human_views 2 (old format still counted)
      .11 old: 1 page view, no beacon           -> unverified 1
      .12 new 1 0: beacon + 1 page view         -> human_views 1, dnt_human_views 1
      .13 new 0 1: beacon + 2 page views        -> human_views 2, dnt_human_views 0
      .14 new - -: beacon + 1 page view         -> human_views 1, dnt_human_views 0 (missing header)
      .15 new 1 -: 1 page view, no beacon       -> unverified 1 (DNT=1 but not a human that day)
    Totals: views 8, humans 4, human_views 6, unverified_views 2, dnt_human_views 1.
    """
    return [
        old_line("203.0.113.10", "/assets/hi.txt?r=1", day=day),
        old_line("203.0.113.10", "/", day=day),
        old_line("203.0.113.10", "/zh", day=day),
        old_line("203.0.113.11", "/models/cat-jam", day=day),
        new_line("203.0.113.12", "/assets/hi.txt?r=2", "1", "0", day=day),
        new_line("203.0.113.12", "/", "1", "0", day=day),
        new_line("203.0.113.13", "/assets/hi.txt?r=3", "0", "1", day=day),
        new_line("203.0.113.13", "/", "0", "1", day=day),
        new_line("203.0.113.13", "/zh", "0", "1", day=day),
        new_line("203.0.113.14", "/assets/hi.txt?r=4", "-", "-", day=day),
        new_line("203.0.113.14", "/", "-", "-", day=day),
        new_line("203.0.113.15", "/models/cat-jam", "1", "-", day=day),
    ]


def test_old_lines_still_count_and_new_dnt_human_views():
    days = parse(mixed_lines())
    d = days["2026-11-10"]
    assert "dnt_human_views" in d, "days structure missing dnt_human_views key: %r" % sorted(d)
    assert d["views"] == 8, d
    assert d["humans"] == 4 and d["beacons"] == 4, d
    assert d["human_views"] == 6, d  # old lines (.10) still count: 2 of these 6 are old-format views
    assert d["unverified_views"] == 2, d
    assert d["dnt_human_views"] == 1, d  # only .12 (DNT=1, beaconed human)
    assert 0 <= d["dnt_human_views"] <= d["human_views"], d


def test_old_only_day_reads_zero_dnt():
    lines = [
        old_line("203.0.113.20", "/assets/hi.txt?r=1", day="11/Nov/2026"),
        old_line("203.0.113.20", "/", day="11/Nov/2026"),
    ]
    d = parse(lines)["2026-11-11"]
    assert "dnt_human_views" in d, d
    assert d["human_views"] == 1 and d["dnt_human_views"] == 0, d


def _stub_external():
    observe.health = lambda *a, **k: {"checked": "2026-11-10T00:00+00:00", "pages": {"/": 200}, "problems": [],
                                      "stale_lanes": [], "stale_offers": [], "deployed_build": "test"}
    observe.posthog = lambda *a, **k: {"events": [], "outbound": [], "pages": [], "browser": []}
    observe.gsc = lambda *a, **k: {"start": "2026-11-03", "end": "2026-11-09", "clicks": 0, "impressions": 0,
                                   "position": None, "queries": [], "pages": []}
    observe.bing = lambda *a, **k: {"clicks": 0, "impressions": 0, "queries": [], "days": 0}
    observe.links = lambda *a, **k: {"checked": 0, "broken": [], "blocked_for_bots": []}


def _weekly_report(lines):
    _stub_external()
    with tempfile.TemporaryDirectory() as d:
        old_snap = os.environ.get("FT_OBSERVE_SNAPSHOT_DIR")
        os.environ["FT_OBSERVE_SNAPSHOT_DIR"] = d
        try:
            logf = Path(d) / "freetokens.test.log"
            logf.write_text("".join(lines))
            text = observe.report("weekly", [str(logf)], None)
            snaps = list((Path(d) / "weekly").glob("*.json"))
            snap = json.loads(snaps[-1].read_text()) if snaps else {}
            return text, snap
        finally:
            if old_snap is None:
                os.environ.pop("FT_OBSERVE_SNAPSHOT_DIR", None)
            else:
                os.environ["FT_OBSERVE_SNAPSHOT_DIR"] = old_snap


def test_weekly_report_dnt_line_and_snapshot():
    text, snap = _weekly_report(mixed_lines())
    want = "dnt human_views: 1 (17% of human_views)"
    assert want in text, "missing %r in report:\n%s" % (want, text)
    assert "dnt_human_views" in snap and snap["dnt_human_views"] == 1, snap


def test_weekly_report_zero_human_views_shows_dash():
    lines = [old_line("203.0.113.30", "/", day="12/Nov/2026")]  # unverified view only, no beacon
    text, _ = _weekly_report(lines)
    want = "dnt human_views: 0 (— of human_views)"
    assert want in text, "missing %r in report:\n%s" % (want, text)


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
