#!/usr/bin/env python3
"""Daily watch: compare public free-model catalogues with data/lanes.json (stdlib only, no LLM).

    python3 tools/watch.py [--out=DIR] [--heartbeat]

Prints a short report only when something changed (new $0 models, or tracked lanes missing from a catalogue);
prints nothing otherwise, unless --heartbeat. Writes DIR/latest.json and one file per run
DIR/history/<checked YYYY-MM-DDTHHMM>.json, kept HISTORY_KEEP_DAYS days (default DIR = ~/scratch/DimResearchS/freetokens-watch).
A free model whose ID ends in a date and resembles a tracked ID is marked for manual confirmation (a snapshot of that model, or a separate one; ADR-037).
A model that is not on freetokens yet has no FT Intelligence score, so a new free model is listed without one (ADR-036:
no Artificial Analysis calls and no page scraping here). The weekly self-check (--heartbeat) lists tracked lanes whose FTI
(its centre, for a band) is at or above the pass floor; it re-reads data/lanes.json when it builds that list and skips any
lane this same run already reported as gone (SCAN-PATCH-1208 item 5, FTI-PATROL-1208 §6.3).
Channels: OpenRouter, OpenCode Zen/Go, Vercel AI Gateway, Kilo Code and SiliconFlow report $0 models (full);
OVHcloud AI Endpoints, Groq, Google AI Studio and AIHubMix are gone-only (no per-model $0 price in their
machine-readable list, so they only flag tracked lanes that vanished).
Free always means a published price of 0, never an id suffix (WATCH-FIX-1209 item 1). A lane we closed (status
ended) whose model_id is $0 in a full catalogue again is reported as a re-open candidate, 📔 latest.json "back"
(item 2; the gemma-4-31b-it-kilo precedent). PAGES (promo pages with no catalogue) is empty on 2026-12-09: its one
entry, the Qoder flashoffer page, answers 404 and has no current replacement (item 3); a page that answers 404
from now on alerts once and then stays quiet, because this report is only delivered when it has a line in it.
A new channel's first read is a baseline run: it reports no "new" (that would flood on onboarding) and instead
prints the untracked free inventory. Groq and Google AI Studio need an API key (GROQ_API_KEY /
GOOGLE_GEMINI_API_KEY from the environment or chco .env); when the key is absent the channel is skipped cleanly.
"""
import json, os, re, sys, time, urllib.error, urllib.request, datetime as dt
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
UA = {"User-Agent": "freetokens-watch/1 (+https://freetokens.fyi)"}
# chco .env directories, same search order as _pool_policy() below; the key value is never printed.
CHCO_HOME = ["~/WorkflowUser/Code/Project/dimresearchcode", "~/WorkflowUser/Code/Personal/dimresearchcode",
             "~/Workflow/code/project/dimresearchcode"]
# Pool floors are Dim's private policy, kept in chco tools/free-pool/arms.toml [policy] (main_bar, pool_bar).
# Read them from there when present (env FT_POOL_POLICY overrides the path); fall back to the last known values.
def _pool_policy():
    import os
    try:
        import tomllib
    except ImportError:
        return 20, 24, 28
    cands = [os.environ.get("FT_POOL_POLICY", "")] + [os.path.expanduser(p + "/tools/free-pool/arms.toml") for p in
             ("~/WorkflowUser/Code/Project/dimresearchcode", "~/WorkflowUser/Code/Personal/dimresearchcode", "~/Workflow/code/project/dimresearchcode")]
    for c in cands:
        if c and os.path.exists(c):
            pol = tomllib.load(open(c, "rb")).get("policy", {})
            return pol.get("pass_bar", 20), pol.get("pool_bar", 24), pol.get("main_bar", 28)
    return 20, 24, 28


