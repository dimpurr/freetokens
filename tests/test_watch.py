"""WATCH-FIX-1209 tests for tools/watch.py: the $0 judgement on OpenCode, the re-opened (ended) lane alert,
the page watch, and the SiliconFlow catalogue reader. Stdlib only, exit 0 = pass, no network and no API key
(every fetch is answered by a fake get(); the Qoder 404 is replayed as a canned HTTPError).

Run: python3 tests/test_watch.py

Each test names the bug it holds shut, with the day it was seen (dev-test SOP §1.6: a fix test must have been
red on the old code first — these four were red against 069e01949 on 2026-12-09).
"""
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
