"""WATCH-FIX-1209 tests for tools/watch.py: the $0 judgement on OpenCode, the re-opened (ended) lane alert,
the page watch, the SiliconFlow catalogue reader, and the run history of WATCHHIST-1214 / WATCHHIST2-1214.
Stdlib only, exit 0 = pass, no network and no API key (every fetch is answered by a fake get(), an empty
CATALOGUES, or is a canned HTTPError such as the Qoder 404).

Run: python3 tests/test_watch.py

Each test names the bug it holds shut, with the day it was seen (dev-test SOP §1.6: a fix test must have been
red on the old code first — the four WATCH-FIX-1209 tests were red against 069e01949 on 2026-12-09, the three
history tests against 8d15ce7d1 on 2026-12-14, and the same three against the WATCHHIST-1214 code on 2026-12-14
after cpl 6f600cf8 ruled that every run is kept.
"""
import datetime as dt
import json
import sys
import tempfile
import urllib.error
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import watch

REAL_GET = watch.get


@contextmanager
def fake_http(pages):
    """Answer get() from {substring-in-url: body or Exception}; anything else is a test failure."""
    def get(url, timeout=60, headers=None):
        for key, body in pages.items():
            if key in url:
                if isinstance(body, Exception):
                    raise body
                return body
        raise AssertionError(f"test has no canned answer for {url}")
    watch.get = get
    try:
        yield
    finally:
        watch.get = REAL_GET


def model(mid, inp, outp):
    """One OpenCode catalogue entry, priced the way opencode.ai ships it."""
    return {"id": mid, "name": mid, "type": "chat",
            "cost": {"text": {"input": {"price": inp}, "output": {"price": outp}}}}


def or_model(mid, name=None, prompt="0", completion="0", modalities=("text",)):
    """One OpenRouter /api/v1/models entry: a $0 text model unless priced or shaped otherwise."""
    return {"id": mid, "name": name or mid,
            "pricing": {"prompt": prompt, "completion": completion},
            "architecture": {"output_modalities": list(modalities)}}


def kilo_model(mid, name=None, is_free=True, prompt="0.000000000000", completion="0.000000000000", modalities=("text",)):
    """One Kilo /api/gateway/models entry: a $0 text model unless flagged, priced or shaped otherwise.
    Kilo writes a free price as the long zero `0.000000000000`, which nzero() reads and string zero() does not."""
    return {"id": mid, "name": name or mid, "isFree": is_free,
            "pricing": {"prompt": prompt, "completion": completion},
            "architecture": {"output_modalities": list(modalities)}}


def test_opencode_free_is_a_published_price_not_an_id_suffix():
    # item 1, WATCH-FIX-1209: the read kept only ids ending in "-free", so OpenCode Go's `beam-contributor`
    # (published 0/0 under a plain id) was missing and our listed lane beam-contributor-go was reported
    # 🕳️ gone on 2026-12-09 while it was free.
    body = json.dumps({"data": [model("muse-ember-1.1-free", 0, 0),      # free, with the suffix
                                model("beam-contributor", 0, 0),          # free, plain id
                                model("big-pickle", 0, 0),               # free, plain id, was a hard-coded name
                                model("qwen4-max", 0.5, 1.25),           # billed
                                model("hy4-flash", 0, 0.6),              # free input only: not a $0 lane
                                {"id": "no-cost-field", "name": "shape changed"}]})
    with fake_http({"opencode.ai": body}):
        got = watch.opencode("https://opencode.ai/zen/go/v1/models", "opencode-go")
    assert set(got) == {"opencode-go/muse-ember-1.1-free", "opencode-go/beam-contributor",
                        "opencode-go/big-pickle"}, sorted(got)


def test_opencode_complains_when_the_catalogue_stops_publishing_prices():
    # item 1 guard: an empty free list must not read as "every tracked lane left" (a false 🕳️ for all of them)
    body = json.dumps({"data": [{"id": "a-free"}, {"id": "b-free"}]})
    try:
        with fake_http({"opencode.ai": body}):
            watch.opencode("https://opencode.ai/zen/v1/models", "opencode")
    except RuntimeError as e:
        assert "price" in str(e).lower(), str(e)
    else:
        raise AssertionError("a catalogue that publishes no prices must raise, not return an empty free list")


