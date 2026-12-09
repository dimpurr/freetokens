"""SCAN-PATCH-1208 tests for tools/evidence_scan.py: reasoning tiers, best-of-effort merge, tbench parsing,
ETag reuse, and the heartbeat lane re-read. Stdlib only, exit 0 = pass, no network and no private files
(the HTTP paths are exercised against a fake urlopen, the watch test reads the repo's own data/*.json).

Run: python3 tests/test_evidence_scan.py
"""
import json
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import evidence_scan as es

TBENCH_HTML = """
<html><head><title>Terminal-Bench 4.1</title></head><body><p>The official leaderboard for Terminal-Bench 4.1</p>
<table><tbody>
<tr><th>Rank</th><th>Model</th><th>Harness</th><th>Score</th><th>Date</th><th>Tokens</th><th>Cost</th></tr>
<tr><td><span>22</span></td><td><span><a href="https://docs.example/glm-5.3">GLM-5.3</a><span>(<!-- -->max<!-- -->)</span></span></td><td><a href="https://example/cc">Claude Code</a></td><td><div><div><span><strong>41.2%</strong></span><span>&#177; 3.3%</span></div></div></td><td>Aug 14, 2026</td><td>8.7B</td><td>$2.7k</td></tr>
<tr><td><span>49</span></td><td><span>Hy4 Flash<span>(<!-- -->none<!-- -->)</span></span></td><td><a href="https://example/msa">mini-swe-agent</a></td><td><div><div><span><strong>11.8%</strong></span><span>&#177; 2.8%</span></div></div></td><td>Nov 16, 2026</td><td>1.2B</td><td>$0.1k</td></tr>
<tr><td><span>25</span></td><td><span>DeepSeek V4.1 Flash 1017<span>(<!-- -->max<!-- -->)</span></span></td><td><a href="https://example/cc">Claude Code</a></td><td><div><div><span><strong>38.5%</strong></span><span>&#177; 3.8%</span></div></div></td><td>Oct 17, 2026</td><td>4.0B</td><td>$1.1k</td></tr>
</tbody></table>
"""


def cand(mid, bid, value, url, **extra):
    return dict(model=mid, url=url, benchmark=bid, value=value, source_kind="independent", fetched="2026-12-08", detail="", **extra)


def test_effort_suffix_is_a_lookup_key_not_a_rewrite():
    # item 1: the tier must survive into the candidate, and _none/_minimal must become visible (FTI-PATROL-1208 §6.5)
    for raw, stem, tier in [("gpt-oss-20b_medium", "gpt-oss-20b", "medium"),
                            ("gpt-oss-20b_low", "gpt-oss-20b", "low"),
                            ("gpt-oss-20b_high", "gpt-oss-20b", "high"),
                            ("qwen3.5-397b-a17b_none", "qwen3.5-397b-a17b", "none"),
                            ("gemma-4-31b-it_minimal", "gemma-4-31b-it", "minimal"),
                            ("qwen2.5-7b-instruct", "qwen2.5-7b-instruct", "default"),
                            ("Llama-3.3-70B-Instruct", "Llama-3.3-70B-Instruct", "default"),
                            ("medium_matter_model", "medium_matter_model", "default")]:
        assert es.stem_of(raw) == stem and es.effort_of(raw) == tier, (raw, es.stem_of(raw), es.effort_of(raw))


def test_merge_keeps_one_best_of_effort_row_per_tier_group():
    rows = [cand("gpt-oss-20b", "gpqa_diamond", 53.1566, "https://epoch.ai/benchmarks", raw_model="gpt-oss-20b_low", effort="low"),
            cand("gpt-oss-20b", "gpqa_diamond", 60.7955, "https://epoch.ai/benchmarks", raw_model="gpt-oss-20b_medium", effort="medium"),
            cand("gpt-oss-20b", "gpqa_diamond", 45.9596, "https://epoch.ai/benchmarks", raw_model="gpt-oss-20b_high", effort="high")]
    out = es.merge_tiers([dict(r) for r in rows])
    assert len(out) == 1, out
    assert out[0]["value"] == 60.7955 and out[0]["raw_model"] == "gpt-oss-20b_medium", out[0]
    assert out[0]["efforts"] == {"gpt-oss-20b_low": 53.1566, "gpt-oss-20b_medium": 60.7955, "gpt-oss-20b_high": 45.9596}
    assert out[0]["tiers"] == 3
    assert "needs_review" not in out[0]  # a clean best-of-effort pick is not a review case