PASS_BAR, BORDER_BAR, MAIN_BAR = _pool_policy()  # FTI scale (the FTAA numbers, kept by ADR-036; main-session ruling 2026-11-01): 及格层 20-24 (retrieval / docs only), 擦线层 24-28, 主层 >= 28 (was 25/30/35 on the old AA scale; Dim, 2026-10-08)
POOL_BAR = PASS_BAR  # lowest floor: anything at or above it is worth flagging
# ids whose return to a free catalogue matters to someone beyond the public record: (channel, model_id) -> who to
# tell. Any closed lane whose id comes back at $0 is reported (reopen_candidates); this only adds a name to the line.
WATCH_RETURN = {
    ("OpenCode Go", "opencode-go/space-bunny-free"): "m1max-dimmodel can restore the bunny arm (retired 2026-10-06)",
}
# tracked ids whose departure matters to someone beyond the public record: (channel, model_id) -> who to tell
WATCH_GONE = {
    ("OpenCode Zen", "opencode/muse-spark-1.3-contributor-free"): "tell m1max-dimmodel to cancel its 4-hourly Muse probe timer (set 2026-10-06)",
}
# known non-chat models and aliases of lanes we already track: (channel, model_id) -> why it is ignored
IGNORE = {
    ("OpenRouter", "nvidia/nemotron-3.5-content-safety:free"): "safety classifier, not a chat model",
    ("Kilo Code", "nvidia/nemotron-3.5-content-safety:free"): "safety classifier, not a chat model",
    ("OpenRouter", "google/lyria-3-pro-preview"): "music model",
    ("OpenRouter", "google/lyria-3-clip-preview"): "music model",
    # the family rule is the reason, kept here so the next lyria is one line, not one investigation: these
    # carry text in output_modalities, so openrouter()'s "text in output" guard cannot drop them (WATCHFIX2-1216 A)
    ("OpenRouter", "google/lyria-4"): "music model",
    ("Vercel AI Gateway", "inclusionai/ling-3.1-flash"): "same $0 model as the tracked -free id",
    ("Vercel AI Gateway", "reflection/beam"): "no Vercel free lane (standard id billed; -free id untested, needs one call to qualify per ADR-022) — re-report suppressed, ask Dim",
}


# catalogue entries that are not chat models even when they cost $0 (SiliconFlow's own subType values)
NOT_CHAT = {"embedding", "reranker", "speech-to-text", "text-to-image", "text-to-speech", "text-to-video", "image-to-video"}
# SiliconFlow cross-check state (populated by siliconflow()): model ids whose pricing-table entry contradicts the directory,
# and model ids that are directory-only (not found in the rendered pricing table).
SF_CONFLICTS = []
SF_WEAK = set()


def get(url, timeout=60, headers=None):
    h = dict(UA)
    h.update(headers or {})
    with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=timeout) as r:
        return r.read().decode("utf-8", "ignore")


def env_key(var):
    """API key for `var` from the environment, else parsed out of a chco .env at run time. Never printed, never stored."""
    v = os.environ.get(var)
    if v:
        return v.strip()
    for d in CHCO_HOME:
        f = Path(d).expanduser() / ".env"
        if not f.exists():
            continue
        for line in f.read_text().splitlines():
            line = line.strip()
            if line.startswith(var + "=") and line.split("=", 1)[1].strip():
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    return None


class Skip(Exception):
    """Raised by a keyed fetcher when its required env var has no key: skip the channel, do not alert."""

    def __init__(self, var):
        self.var = var


DATED_ID = re.compile(r"[-_](?:\d{4}|\d{6}|\d{8})(?::free|-free)?$")


def snapshot_hint(mid, tracked_ids):
    """ADR-037: an ID ending in a date (-0731, -1017, -20260731) is often an in-place snapshot of a model we already track.
    Returns the tracked model_id with the same stem, or None. Only a hint: a person decides (snapshot or separate model)."""
    m = DATED_ID.search(mid)
    if not m:
        return None
    stem = mid[:m.start()].split("/")[-1].replace(":free", "")
    for t in sorted(tracked_ids):
        base = t.split("/")[-1].replace(":free", "")
        if base != stem and (base.startswith(stem) or stem.startswith(base)) and not DATED_ID.search(t):
            return t
        if base == stem:
            return t
    return None


def reopen_candidates(lanes, ch, free, mode):
    """Closed lanes (status ended) whose model_id is in this catalogue's free list again — WATCH-FIX-1209 item 2.
    The precedent is gemma-4-31b-it-kilo: the same id came back at $0 on Kilo on 2026-12-08, so the lane went
    ended→listed with a `listed` event and a note (commit 3c60a45e8). The old `back` list could never fire: it was
    filtered out of `new`, and `new` skips every tracked model_id, so a lane we had closed was invisible to it by
    construction (checked at 069e01949: latest.json back has been [] on every run since the key was added).
    Only a "full" catalogue counts: a "gone"-mode dict is an availability list, not a $0 list.
    `unavailable` lanes are deliberately left alone — that status is not "the free offer ended", and ids such as
    opencode-go/iceman-contributor-free sit at $0 today, so including them would alert every day.
    A reopen that is decided against is silenced by adding the id to IGNORE with the reason."""
    if mode != "full":
        return []
    out = []
    for l in lanes:
        if l["status"] != "ended" or l["channel"] != ch or l["model_id"] not in free or (ch, l["model_id"]) in IGNORE:
            continue
        out.append({"channel": ch, "model_id": l["model_id"], "lane": l["id"], "note": WATCH_RETURN.get((ch, l["model_id"]))})
    return out


def zero(*vals):
    return all(str(v) in ("0", "0.0", "0.00") for v in vals)