def test_openrouter_drops_the_tilde_routing_alias_that_would_re_report_every_day():
    # WATCHALIAS-1210 (VERIFY-1210 §1.5/§5.2): OpenRouter ships `~`-prefixed routing aliases such as
    # `~recursive/flint-latest:free` — a pointer to a family's newest model, not an independent $0 supply.
    # openrouter() kept it, so main()'s 🆕 judgement saw a free id that is never tracked nor IGNORE'd and would
    # re-report it 🆕 every day from 2026-12-11. A routing alias is meta, exactly like the `openrouter/` ids
    # openrouter() already drops, so it must never enter the free inventory that feeds the 🆕 judgement.
    # Red against e4ee0d688 (the alias was kept); green after openrouter() drops the `~` prefix.
    body = json.dumps({"data": [
        or_model("~recursive/flint-latest:free", "Flint Latest (free)"),   # the routing alias: must be dropped
        or_model("recursive/flint-v1.1:free", "Flint v1.1 (free)"),        # the concrete $0 lane (VERIFY-1210 new #2): kept
        or_model("deepseek/deepseek-v4:free", "DeepSeek V4 (free)"),       # an ordinary free id: must not be misfired
        or_model("openrouter/auto"),                                       # routing pseudo-model: already excluded
        or_model("openai/gpt-4o-mini", prompt="0.15", completion="0.6"),   # billed: not free
        or_model("google/lyria-3-pro-preview", modalities=("audio",)),     # not a text model
    ]})
    with fake_http({"openrouter.ai/api/v1/models": body}):
        free = watch.openrouter()
    assert "~recursive/flint-latest:free" not in free, sorted(free)     # the alias must not reach the 🆕 judgement
    assert set(free) == {"recursive/flint-v1.1:free", "deepseek/deepseek-v4:free"}, sorted(free)


def test_kilo_drops_the_tilde_routing_alias_that_would_re_report_every_day():
    # KILOALIAS-1218 (cpl aeb9b534 ruling (a) on VERIFY-1218 §4/§6.1): the Kilo catalogue started shipping
    # `~`-prefixed routing aliases of its own — 26 of its 471 ids, of which `~recursive/flint-latest:free` and
    # `~z-ai/glm-latest:free` are isFree and 0/0. kilo() dropped only the `kilo-auto/` and `openrouter/` router
    # pseudo-models, so both aliases entered the free inventory and main()'s 🆕 judgement re-reports the same two
    # ids every day from 2026-12-19: each alias points at a lane we already list (`recursive/flint-v1.1:free`,
    # `z-ai/glm-5.3:free`), and no `~` id has ever been tracked or IGNORE'd — WATCHALIAS-1210's rule, now the
    # same calibre on both channels. Red against 5d2fc2032 (both aliases were kept); green after kilo().
    body = json.dumps({"data": [
        kilo_model("~recursive/flint-latest:free", "Recursive: Flint Latest (free)"),  # the alias: must be dropped
        kilo_model("~z-ai/glm-latest:free", "Z.ai: GLM Latest (free)"),                # the other $0 alias: dropped
        kilo_model("~deepseek/deepseek-latest", "DeepSeek Latest", prompt="0.1", completion="0.3"),  # alias, billed
        kilo_model("recursive/flint-v1.1:free", "Recursive: Flint 1.1 (free)"),        # its target, a listed lane: kept
        kilo_model("z-ai/glm-5.3:free", "Z.ai: GLM 5.3 (free)"),                       # the other target: kept
        kilo_model("deepseek/deepseek-v3.2", "DeepSeek V3.2"),                         # an ordinary free id: kept
        kilo_model("kilo-auto/fast", "Kilo Auto (fast)"),                              # router pseudo-model: excluded
        kilo_model("openrouter/auto", "OpenRouter Auto"),                              # router pseudo-model: excluded
        kilo_model("anthropic/claude-sonnet-4.5", "Claude Sonnet 4.5", is_free=False, prompt="3", completion="15"),
        kilo_model("google/lyria-3-pro-preview", "Lyria 3 Pro", modalities=("audio",)),  # not a text model
    ]})
    with fake_http({"api.kilo.ai/api/gateway/models": body}):
        free = watch.kilo()
    assert not [k for k in free if k.startswith("~")], sorted(free)   # no routing alias reaches the 🆕 judgement
    assert set(free) == {"recursive/flint-v1.1:free", "z-ai/glm-5.3:free", "deepseek/deepseek-v3.2"}, sorted(free)


