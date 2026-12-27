# OBSERVE.md — how freetokens watches itself

Read this before you add a tracker, change the health checks or rely on the weekly numbers. It covers traffic, search visibility, reliability and data freshness. The data model lives in METHOD.md; ADR-024 (private) records why things are set up this way.

## §1 What we watch, and where it comes from

```
visitors ──► nginx on kafu ──► freetokens.access.log (own log since 2026-10-08; before that, lines picked from the shared access.log)
                                   │
                                   ▼
                    tools/observe.py logs / report --weekly ──► Telegram (Hermes, Mondays)
data/*.json ──────► tools/observe.py health ──► Telegram only when something is wrong (Hermes, daily)
public catalogues ► tools/watch.py ──► Telegram on changes (Hermes, daily 09:00)
in-page events ──► PostHog EU, project "freetokens" (id 299433), cookieless ──► observe.py posthog() ──► weekly report
search engines ───► Google Search Console API (gcloud user credentials) · Bing Webmaster API ──► weekly report
```

No cookies, no session replay, no autocapture. PostHog runs with memory-only persistence, anonymised IPs, Do Not Track respected, and is skipped for automation (`navigator.webdriver`; PostHog also drops bot user agents such as HeadlessChrome). Server-log counts come from the standard log every web server keeps.

## §2 Tool registry

| Tool | What it answers | How to run |
|---|---|---|
| `tools/observe.py logs FILE...` | per-day views, visitors, browsers, top pages, referrers, AI crawlers, search bots, feed and llms.txt hits | JSON |
| `tools/observe.py health [--watch PATH]` | key pages answer 200, deployed build date, live lanes due for a re-check, catalogue watch freshness | JSON |
| `tools/observe.py links` | channel links and limit sources that are broken (403/429 count as bot-blocked, not broken) | JSON |
| `tools/observe.py report --daily / --weekly` | Telegram text; daily prints nothing when all is well; weekly ends with a **Week vs last week** row whose "last week" is the previous run's own snapshot, kept outside the repo in `freetokens-observe/weekly/<date>.json` (`FT_OBSERVE_SNAPSHOT_DIR` overrides, otherwise the log folder) | text |
| `tools/watch.py` | free-catalogue diff (new, gone, back) and promo page changes | see its docstring |
| `tools/query.py` | stable JSON for other tools: scores, lanes (incl. `stale`), events, agent pool | see its docstring |
| `observe.py` `posthog()` | page views, outbound clicks by host, feature events (7 days) | needs `POSTHOG_PERSONAL_API_KEY` (read) |
| `observe.py` `gsc()` | Google clicks, impressions, average position, top queries and pages (data lags 2 days) | gcloud ADC of cheny.org.cn@gmail.com with scope `webmasters.readonly`; quota project `mellow-app-25eaf` (Search Console API enabled there); covers all 16 of Dim's Search Console properties |
| `observe.py` `bing()` | Bing clicks, impressions, queries | `BING_WEBMASTER_API_KEY` |

**Credentials** (all in chco `.env`, never in this repo): `POSTHOG_PERSONAL_API_KEY` (read and query), `POSTHOG_ADMIN_API_KEY` (all access, for creating projects and dashboards by API), `BING_WEBMASTER_API_KEY`. Google uses the local gcloud user credentials (`~/.config/gcloud/application_default_credentials.json`, backup `.bak-20261009`). The PostHog project key in `build.py` (`POSTHOG_KEY`) is public by design.

**Event registry** (sent by `templates/common.js`, one delegated click listener):

| Event | When | Properties |
|---|---|---|
| `$pageview`, `$pageleave` | page load and leave | standard |
| `outbound_click` | any link to another site: the core conversion (a reader leaves to use a channel) | `url`, `host`, `text`, `page`, `section` |
| `view_switch` | All / Humans / Agents | `view` |
| `filter` | a filter button on /lanes or /offers | `filter`, `value` |
| `ladder_mode` | Confirmed only / Include unconfirmed | `mode` |
| `see_all` | a "see all" exit under a capped section | `to` |
| `copy_model_id` | the copy button next to a model ID | `model_id` |
| `est_open` | opening an EST evidence panel | page, section |