def nzero(*vals):
    """Numeric zero: Kilo writes prices as "0.000000000000", which the string zero() does not match."""
    try:
        return all(float(v) == 0 for v in vals)
    except (TypeError, ValueError):
        return False


def num(v):
    """A price as a float, or None when the field is absent or not a number (JSON true/false is not a price)."""
    if isinstance(v, bool):
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


# each catalogue: channel name as in lanes.json -> (ids that are free now, how our model_id is written)
def openrouter():
    d = json.loads(get("https://openrouter.ai/api/v1/models"))["data"]
    # a `~` id (e.g. ~recursive/flint-latest:free) is an OpenRouter routing alias: a pointer to a family's newest
    # model, not an independent $0 supply, and the concrete lane is reported on its own id. Like the openrouter/
    # routing pseudo-models it must stay out of the free inventory, or main() re-reports it 🆕 every day
    # (WATCHALIAS-1210; the alias is never tracked nor IGNORE'd, so it would recur daily from 2026-12-11).
    return {m["id"]: m.get("name", m["id"]) for m in d
            if zero(m.get("pricing", {}).get("prompt"), m.get("pricing", {}).get("completion"))
            and "text" in (m.get("architecture", {}).get("output_modalities") or ["text"])
            and not m["id"].startswith(("openrouter/", "~"))}


def opencode(url, prefix):
    """Zen and Go publish a per-model price (cost.text.input.price / cost.text.output.price, $/M tokens):
    free is both of them being 0. The "-free" id suffix is not the rule — WATCH-FIX-1209 item 1: keeping only
    suffixed ids missed opencode-go/beam-contributor (published 0/0 under a plain id) and reported our listed
    lane beam-contributor-go as 🕳️ gone on 2026-12-09, and it also carried `big-pickle` as a hard-coded name.
    Only the base price counts: a cost.text.multipliers window (a 0× night rate, say) is not a free lane."""
    d = json.loads(get(url))["data"]

    def price_pair(m):
        c = (m.get("cost") or {}).get("text") or {}
        return num((c.get("input") or {}).get("price")), num((c.get("output") or {}).get("price"))

    pairs = [price_pair(m) for m in d]
    if d and not any(p is not None and q is not None for p, q in pairs):
        # an empty free list would read as "every tracked OpenCode lane left", which is never the right answer
        raise RuntimeError(f"{prefix} catalogue publishes no per-model prices (page shape changed)")
    return {f"{prefix}/{m['id']}": m["id"] for m, (p, q) in zip(d, pairs) if (p, q) == (0.0, 0.0)}


def vercel():
    d = json.loads(get("https://ai-gateway.vercel.sh/v1/models"))["data"]
    return {m["id"]: m.get("name", m["id"]) for m in d
            if m.get("type") == "language" and zero(m.get("pricing", {}).get("input"), m.get("pricing", {}).get("output"))}


def kilo():
    # free = the gateway's own isFree flag plus prompt/completion price 0 (checked 2026-10-27); router pseudo-models dropped
    # a `~` id (e.g. ~recursive/flint-latest:free) is Kilo's routing alias for a family's newest model, the same meta entry
    # openrouter() has excluded since WATCHALIAS-1210: its concrete lane is reported on its own id, so an alias that reaches
    # the free inventory is re-reported 🆕 every day (KILOALIAS-1218, on VERIFY-1218 §4; no `~` id is ever tracked).
    d = json.loads(get("https://api.kilo.ai/api/gateway/models"))["data"]
    return {m["id"]: m.get("name", m["id"]) for m in d
            if m.get("isFree") and nzero(m.get("pricing", {}).get("prompt"), m.get("pricing", {}).get("completion"))
            and "text" in (m.get("architecture", {}).get("output_modalities") or ["text"])
            and not m["id"].startswith(("kilo-auto/", "openrouter/", "~"))}  # routing meta, not models


def rsc_payload(html):
    """The unescaped Next.js flight payload of a page. siliconflow.cn ships its page state inside
    self.__next_f.push([1,"..."]) string literals, so the escaping comes off with json.loads, not with string
    surgery (WATCH-FIX-1209 item 4; page shape read 2026-12-09T17:23Z)."""
    out = []
    for lit in re.findall(r'self\.__next_f\.push\(\[1,(".*?")\]\)</script>', html, re.S):
        try:
            out.append(json.loads(lit))
        except ValueError:
            pass  # a chunk we cannot read is not a reason to lose the ones we can
    return "".join(out)


def json_array_at(text, start):
    """The text of the JSON array beginning at text[start] (string-aware balanced slice), or None if it never closes."""
    depth, i, instr, esc = 0, start, False, False
    while i < len(text):
        c = text[i]
        if instr:
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                instr = False
        elif c == '"':
            instr = True
        elif c in "[{":
            depth += 1
        elif c in "]}":
            depth -= 1
            if depth == 0:
                return text[start:i + 1]
        i += 1
    return None