def test_a_music_model_that_is_free_on_openrouter_never_reaches_the_new_list():
    # WATCHFIX2-1216 A (cpl 6af3f685, on VERIFY-1216 §2 new②): OpenRouter listed google/lyria-4 at $0 on
    # 2026-12-16, a music-generation model of the lyria-3 family whose two older ids are IGNORE'd as "music
    # model". Its architecture.output_modalities is ["text","audio"] - it carries text - so openrouter()'s
    # existing "text in output" guard can never drop it: it passed that guard into the 🆕 list. The ruling
    # silences it the documented way, one IGNORE line. Red against cd34ffe42: lyria-4 reached latest.json new.
    body = json.dumps({"data": [
        or_model("google/lyria-4", "Google: Lyria 4", modalities=("text", "audio")),  # the shipped shape
        or_model("deepseek/deepseek-v4:free", "DeepSeek V4 (free)"),  # control: an ordinary $0 text model
    ]})
    with tempfile.TemporaryDirectory() as td, fake_http({"openrouter.ai/api/v1/models": body}):
        out, argv, cats = Path(td), watch.sys.argv, watch.CATALOGUES
        try:
            watch.CATALOGUES = {"OpenRouter": (watch.openrouter, "full")}
            watch.sys.argv = ["watch.py", f"--out={out}"]
            watch.main()
            new = {x["model_id"] for x in json.loads((out / "latest.json").read_text())["new"]}
        finally:
            watch.sys.argv, watch.CATALOGUES = argv, cats
    assert "google/lyria-4" not in new, sorted(new)
    assert "deepseek/deepseek-v4:free" in new, sorted(new)  # the control proves the run reports; only the music id is silenced


def test_a_closed_lane_that_came_back_at_zero_is_reported():
    # item 2, WATCH-FIX-1209: `back` was built from `new`, and `new` skips every tracked model_id, so an ended
    # lane returning to $0 could never be reported. Precedent: gemma-4-31b-it-kilo went ended→listed on
    # 2026-12-08 when the same id came back at $0.
    lanes = [{"id": "bunny-go", "channel": "OpenCode Go", "model_id": "opencode-go/space-bunny-free", "status": "ended"},
             {"id": "beam-contributor-go", "channel": "OpenCode Go", "model_id": "opencode-go/beam-contributor", "status": "listed"},
             {"id": "iceman-contributor-go", "channel": "OpenCode Go", "model_id": "opencode-go/iceman-contributor-free", "status": "unavailable"},
             {"id": "longcat-go", "channel": "OpenCode Go", "model_id": "opencode-go/longcat-2.5-free", "status": "ended"},
             {"id": "reflection-aihubmix", "channel": "AIHubMix", "model_id": "opencode-go/space-bunny-free", "status": "ended"}]
    free = {"opencode-go/space-bunny-free": "space-bunny-free",
            "opencode-go/beam-contributor": "beam-contributor",
            "opencode-go/iceman-contributor-free": "iceman-contributor-free"}
    got = watch.reopen_candidates(lanes, "OpenCode Go", free, "full")
    assert [x["lane"] for x in got] == ["bunny-go"], got          # only the ended lane that is back
    assert got[0]["note"] == watch.WATCH_RETURN[("OpenCode Go", "opencode-go/space-bunny-free")], got[0]
    assert watch.reopen_candidates(lanes, "AIHubMix", {"opencode-go/space-bunny-free": "x"}, "gone") == []
    assert watch.reopen_candidates(lanes, "OpenCode Go", {}, "full") == []