The runner scripts that hold host names and own IPs are private: `.private/observe-fetch.sh` (fetches up to 60 days of logs from kafu and keeps monthly archives locally under `OUTDIR/YYYY-MM/`) and the Hermes wrapper `~/.hermes/scripts/freetokens-observe.sh`.

## §3 Definitions

- **Humans**: distinct IPs that sent the count request: once a page is visible, its JavaScript fetches the empty file `/assets/hi.txt` (random query, no cookie, nothing else sent; skipped for automation). Scrapers that fetch HTML only never send it. This is the "real visitor" number since 2026-10-12.
- **Page views by humans / unverified**: page views from IPs that sent the count request that day, and the rest. Unverified is mostly scrapers that rotate ordinary browser user agents (8–9 in 10 log views in October 2026); it also includes people without JavaScript.
- **Google-referring page views** (row added 2026-12-11): page views whose referrer host is a Google search domain (`GOOGLE_REF_HOST`: google.com, www.google.co.uk, m.google…, look-alikes and `news.google` stay out). **verified** = that same IP also sent the count request the same day (a log correlation, not a person-level match); **unverified** = the rest. It is a browser-supplied referrer string, NOT a Google Search click. A fetch-pool IP uses the **same `POOLED_IP_VIEWS` call as human_views**: a pooled IP is not a person even with a Google referrer, so it is dropped from verified and shown as its own "dropped as fetch-pool" count.
- **Browsers** (until 2026-10-19, then removed): distinct IPs that loaded `/assets/data.js`. It stopped working when a build without that file went live on 2026-10-11, and it counted OAI-SearchBot, which loads it too.
- **Visitors**: distinct IPs with a page view. This includes link previews and scanners that don't announce themselves, so treat it as an upper bound.
- **Page views**: 2xx responses for pages (not assets).
- **Excluded**: bots by user agent (`BOT`, `LLM_BOTS`, `SEARCH_BOTS` in observe.py, the community list in `tools/crawler-patterns.json`, and `GENERIC_BOT`: a link in the user agent or a non-browser user agent; those unnamed ones are listed in the weekly report so they can be named) and the IPs in `FT_OBSERVE_IGNORE_IPS` (our own machines). A maintainer's phone on mobile data is not excluded.
- **Pages AI assistants read for someone**: hits from ChatGPT-User, Perplexity-User, Claude-User on our own paths. The assistant sends only the URL, never the person's question; the page tells you the topic. Scanners fake these user agents, so hits on paths we don't serve are dropped.
- **Visitors who came from an AI answer**: landings with `utm_source=chatgpt.com` (or perplexity, claude.ai, copilot, gemini): a person clicked a citation. We see the landing page, not the question.
- **AI crawlers**: OAI-SearchBot and ChatGPT-User (ChatGPT fetching a page for a user, i.e. a real person asked about it), ClaudeBot, PerplexityBot, GPTBot, Bytespider and others. ChatGPT-User and Perplexity-User are the closest thing to "an AI assistant cited us".
- **Week vs last week** (row added 2026-10-27): these four numbers for this run's 7-day window, against the previous run's snapshot — ① landings with `utm_source` chatgpt.com / perplexity / claude.ai / copilot / gemini (server log, exact total, not the capped top-10 list); ② `ChatGPT-User` + `Perplexity-User` + `Claude-User` hits on our own paths only (the line above also counts MistralAI-User and OpenCode-User, this row does not); ③ PostHog `outbound_click`; ④ Search Console clicks/impressions — each window is the rolling 7 days ending on the run day (Search Console two days earlier), not a calendar week, so two snapshots cover adjacent windows; a source with no data prints `n/a` and is stored as `null`.

## §4 Data freshness rules