def sf_model_list(html):
    """SiliconFlow's model plaza as a list of dicts. The list used to sit in the page as `{"modelId":"org/model",…}`
    text, which a split on that literal could walk record by record; the 2026-12 page build escapes it one level
    deeper and no longer puts modelId first, so the split found nothing and the channel failed for 13 straight
    days. It is still the same array inside the payload, so it is read as JSON now."""
    payload = rsc_payload(html) or html  # `or html`: a page that is not Next.js flight is checked as itself
    best = []
    for m in re.finditer(r'[{,]"data":\[', payload):
        seg = json_array_at(payload, m.end() - 1)
        try:
            arr = json.loads(seg) if seg else None
        except ValueError:
            continue
        if isinstance(arr, list) and arr and isinstance(arr[0], dict) and "modelName" in arr[0] and len(arr) > len(best):
            best = arr
    if not best:
        raise RuntimeError("model plaza page no longer embeds the model list (page shape changed)")
    return [x for x in best if isinstance(x, dict) and x.get("modelName")]


def sf_price_table(html):
    """SiliconFlow's rendered pricing table (authoritative for SiliconFlow) as (price_table, row_text):
    price_table maps model_id -> True (a 免费 cell) | False (a ¥ price) | None (neither marker); row_text keeps
    each row's own text so the conflict line can quote the actual ¥ figures.

    Two page shapes are read (WATCHFIX2-1216 B, VERIFY-1216 §3). The 2026-12-16 build writes each row's id in a
    `class="PricingSection_identifier__<hash>"` div, and the `md:hidden">id</div>` regex the cross-check had used
    matched 0 rows on it: price_table stayed empty, every directory-$0 model fell to weak evidence and the
    directory-vs-table conflict gate ran silently (GLM-5.3-Flash was reported 🔁 back on the plaza's $0 while its
    row says ¥ 0.80 / ¥ 2.80 / ¥ 0.23). The class-name suffix is a CSS-module build hash that changes on every
    rebuild, so the marker is matched by prefix; each row runs from its id to the next, so a following 免费 cell
    can no longer bleed into the paid row above it (the old fixed 1500-char window let it). The older `md:hidden`
    build is still accepted, so a page rollback keeps reading."""
    ids = [(m.group(1).strip(), m.start(), m.end()) for m in
           re.finditer(r'class="PricingSection_identifier__[^"]*"[^>]*>([^<]+)<', html)]
    if not ids:  # pre-2026-12-16 build
        ids = [(m.group(1).strip(), m.start(), m.end()) for m in re.finditer(r'md:hidden">([^<]+)</div>', html)]
    price_table, rows = {}, {}
    for i, (mid, _s, end) in enumerate(ids):
        stop = ids[i + 1][1] if i + 1 < len(ids) else min(end + 1500, len(html))
        seg = html[end:stop]
        rows[mid] = seg
        price_table[mid] = True if "免费" in seg else (False if "¥" in seg else None)
    return price_table, rows


def siliconflow():
    # free = model-level price "0" (¥/M tokens) on the China model plaza; v1/models is 401 without a key and no chco key exists
    global SF_CONFLICTS, SF_WEAK
    SF_CONFLICTS = []
    SF_WEAK = set()
    models = sf_model_list(get("https://siliconflow.cn/models"))
    # Cross-check against the rendered pricing table: that table is authoritative for SiliconFlow
    # (the model plaza's price field is only a lead). A model present there with a non-free price is NOT free;
    # a model absent from it keeps the directory judgement but is marked as weak evidence.
    price_table = {}  # model_id (org/model) -> True if free, False if paid, None if unknown
    price_rows = {}
    try:
        price_table, price_rows = sf_price_table(get("https://siliconflow.cn/pricing"))
        if not price_table:
            # the shape the reader knows was present but matched nothing: say so, or this fails silent again (§3)
            print("ℹ️ SiliconFlow pricing table parsed 0 rows (page shape changed again?): cross-check is off "
                  "this run and every directory-$0 model is weak evidence (VERIFY-1216 §3)")
    except Exception as e:
        print(f"ℹ️ SiliconFlow pricing table unreadable ({str(e)[:60]}); falling back to directory-only (weak evidence)")
        price_table = {}
    free = {}
    for m in models:
        if (m.get("subType") or "") in NOT_CHAT:
            continue  # embedding / reranker / ASR / image endpoints: not a lane candidate even when $0
        if not nzero(m.get("price")):
            continue
        mid_val = m["modelName"]
        display = m.get("DisplayName") or mid_val
        if mid_val in price_table:
            if price_table[mid_val] is False:
                prices = re.findall(r'¥\s*([0-9.]+)', price_rows.get(mid_val, ""))
                price_str = '/'.join(prices[:3]) if prices else 'paid (non-free)'
                SF_CONFLICTS.append((mid_val, price_str))
                print(f"⚠️ conflict · SiliconFlow · {mid_val}: directory price 0, pricing table {price_str}")
                continue  # not free
            free[mid_val] = display  # free or unknown-but-present: keep
        else:
            SF_WEAK.add(mid_val)
            free[mid_val] = display  # maintain directory judgement, weak evidence
    return free