def test_the_retired_qoder_page_is_not_polled_again():
    # item 3, WATCH-FIX-1209: https://docs.qoder.com/zh/events/flashoffer answers 404 (checked 2026-12-09T17:22Z)
    # and the promo it watched ended 2026-11-06, so the entry is retired; its ⚠️ line made the daily report
    # non-empty every day.
    assert watch.PAGES == {} or all("flashoffer" not in url for url, _k in watch.PAGES.values()), watch.PAGES


def test_a_dead_page_alerts_once_and_a_network_blip_still_alerts():
    # item 3, WATCH-FIX-1209: a 404 is not a transient failure. The daily report is delivered only when it is
    # non-empty, so a permanent 404 would post to Telegram every day until a human removed the entry.
    pages = {"docs.example": urllib.error.HTTPError("https://docs.example/promo", 404, "Not Found", None, None)}
    name = "Test · promo"
    real, watch.PAGES = watch.PAGES, {name: ("https://docs.example/promo", "结束")}
    try:
        with fake_http(pages), tempfile.TemporaryDirectory() as td:
            out = Path(td)
            first, second = watch.page_changes(out), watch.page_changes(out)
            assert len([x for x in first if "404" in x]) == 1, first
            assert not [x for x in second if "404" in x], second
            # an entry removed from PAGES leaves nothing behind in the state file
            watch.PAGES = {}
            watch.page_changes(out)
            assert json.loads((out / "pages.json").read_text()) == {}
            # a network error is not a gone page: it keeps alerting
            pages["docs.example"] = OSError("timed out")
            watch.PAGES = {name: ("https://docs.example/promo", "结束")}
            assert len([x for x in watch.page_changes(out) if "could not read" in x]) == 1
    finally:
        watch.PAGES = real


def sf_row(name, price, sub="chat", display=None):
    return {"modelName": name, "modelId": str(abs(hash(name)) % 10**10), "price": str(price), "subType": sub,
            "DisplayName": display or name, "type": "text", "status": "normal", "deprecatedTime": ""}


def test_siliconflow_reads_the_list_out_of_the_page_payload():
    # item 4, WATCH-FIX-1209: siliconflow.cn moved its model list into the Next.js flight payload (one more
    # escape level, and modelId is no longer the first key), so the string surgery found nothing and the channel
    # failed 13 days straight (source_failures.json streak 13 at 2026-12-09).
    rows = [sf_row("Qwen/Qwen3.5-4B", "0"),                      # free, absent from the pricing table → weak
            sf_row("tencent/Hunyuan-MT-7B", "0"),                # free, the pricing table says 免费
            sf_row("zai-org/GLM-5.3-Flash", "0"),                # directory 0, pricing table ¥ → conflict, not free
            sf_row("MiniMax/MiniMax-M3", "1.5"),                 # billed
            sf_row("BAAI/bge-m3", "0", sub="embedding")]         # not a chat model
    payload = '5:["$",{"data":' + json.dumps(rows, ensure_ascii=False) + "}"
    page = '<html><body><script>self.__next_f.push([1,' + json.dumps(payload) + '])</script></body></html>'
    pricing = ('<html><body><div class="x"><div class="md:hidden">tencent/Hunyuan-MT-7B</div>'
               '<span>免费</span></div><div class="md:hidden">zai-org/GLM-5.3-Flash</div>'
               '<span>¥ 0.80</span></div></body></html>')
    with fake_http({"siliconflow.cn/models": page, "siliconflow.cn/pricing": pricing}):
        free = watch.siliconflow()
    assert sorted(free) == ["Qwen/Qwen3.5-4B", "tencent/Hunyuan-MT-7B"], sorted(free)
    assert sorted(watch.SF_CONFLICTS) == [("zai-org/GLM-5.3-Flash", "0.80")], watch.SF_CONFLICTS
    assert watch.SF_WEAK == {"Qwen/Qwen3.5-4B"}, watch.SF_WEAK
    assert watch.sf_model_list(page)[0]["modelName"] == "Qwen/Qwen3.5-4B"