def test_merge_never_mixes_two_sources_under_one_benchmark_name():
    # FTI-PATROL-1208 §6.1: gpqa_diamond is Epoch's Inspect run, OpenRouter's page and Vals AI's re-run
    rows = [cand("gpt-oss-20b", "gpqa_diamond", 60.7955, "https://epoch.ai/benchmarks", raw_model="gpt-oss-20b_medium"),
            cand("gpt-oss-20b", "gpqa_diamond", 66.6, "https://openrouter.ai/benchmarks/gpqa-diamond")]
    assert len(es.merge_tiers([dict(r) for r in rows])) == 2


def test_merge_without_scores_publishes_every_row_flagged():
    rows = [cand("m1", "b1", None, "u", raw_model="m1_low"), cand("m1", "b1", 12.0, "u", raw_model="m1_high")]
    out = es.merge_tiers([dict(r) for r in rows])
    assert len(out) == 2 and all(x["needs_review"] is True for x in out), out


def test_tbench_rows_keep_harness_effort_and_ci():
    rows = es.tbench_rows(TBENCH_HTML)
    assert [r["model_stem"] for r in rows] == ["GLM-5.3", "Hy4 Flash", "DeepSeek V4.1 Flash 1017"], rows
    assert rows[0]["score"] == 41.2 and rows[0]["ci_pp"] == 3.3 and rows[0]["harness"] == "Claude Code"
    assert rows[0]["effort"] == "max" and rows[1]["effort"] == "none"
    assert rows[2]["run_date"] == "Oct 17, 2026" and rows[2]["rank"] == 25
    assert es.tbench_version("The official leaderboard for Terminal-Bench 4.1") == "terminal_bench_4_1"
    assert es.tbench_version("nothing here") == "terminal_bench"


def test_dated_suffix_near_match_is_a_hint_only():
    # ADR-037: `DeepSeek V4.1 Flash 1017` may be the tracked model's snapshot, or a separate model: review, never assume
    stem = "DeepSeek V4.1 Flash 1017"
    assert es.DATED_SUFFIX.sub("", stem) == "DeepSeek V4.1 Flash"
    assert es.DATED_SUFFIX.sub("", "GLM-5.3") == "GLM-5.3"


def test_tbench_candidates_publishes_harness_and_flags_the_near_match():
    got = []

    def add(mid, url, bid, val, kind, extra="", **fields):  # same shape as the add() inside main()
        got.append(dict(model=mid, url=url, benchmark=bid, value=val, source_kind=kind, detail=extra, **fields))

    names = {es.norm("Hy4 flash"): {"hy4-flash"}, es.norm("DeepSeek V4.1 Flash"): {"deepseek-v4.1-flash"}}
    bid, hits = es.tbench_candidates(TBENCH_HTML, names, add)
    assert bid == "terminal_bench_4_1" and hits == 2, (bid, hits)  # the board's own version, never terminal_bench_2_1
    exact = next(x for x in got if x["model"] == "hy4-flash")
    near = next(x for x in got if x["model"] == "deepseek-v4.1-flash")
    assert exact["value"] == 11.8 and exact["harness"] == "mini-swe-agent" and exact["effort"] == "none"
    assert exact["raw_model"] == "Hy4 Flash ( none )" and exact["run_date"] == "Nov 16, 2026" and exact["ci_pp"] == 2.8
    assert "needs_review" not in exact and "ADR-037" not in exact["detail"]
    assert near["needs_review"] is True and "ADR-037" in near["detail"] and near["value"] == 38.5
    assert near["raw_model"] == "DeepSeek V4.1 Flash 1017 ( max )"