def ovh():
    # free cannot be read: the catalogue page carries no prices (checked 2026-10-27) and each model's keyless
    # /v1/models returns id only, while our lanes ride the anonymous rate-limited lane (2 req/min) — availability list, gone check
    html = get("https://www.ovhcloud.com/en-gb/public-cloud/ai-endpoints/catalog/")
    ids = re.findall(r'aria-label="([^"]+)"\s+href="/en-gb/public-cloud/ai-endpoints/catalog/', html)
    if not ids:
        raise RuntimeError("OVH catalogue page no longer lists models (page shape changed)")
    return {i: i for i in ids}


def groq():
    # keyed /v1/models: no per-model price (free tier is rate-limited), so availability only; every id kept, incl. audio
    k = env_key("GROQ_API_KEY")
    if not k:
        raise Skip("GROQ_API_KEY")
    d = json.loads(get("https://api.groq.com/openai/v1/models", headers={"Authorization": "Bearer " + k}))["data"]
    return {m["id"]: m.get("name", m["id"]) for m in d}


def google():
    # keyed v1beta/models: a free tier is rate-limited per model, not a $0 price, so availability only
    k = env_key("GOOGLE_GEMINI_API_KEY")
    if not k:
        raise Skip("GOOGLE_GEMINI_API_KEY")
    out, token = {}, None
    for _ in range(10):  # paged: a truncated list would read as every unlisted lane having left (false gone)
        q = f"https://generativelanguage.googleapis.com/v1beta/models?pageSize=200" + (f"&pageToken={token}" if token else "")
        d = json.loads(get(q, headers={"x-goog-api-key": k}))
        out.update({m["name"].split("models/", 1)[-1]: m.get("displayName") or m["name"] for m in d.get("models", [])})
        token = d.get("nextPageToken")
        if not token:
            break
    return out


def aihubmix():
    # plain OpenAI list, no pricing at all: their free-routed models carry a "-free" id suffix
    d = json.loads(get("https://api.aihubmix.com/v1/models"))["data"]
    return {m["id"]: m["id"] for m in d if m["id"].endswith("-free")}


# each catalogue: name as in lanes.json -> (fetcher, "full" = can report new $0 models | "gone" = availability list for the gone check only)
CATALOGUES = {
    "OpenRouter": (openrouter, "full"),
    "OpenCode Zen": (lambda: opencode("https://opencode.ai/zen/v1/models", "opencode"), "full"),
    "OpenCode Go": (lambda: opencode("https://opencode.ai/zen/go/v1/models", "opencode-go"), "full"),
    "Vercel AI Gateway": (vercel, "full"),
    "Kilo Code": (kilo, "full"),
    "SiliconFlow": (siliconflow, "full"),
    "OVHcloud AI Endpoints": (ovh, "gone"),
    "Groq": (groq, "gone"),
    "Google AI Studio": (google, "gone"),
    "AIHubMix": (aihubmix, "gone"),
}
# a new full channel's first read is a baseline run (reporting its whole onboarding set would flood); the four
# original ones and the gone-only ones need no baseline: they report new every day, or never report new at all
BASELINED = {"Kilo Code", "SiliconFlow"}