def sf_row_new(mid, prices):
    """One row of the pricing table as siliconflow.cn's 2026-12-16 build ships it: prices=["0.80",…] renders
    ¥ cells, prices=[None,None] renders 免费 cells. The class-name hashes (__t6J_9, __eAK3f, __VpNfK) are
    CSS-module build suffixes that change with every rebuild, so the parser must anchor on the prefix only."""
    cells = "".join('<div class="PricingSection_cell__eAK3f"><span class="PricingSection_freePrice__eegpe">免费</span></div>'
                    if p is None else
                    f'<div class="PricingSection_cell__eAK3f"><span class="PricingSection_priceValue__VpNfK">¥ {p}</span></div>'
                    for p in prices)
    return ('<div id="pricing-row-text-1" class="PricingSection_row__fa4eh"><div class="PricingSection_model__butZY">'
            f'<a href="https://cloud.siliconflow.cn/models?target={mid.replace("/", "%2F")}" title="{mid}">'
            f'{mid.split("/")[-1]}</a><div class="PricingSection_identifier__t6J_9">{mid}</div></div>{cells}</div>')


def test_siliconflow_pricing_table_cross_check_reads_the_new_page_build():
    # WATCHFIX2-1216 B (VERIFY-1216 §3/§5): the 2026-12-16 page build replaced the `md:hidden">id</div>` rows
    # with PricingSection_identifier__<hash> divs, the cross-check regex matched 0 rows, price_table stayed
    # empty, all 11 directory-$0 models fell to weak evidence and the conflict gate ran silent - so
    # zai-org/GLM-5.3-Flash was reported 🔁 back on the directory's $0 while its pricing-table row says
    # ¥ 0.80 / ¥ 2.80 / ¥ 0.23. The paid row comes first so a bleed of the next row's 免费 into it also fails.
    # Red against cd34ffe42: 0 hits (GLM-5.3-Flash stays free, SF_CONFLICTS empty, everything weak).
    rows = [sf_row("zai-org/GLM-5.3-Flash", "0"),   # directory 0, pricing table ¥: the conflict under test
            sf_row("tencent/Hunyuan-MT-7B", "0"),    # directory 0, pricing table 免费: free, not weak
            sf_row("Qwen/Qwen3.5-4B", "0")]          # directory 0, absent from the table: keeps weak
    payload = '5:["$",{"data":' + json.dumps(rows, ensure_ascii=False) + "}"
    page = '<html><body><script>self.__next_f.push([1,' + json.dumps(payload) + '])</script></body></html>'
    pricing = ("<html><body>"
               + sf_row_new("zai-org/GLM-5.3-Flash", ["0.80", "2.80", "0.23"])
               + sf_row_new("tencent/Hunyuan-MT-7B", [None, None])
               + "</body></html>")
    with fake_http({"siliconflow.cn/models": page, "siliconflow.cn/pricing": pricing}):
        free = watch.siliconflow()
    assert "zai-org/GLM-5.3-Flash" not in free, sorted(free)
    assert watch.SF_CONFLICTS == [("zai-org/GLM-5.3-Flash", "0.80/2.80/0.23")], watch.SF_CONFLICTS
    assert "tencent/Hunyuan-MT-7B" in free and watch.SF_WEAK == {"Qwen/Qwen3.5-4B"}, (sorted(free), watch.SF_WEAK)


def snap(checked, **kw):
    """One watch snapshot, shaped the way main() writes latest.json (history keeps the same body)."""
    d = {"checked": checked, "back": [], "new": [], "gone": [], "errors": [], "skipped": [], "baseline": []}
    d.update(kw)
    return d


@contextmanager
def no_catalogues():
    """Run main() over an empty CATALOGUES: every write path still runs, no network and no key."""
    real, watch.CATALOGUES = watch.CATALOGUES, {}
    try:
        yield
    finally:
        watch.CATALOGUES = real


def name_of(checked):
    """The history file name a `checked` time writes: the YYYY-MM-DDTHH:MM prefix with the colon dropped,
    so `2026-12-14T09:01+00:00` -> `2026-12-14T0901.json` (WATCHHIST2-1214 ②). Written here independently of
    save_history so the tests state the rule instead of trusting the implementation."""
    return checked[:16].replace(":", "") + ".json"