def test_fetch_reuses_body_on_304():
    seen = {}

    class Res:
        def __init__(s, body, etag): s.body, s.etag = body, etag

        def read(s, n): return s.body

        @property
        def headers(s): return {"ETag": s.etag} if s.etag else {}

        def __enter__(s): return s

        def __exit__(s, *a): return False

    def urlopen(req, timeout=None):
        seen["cond"] = req.get_header("If-none-match")
        if seen["cond"] == "W/1":
            raise urllib.error.HTTPError(req.full_url, 304, "Not Modified", {}, None)
        return Res(b"zip-bytes", seen.get("etag", "W/1"))

    real_urlopen, real_cache = urllib.request.urlopen, es.CACHE
    with tempfile.TemporaryDirectory() as td:
        try:
            urllib.request.urlopen = urlopen
            es.CACHE = Path(td)
            body, tag = es.fetch("https://epoch.ai/data/benchmark_data.zip")
            assert body == b"zip-bytes" and tag == "W/1" and seen["cond"] is None
            assert es.get("https://epoch.ai/data/benchmark_data.zip") == b"zip-bytes"  # served from the 304 path
            assert seen["cond"] == "W/1", "the second request must carry If-None-Match"
            assert es.ETAGS["https://epoch.ai/data/benchmark_data.zip"] == "W/1"  # published for drift-proofing (§6.8)
        finally:
            urllib.request.urlopen = real_urlopen
            es.CACHE = real_cache


def test_tbench_runs_stub_is_not_implemented():
    try:
        es.tbench_runs()
    except NotImplementedError:
        return
    raise AssertionError("the key-required Terminal-Bench half must stay an unexecuted stub")


def test_heartbeat_list_re_reads_lanes_and_drops_this_runs_gone():
    # item 5 (FTI-PATROL-1208 §6.3): the list must follow lanes.json as it is now, not as main() read it earlier
    sys.path.insert(0, str(ROOT))
    import watch
    try:
        import build  # screen() calls build.load(); build.py uses 3.12+ f-strings, so this test is interpreter-gated
    except SyntaxError as e:
        print(f"skip test_heartbeat_list_re_reads_lanes_and_drops_this_runs_gone: build.py needs Python 3.12+ ({e.lineno})")
        return
    lanes = json.loads((ROOT / "data/lanes.json").read_text())
    ft = json.loads((ROOT / "data/ft_scores.json").read_text())["scores"]
    full = watch.screen()
    if not full:
        raise AssertionError("screen() found nothing to list; the test needs the repo's own lanes.json")
    # cheap prefilter so the probe does not call screen() once per lane: status we would list, score at the bar
    probe = [l for l in lanes if l["status"] in ("live", "listed", "overdue")
             and (ft.get(l["model"]) or {}).get("status") == "ok"
             and ((ft.get(l["model"]) or {}).get("center") or 0) >= watch.POOL_BAR]
    assert probe, "no lane reaches POOL_BAR in this checkout"
    dropped = next((l for l in probe if len(watch.screen(gone=[{"lane": l["id"]}])) == len(full) - 1), None)
    assert dropped, "a listed lane that screen() lists must disappear when it is named in gone[]"
    with tempfile.TemporaryDirectory() as td:
        (Path(td) / "data").mkdir()
        cut = [dict(x) for x in lanes]
        for x in cut:
            if x["id"] == dropped["id"]:
                x["status"] = "ended"
        (Path(td) / "data/lanes.json").write_text(json.dumps(cut))
        real_root, watch.ROOT = watch.ROOT, Path(td)  # no re-import: screen() must read lanes.json per call
        try:
            assert len(watch.screen()) == len(full) - 1, "screen() must re-read lanes.json at call time"
        finally:
            watch.ROOT = real_root


def main():
    n = 0
    for k, f in sorted(globals().items()):
        if k.startswith("test_") and f is not test_evidence_scan:
            f()
            n += 1
            print("ok", k)
    print(f"ok: {n} tests")


def test_evidence_scan():
    main()  # the wrapper a bare `pytest tests/` collects, same as tests/test_meter_pool.py does


if __name__ == "__main__":
    main()