def screen(gone=()):
    """Weekly self-check (the Dots3 lesson): lanes already in our data that agents may use, score >= POOL_BAR
    (FT Intelligence centre), still free, but never load-tested. Pool membership is not ours to know; just list them.

    SCAN-PATCH-1208 item 5 (FTI-PATROL-1208 §6.3): the evidence list is now built from a lanes.json read taken
    HERE, at generation time, and from this run's own `gone` hits, not from the snapshot main() read before the
    catalogue fetches. The 12-07 heartbeat listed 6 lanes as testable (longcat-2.5 zen/go, hy4-flash-go,
    beam-vercel/zen/go) that were already ended by the time anyone read the report, and the same 12-07 report
    said in its own 🕳️ section that two of those model_ids had left the catalogue. Two reasons, both in code now:
    (1) a watch run is long (catalogue retries sleep 30s), so a data ticket can land a status change mid-run and
    the printed `(listed)` would be stale by the time it reaches Dim; (2) even when lanes.json on disk still says
    `listed`, this run's catalogue check is fresher evidence that the lane is gone, so the same lane must not be
    offered as testable in the same report. Honest limit: neither trick fixes the 12-07 case on its own - there
    the watch run simply happened before the ending was committed (跑分在先、落库在后); that needs the heartbeat
    to run after the apply ticket, which is scheduling, not code."""
    sys.path.insert(0, str(ROOT))
    import build
    models = {m["id"]: m for m in build.load("models")}
    chans = {c["name"]: c for c in build.load_optional("channels", [])}
    lanes_now = json.loads((ROOT / "data/lanes.json").read_text())  # re-read, not main()'s earlier snapshot
    dropped = {x.get("lane") for x in (gone or []) if x.get("lane")}  # already reported as gone this run
    out = []
    for l in lanes_now:
        if l["id"] in dropped:
            continue
        a = (l.get("access") or chans.get(l["channel"], {}).get("access") or {})
        if l["status"] not in ("live", "listed", "overdue") or "no_automation" in a.get("rules", []) or a.get("form") not in ("api", "own_cli"):
            continue
        m = models[l["model"]]
        s = m["ft"]["center"] if m["ft"].get("status") == "ok" else None
        judged = l.get("limits_observed") or ((l.get("limits_stated") or {}).get("per_day") or 10**9) < 100  # under 100 a day is too few for agent use
        if s and s >= POOL_BAR and not judged:
            out.append((s, m["name"], l["channel"], l["status"]))
    return sorted(out, reverse=True)


# promo pages with no machine-readable catalogue: alert when the page text changes (e.g. an end date is announced)
# "Qoder · Qwen3.8-Flash promo" (https://docs.qoder.com/zh/events/flashoffer) is retired here (WATCH-FIX-1209
# item 3, 2026-12-09): the URL answers 404 and no current docs.qoder.com page replaces it — the site's sitemap
# lists /events/{offpeakrate,100credits,bogo,…} with no flashoffer, and the promo it watched ended 2026-11-06
# (lane qwen3.8-flash-qoder closed 2026-11-11 on that page's own announcement). While it was listed, its ⚠️ line
# made every daily report non-empty, i.e. a Telegram message a day about nothing. The dead URL is still cited as
# evidence in data/channels.json, data/lanes.json and data/events.json: that is a data ticket, not this tool.
PAGES = {}

PAGE_GONE = "gone"  # state marker: this page answered 404/410, so it is reported once and then kept quiet


def norm_name(s):
    return re.sub(r"[^a-z0-9]+", " ", re.sub(r"\(.*?\)", "", (s or "").lower())).strip()


def page_changes(out):
    """One line per page-watch event (empty list = nothing to say). A 404/410 is not a transient failure: the
    daily report is delivered only when it has a line in it, so a permanently dead URL would alert every day
    until a human deletes the entry — WATCH-FIX-1209 item 3. Such a page is reported the first time it is seen
    gone and then stays silent (a network error keeps alerting, because that one can clear by itself)."""
    import hashlib, html as H
    state_f = out / "pages.json"
    state = json.loads(state_f.read_text()) if state_f.exists() else {}
    lines = []
    for name, (url, key) in PAGES.items():
        prev = state.get(name)
        try:
            t = re.sub(r"<script.*?</script>|<style.*?</style>", "", get(url), flags=re.S)
            t = re.sub(r"\s+", " ", H.unescape(re.sub(r"<[^>]+>", " ", t)))
        except urllib.error.HTTPError as e:
            if e.code in (404, 410):
                if prev != PAGE_GONE:
                    lines.append(f"📄 {name} is gone (HTTP {e.code}) · {url} → retire this PAGES entry (the promo it watches "
                                 f"has no current page, so there is nothing left to read here)")
                state[name] = PAGE_GONE
                continue
            lines.append(f"⚠️ could not read {name}: {str(e)[:60]}")
            continue
        except Exception as e:
            lines.append(f"⚠️ could not read {name}: {str(e)[:60]}")
            continue
        h = hashlib.sha1(t.encode()).hexdigest()
        if prev == PAGE_GONE:
            lines.append(f"📄 {name} answers again after a 404 · check it ({url})")
        elif prev is not None and prev != h:
            snips = [t[max(0, m.start() - 60):m.end() + 80] for m in re.finditer(key, t)][:2]
            lines.append(f"📄 {name} changed: " + " … ".join(snips) + f" ({url})")
        state[name] = h
    state = {k: v for k, v in state.items() if k in PAGES}  # an entry retired from PAGES leaves no state behind
    state_f.write_text(json.dumps(state, ensure_ascii=False, indent=1))
    return lines