- A **live** or **overdue** lane not re-checked for **7 days** is "re-check due". The site shows it next to the check date, the Agents fallback ladder stops counting it as confirmed, and `query.py lanes` returns `stale: true`. The daily health report lists these on Thursdays.
- A negative finding needs repeated checks (ADR-022). The 7-day rule only says "look again"; it never marks a lane as ended.
- A free program (offers.json) not re-checked for **14 days** is listed in the weekly report.
- The catalogue watch must have run in the last 30 hours, otherwise the daily report says so.

## §5 Query recipes

```bash
# up to 60 days of logs (plus local monthly archives), then this week's numbers
.private/observe-fetch.sh ~/scratch/DimResearchS/freetokens-observe
FT_OBSERVE_IGNORE_IPS=… python3 tools/observe.py logs ~/scratch/DimResearchS/freetokens-observe/{shared,freetokens}.log

# which lanes need a re-check
python3 tools/observe.py health | python3 -c "import json,sys; print(json.load(sys.stdin)['stale_lanes'])"

# everything the weekly Telegram report would say, right now
python3 tools/observe.py report --weekly --watch ~/scratch/DimResearchS/freetokens-watch/latest.json --logs <logs>
```

## §6 Known blind spots and pending work

- **PostHog undercounts, investigated 2026-10-20**: gap ≈28% = ~3/4 privacy blocking + ~1/4 definition drift. Firefox coverage ≈18% vs Chrome ≈86% (Disconnect/EasyPrivacy/uBO/AdGuard/DuckDuckGo block `*.i.posthog.com`; EasyPrivacy hits `||i.posthog.com/i/` and `/static/array.js`, uBO also blocks `/ingest/*ip=` — see DimCollabS Web-Analytics-SEO-Stack §1.5). Drift: nginx counts blog images as pages, bot filters differ, beacons ≠ views 1:1. Weekly report now prints a "PostHog coverage" line (overall + Chrome/Firefox/Edge/mobile). First-party proxy live since 2026-12-11 (PH-PROXY-1211: `/ph/` → PostHog EU via kafu nginx; array.js byte-identical; see ADR-025 补记).
- **2026-10-11 to 10-12: a raw repository page went live** instead of the `deploy.sh` build: no prerendered HTML (364 words without JavaScript instead of ~4,200) and no `/assets/data.js`, so "Browsers" read zero. `observe.py health` now fails when the home page is not prerendered, lacks the count request or is oversized. Deploy only with `.private/deploy.sh`.

- **The three reader sources never add up** (weekly "Where readers come from" row, 2026-12-11): the nginx Google-referring page views, Search Console clicks and PostHog in-page events each measure a different thing over a different window — a Google referrer in the log is not a Search Console click, and neither is a PostHog pageview. Read them apart, never sum them.
- **No returning visitors.** Memory-only persistence means every page load is a new anonymous id: we count views and clicks, not people.
- **Bots and automation are invisible to PostHog** (by design); the server log still sees them.
- **Test events**: 3 events on 2026-10-09 04:26 BST (`/offers`, `freebuff.com`) came from the setup check.
- **Search queries are hidden by Google when there are only a few**; Bing had no data yet on 2026-10-09.
- Logs older than 14 days are rotated away; the weekly report only looks at 7 days.
- Visitors behind one NAT count as one IP; one person on several networks counts several times.

## §7 Maintenance checklist (quarterly)

- [ ] Compare `LLM_BOTS` / `SEARCH_BOTS` with the user agents in the logs; name the recurring "Unnamed bots" from the weekly report; refresh `tools/crawler-patterns.json` from github.com/monperrus/crawler-user-agents.
- [ ] Check that `freetokens.access.log` is still written and rotated (`/etc/logrotate.d/nginx` covers `*.log`).
- [ ] Run `observe.py links` by hand and read the bot-blocked list: a site that blocks us might also be gone.
- [ ] Re-read §6: drop items that shipped, add new blind spots.