def test_a_run_leaves_its_snapshot_in_history_beside_latest():
    # WATCHHIST-1214 item 1: main() overwrote latest.json on every run, and that file is not in the repo, so the
    # earlier read of a day could not be recovered after a bad run (VERIFY-1213). The run now also writes
    # history/<checked date and minute>.json in the same directory, with the same body as latest.json.
    with tempfile.TemporaryDirectory() as td, no_catalogues():
        out, argv = Path(td), watch.sys.argv
        try:
            watch.sys.argv = ["watch.py", f"--out={out}"]
            watch.main()
        finally:
            watch.sys.argv = argv
        latest = json.loads((out / "latest.json").read_text())
        want = name_of(latest["checked"])  # named for the snapshot's own checked time, minute precision
        assert sorted(f.name for f in (out / "history").glob("*.json")) == [want], sorted((out / "history").glob("*"))
        assert json.loads((out / "history" / want).read_text()) == latest


def test_history_keeps_two_runs_of_the_same_day_as_two_files():
    # WATCHHIST2-1214 ② (cpl 6f600cf8 overruled "one file per day"): every run is kept, so two runs on one checked
    # day leave two files, each holding its own read; a run on another checked day adds its own file as before.
    day = "2026-12-14"
    with tempfile.TemporaryDirectory() as td:
        out = Path(td)
        first, second = snap(day + "T02:00+00:00", new=[{"channel": "OpenRouter", "model_id": "a", "name": "a"}]), snap(day + "T09:30+00:00")
        watch.save_history(out, first)
        watch.save_history(out, second)
        assert sorted(f.name for f in (out / "history").glob("*.json")) == [name_of(first["checked"]), name_of(second["checked"])], sorted((out / "history").glob("*"))
        # the morning read survives the afternoon run: that is the whole point of the ruling
        assert json.loads((out / "history" / name_of(first["checked"])).read_text()) == first
        assert json.loads((out / "history" / name_of(second["checked"])).read_text()) == second
        watch.save_history(out, snap("2026-12-15T00:10+00:00"))
        assert sorted(f.name for f in (out / "history").glob("*.json")) == ["2026-12-14T0200.json", "2026-12-14T0930.json", "2026-12-15T0010.json"], sorted((out / "history").glob("*"))


def test_history_deletes_a_91_day_old_snapshot_and_keeps_a_90_day_one():
    # WATCHHIST-1214 item 2 (retention 90 days), re-named by WATCHHIST2-1214 ②: the run prunes what fell out of the
    # window, judged by the first 10 characters of the file name (its YYYY-MM-DD date). The window is counted back
    # from the snapshot's own checked day, so the test does not depend on the machine's clock. A name whose first 10
    # characters are not a calendar date - a foreign file, or a malformed timestamp - is not ours to delete.
    ref = dt.date(2026, 12, 14)
    old, edge = (ref - dt.timedelta(days=91)).isoformat(), (ref - dt.timedelta(days=90)).isoformat()
    with tempfile.TemporaryDirectory() as td:
        out, hist = Path(td), Path(td) / "history"
        hist.mkdir(parents=True)
        (hist / f"{old}T0730.json").write_text('{"old": 1}')
        (hist / f"{edge}T2359.json").write_text('{"edge": 1}')
        (hist / "2025-02-30T0800.json").write_text('{"no": "such date"}')  # 30 February: first 10 are not a date
        (hist / "notes.json").write_text('{"not": "a snapshot"}')
        watch.save_history(out, snap(ref.isoformat() + "T02:00+00:00"))
        kept = sorted(f.name for f in hist.glob("*.json"))
        assert kept == sorted([f"{edge}T2359.json", "2025-02-30T0800.json", f"{ref.isoformat()}T0200.json", "notes.json"]), kept


def main():
    fails = []
    fns = [v for k, v in sorted(globals().items()) if k.startswith("test_") and callable(v)]
    for f in fns:
        try:
            f()
        except Exception as e:  # every test must report: one red must not hide the rest
            fails.append((f.__name__, e))
            print(f"✗ {f.__name__}: {type(e).__name__}: {str(e)[:200]}")
        else:
            print(f"ok · {f.__name__}")
    if fails:
        sys.exit(f"✗ {len(fns) - len(fails)}/{len(fns)} passed")
    print(f"ok: {len(fns)} watch tests")


if __name__ == "__main__":
    main()