HISTORY_KEEP_DAYS = 90  # WATCHHIST-1214 item 2: how far back the run history reaches
HISTORY_STAMP = re.compile(r"\d{4}-\d{2}-\d{2}T\d{4}")  # WATCHHIST2-1214 ②: a name we wrote is digits, hyphens and a T


def history_stamp(checked):
    """The history file stem for a `checked` time: `2026-12-14T09:01+00:00` -> `2026-12-14T0901` (WATCHHIST2-1214 ②)
    - the date and the minute, joined from the digits, no colon and no timezone offset. None when it is not that shape."""
    m = HISTORY_STAMP.match(str(checked)[:16].replace(":", ""))
    return m.group(0) if m else None


def save_history(out, latest):
    """WATCHHIST-1214: keep every run's snapshot as DIR/history/<checked date and minute>.json, beside latest.json.

    latest.json is overwritten by the next run and lives outside the repo, so after a run that got something wrong
    there was nothing left to read back (the VERIFY-1213 case). The name is the snapshot's own `checked` time to the
    minute, so every run leaves its own file and the day's first read survives its last run - cpl 6f600cf8 ruled this
    over the first cut's "one file per day, last run wins". Two runs inside one minute are one read of one catalogue
    and share a name. Pruning keeps HISTORY_KEEP_DAYS days, judged by the first ten characters of the file name (the
    YYYY-MM-DD date) and counted back from the snapshot being written rather than from the machine clock, so the rule
    is testable; a name whose first ten characters are not a calendar date was not written by us and is left alone.
    Like latest.json the folder is outside the repo: nothing here is committed."""
    hist = out / "history"
    hist.mkdir(parents=True, exist_ok=True)
    stamp = history_stamp(latest.get("checked", ""))
    try:
        first = dt.date.fromisoformat(stamp[:10])
    except (TypeError, ValueError):  # a snapshot with no readable checked time still has to land somewhere
        stamp = history_stamp(dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"))
        first = dt.date.fromisoformat(stamp[:10])
    (hist / f"{stamp}.json").write_text(json.dumps(latest, ensure_ascii=False, indent=1))
    cutoff = first - dt.timedelta(days=HISTORY_KEEP_DAYS)
    for f in hist.glob("*.json"):
        try:
            d = dt.date.fromisoformat(f.name[:10])  # the name's date, whatever follows the 10th character
        except ValueError:
            continue
        if d < cutoff:
            f.unlink()


def main():
    out = Path(next((a.split("=", 1)[1] for a in sys.argv if a.startswith("--out=")), "~/scratch/DimResearchS/freetokens-watch")).expanduser()
    out.mkdir(parents=True, exist_ok=True)
    lanes = json.loads((ROOT / "data/lanes.json").read_text())
    tracked = {(l["channel"], l["model_id"]) for l in lanes}
    tracked_ids = {l["model_id"] for l in lanes}
    live = {(l["channel"], l["model_id"]): l for l in lanes if l["status"] in ("live", "listed", "overdue")}
    new, gone, errors, skipped, back = [], [], [], [], []
    baseline_lines = []  # (channel, total free, [untracked entries]) printed only on a channel's first baseline run
    fail_f = out / "source_failures.json"  # P18: single-day failure is logged, alert only after 2 consecutive days
    fails = json.loads(fail_f.read_text()) if fail_f.exists() else {}
    cat_f = out / "catalogue_state.json"  # per-channel baseline id lists, so onboarding a new channel does not flood
    cat = json.loads(cat_f.read_text()) if cat_f.exists() else {}
    today = dt.date.today().isoformat()
    yesterday = (dt.date.today() - dt.timedelta(days=1)).isoformat()
    for ch, (fetch, mode) in CATALOGUES.items():
        try:
            try:
                free = fetch()
            except Skip:
                raise  # no key: skip cleanly, never retry-and-alert
            except Exception:
                time.sleep(30)
                free = fetch()  # one retry ~30s later (P18)
            fails.pop(ch, None)
        except Skip as e:
            skipped.append(ch)  # goes to latest.json; voiced only on the weekly heartbeat, because empty stdout is how the daily job stays silent
            if "--heartbeat" in sys.argv:
                print(f"ℹ️ {ch} skipped: no {e.var} key")
            continue
        except Exception as e:
            prev = fails.get(ch, {})
            if prev.get("date") == today:
                streak = prev.get("streak", 1)
            elif prev.get("date") == yesterday:
                streak = prev.get("streak", 0) + 1
            else:
                streak = 1
            fails[ch] = {"date": today, "streak": streak, "error": str(e)[:80]}
            if streak >= 2:
                errors.append(f"{ch}: {str(e)[:80]}")
            else:
                print(f"ℹ️ {ch} catalogue unreadable, retry 1× failed; logged, no alert (1st day)")
            continue
        if mode == "full":  # a "gone" channel's dict is an availability list, not a free list: never new
            first = ch in BASELINED and ch not in cat
            base = set(cat.get(ch, []))  # read before seeding, or the first run would find nothing to inventory
            if first:
                cat[ch] = sorted(free)  # seeded once: the onboarding set is handed to Dim as a baseline, not re-reported daily
            cands = [(mid, name) for mid, name in free.items()
                     if (ch, mid) not in tracked and (ch, mid) not in IGNORE and mid not in base]
            if first:
                ent = sorted(({"channel": ch, "model_id": mid, "name": name} for mid, name in cands), key=lambda x: x["name"])
                if ent:
                    baseline_lines.append((ch, len(free), ent))
            else:
                for mid, name in cands:
                    new.append({"channel": ch, "model_id": mid, "name": name, "snapshot_hint": snapshot_hint(mid, tracked_ids)})
        back += reopen_candidates(lanes, ch, free, mode)  # item 2: a closed lane whose id is back at $0
        for (c, mid), l in live.items():
            if c == ch and mid not in free:
                gone.append({"channel": ch, "model_id": mid, "lane": l["id"], "status": l["status"], "note": WATCH_GONE.get((ch, mid))})
    back.sort(key=lambda x: (x["channel"], x["model_id"]))
    new.sort(key=lambda x: x["name"])
    now = dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes")
    fail_f.write_text(json.dumps(fails, ensure_ascii=False, indent=1))
    cat_f.write_text(json.dumps(cat, ensure_ascii=False, indent=1))
    latest = {"checked": now, "back": back, "new": new, "gone": gone, "errors": errors,
              "skipped": skipped, "baseline": [e for _, _, ents in baseline_lines for e in ents]}
    (out / "latest.json").write_text(json.dumps(latest, ensure_ascii=False, indent=1))
    save_history(out, latest)  # WATCHHIST-1214: this run's snapshot survives the next run's overwrite of latest.json
    lines = page_changes(out) + [f"🔁 back in a free catalogue: {x['model_id']} · {x['channel']} (lane {x['lane']}, ended)"
                                 f" → re-open candidate: the same id is $0 again ⇒ ended→listed + a listed event + a note"
                                 f" (gemma-4-31b-it-kilo, 2026-12-08)" + (f" · {x['note']}" if x.get("note") else "")
                                 for x in back]
    if new:
        lines.append(f"🆕 {len(new)} free model(s) not on freetokens yet:")
        for x in new:
            weak = " · weak evidence (not in pricing table)" if (x["channel"] == "SiliconFlow" and x["model_id"] in SF_WEAK) else ""
            hint = f" · 🗓 dated ID, maybe a snapshot of {x['snapshot_hint']}: confirm by hand (snapshot or separate model, ADR-037)" if x.get("snapshot_hint") else ""
            lines.append(f"  {x['name']} · {x['channel']} · {x['model_id']}{weak}{hint}")
    for ch, n, ent in baseline_lines:
        lines.append(f"🧱 baseline · {ch}: {n} free model(s), {len(ent)} not on freetokens yet:")
        for e in ent[:25]:
            weak = " · weak evidence (not in pricing table)" if (ch == "SiliconFlow" and e['model_id'] in SF_WEAK) else ""
            lines.append(f"  {e['name']} · {e['model_id']}{weak}")
        if len(ent) > 25:
            lines.append(f"  … +{len(ent) - 25} more (see latest.json)")
    if gone:
        lines.append(f"🕳️ {len(gone)} tracked lane(s) no longer in the catalogue (maybe ended):")
        lines += [f"  {x['model_id']} · {x['channel']} (lane {x['lane']}, {x['status']})" + (f" → {x['note']}" if x["note"] else "") for x in gone]
    if errors:
        lines.append("⚠️ could not read: " + "; ".join(errors))
    if lines:
        print("freetokens watch · " + now[:10] + "\n" + "\n".join(lines) + f"\nDetails: {out / 'latest.json'}")
    elif "--heartbeat" in sys.argv:
        print(f"freetokens watch · {now[:10]} · no catalogue changes this run (weekly heartbeat)")
    if "--heartbeat" in sys.argv:
        todo = screen(gone)  # SCAN-PATCH-1208 item 5: pass this run's gone[] so a lane already reported as
        # missing from the catalogue is not offered as testable in the same report (FTI-PATROL-1208 §6.3)
        if todo:
            print(f"🔎 {len(todo)} lane(s) agents could use, score ≥{POOL_BAR}, never tested by us:")
            print("\n".join(f"  {s:g} · {n} · {c} ({st})" for s, n, c, st in todo))


if __name__ == "__main__":
    main()
