/* shared by every page; D is inlined by build.py */
const V = D.vocab;
const ZH = D.lang === "zh";
/* UI strings (i18n/zh.json): zh pages carry D.i18n, English pages fall back to the source literal (byte-identical) */
const T = D.i18n || {};
document.querySelectorAll("a[data-ext]").forEach((a) => a.setAttribute("href", a.getAttribute("href") + D.ext));
const Tx = (k, fb) => (T[k] !== undefined ? T[k] : fb);
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const DAY = 86400000;
const MON = ZH ? ["1月", "2月", "3月", "4月", "5月", "6月", "7月", "8月", "9月", "10月", "11月", "12月"]
  : ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const WD = ZH ? ["周日", "周一", "周二", "周三", "周四", "周五", "周六"]
  : ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

/* ---------- dates: one style everywhere (relative on top, exact below) ---------- */
function pd(s) {
  if (!s) return null;
  if (/^\d{4}-\d{2}$/.test(s)) return { t: Date.parse(s + "-01T00:00Z"), p: "month" };
  if (/^\d{4}-\d{2}-\d{2}$/.test(s)) return { t: Date.parse(s + "T00:00Z"), p: "day" };
  return { t: Date.parse(s.replace("Z", ":00Z")), p: "minute" };
}
const now = Date.now();
const todayT = Date.parse(new Date(now).toISOString().slice(0, 10) + "T00:00Z");
const thisYear = new Date(now).getUTCFullYear();
const daysTo = (t) => Math.round((Math.floor(t / DAY) * DAY - todayT) / DAY); // UTC calendar days
function absDate(s) {
  const d = pd(s); if (!d) return "";
  const x = new Date(d.t), y = x.getUTCFullYear();
  if (ZH) {
    if (d.p === "month") return `${y}年${x.getUTCMonth() + 1}月`;
    const day = `${y !== thisYear ? `${y}年` : ""}${x.getUTCMonth() + 1}月${x.getUTCDate()}日`;
    return d.p === "minute" ? `${day} ${x.toISOString().slice(11, 16)} UTC` : day;
  }
  if (d.p === "month") return `${MON[x.getUTCMonth()]} ${y}`;
  const day = `${MON[x.getUTCMonth()]} ${x.getUTCDate()}${y !== thisYear ? ", " + y : ""}`;
  return d.p === "minute" ? `${day}, ${x.toISOString().slice(11, 16)} UTC` : day;
}
function relDays(t) {
  const n = daysTo(t);
  if (n === 0) return Tx("today", "today");
  if (n === 1) return Tx("tomorrow", "tomorrow");
  if (n === -1) return Tx("yesterday", "yesterday");
  if (Math.abs(n) > 45) return null;
  return n > 0 ? (ZH ? `${n} 天后` : `in ${n} days`) : (ZH ? `${-n} 天前` : `${-n} days ago`);
}

/* ---------- icons (inline SVG, stroke = currentColor) ---------- */
const svg = (p, label) => `<svg class="ico" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" ${label ? `role="img" aria-label="${label}"` : 'aria-hidden="true"'}>${p}</svg>`;
/* THE help glyph (DESIGN §2: one mark, one look): thin line, --muted, 0.8em, on the number's baseline, darkens only on hover.
   Size and colour live in style.css (.ico.help); nothing else may draw a question mark. Every call site goes through helpIcon. */
const helpIcon = (l) => `<svg class="ico help" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" ${l ? `role="img" aria-label="${l}"` : 'aria-hidden="true"'}><circle cx="12" cy="12" r="9"/><path d="M9.5 9a2.5 2.5 0 1 1 3.5 2.3c-.6.3-1 .9-1 1.6V14"/><path d="M12 17h.01"/></svg>`;
const I = {
  bolt: (l) => svg('<path d="M13 2 4 14h7l-1 8 9-12h-7z"/>', l),
  lock: (l) => svg('<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/>', l),
  eye: (l) => svg('<path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>', l),
  help: (l) => helpIcon(l),
  copy: (l) => svg('<rect x="9" y="9" width="12" height="12" rx="2"/><path d="M5 15V5a2 2 0 0 1 2-2h10"/>', l),
  ext: (l) => svg('<path d="M14 4h6v6"/><path d="M20 4 10 14"/><path d="M19 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1h5"/>', l),
  image: (l) => svg('<rect x="3" y="4" width="18" height="16" rx="2"/><circle cx="9" cy="10" r="2"/><path d="m21 16-5-5-9 9"/>', l),
  minus: (l) => svg('<path d="M5 12h14"/>', l),
};

/* ---------- logos: maker, channel and provider marks ----------
   templates/logos/index.json (written by tools/logos.py): key → file, source, mono. Keys are maker ids and slugs of
   channel / provider names. One-colour marks are drawn as a mask so they follow the text colour in both themes.
   No mark on file: a stealth model gets a picture from its own name (Space Bunny → 🐰); anything else a tile in a
   colour derived from the name, with its initial. Never a blank. */
const LOGOS = D.logos || {};
const logoSlug = (s) => String(s || "").replace(/\s*\(.*\)$/, "").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
const NAME_PICS = [[/\b(cat|kitten|kitty|jam)\b/, "🐱"], [/\b(bunny|rabbit|hare)\b/, "🐰"], [/\b(dog|puppy|doge)\b/, "🐶"], [/\bfox\b/, "🦊"],
  [/\bbear\b/, "🐻"], [/\bpanda\b/, "🐼"], [/\bowl\b/, "🦉"], [/\b(whale|orca)\b/, "🐳"], [/\bdolphin\b/, "🐬"], [/\bshark\b/, "🦈"],
  [/\bdragon\b/, "🐉"], [/\btiger\b/, "🐯"], [/\blion\b/, "🦁"], [/\bwolf\b/, "🐺"], [/\b(horse|pony)\b/, "🐴"], [/\bunicorn\b/, "🦄"],
  [/\b(ox|bull|cow|yak|bison)\b/, "🐮"], [/\b(bird|sparrow|robin)\b/, "🐦"], [/\b(fledge|fledgling|chick)\b/, "🐣"], [/\b(eagle|hawk|falcon)\b/, "🦅"], [/\bfish\b/, "🐟"],
  [/\boctopus\b/, "🐙"], [/\bbee\b/, "🐝"], [/\bbutterfly\b/, "🦋"], [/\b(monkey|ape)\b/, "🐵"], [/\bpickle\b/, "🥒"],
  [/\brocket\b/, "🚀"], [/\bstar\b/, "⭐"], [/\bmoon\b/, "🌙"], [/\b(sun|solar)\b/, "☀️"], [/\bghost\b/, "👻"], [/\brobot\b/, "🤖"]];
const hue = (s) => [...String(s)].reduce((h, c) => (h * 31 + c.charCodeAt(0)) >>> 0, 7) % 360;
const initials = (name) => String(name || "?").replace(/\(.*\)/, "").split(/[\s.\-]+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join("").toUpperCase();
function logo(key, name, pictureFrom) {
  const e = LOGOS[key] || LOGOS[logoSlug(key)] || LOGOS[logoSlug(name)] || LOGOS[logoSlug(name).split("-")[0]];
  if (e) {
    const u = `${D.assets}logos/${e.file}`;
    return e.mono ? `<span class="lg m" style="--u:url('${u}')" aria-hidden="true"></span>` : `<img class="lg" src="${u}" alt="" width="16" height="16" decoding="async">`;
  }
  const pic = pictureFrom && (NAME_PICS.find(([re]) => re.test(pictureFrom.toLowerCase())) || [])[1];
  if (pic) return `<span class="lg pic" aria-hidden="true">${pic}</span>`;
  const who = pictureFrom || name || key;
  return `<span class="lg gen" style="--h:${hue(who)}" aria-hidden="true">${esc(initials(who).slice(0, 1))}</span>`;
}
const logoTile = (key, name, xl = false, pictureFrom) => `<span class="lgt${xl ? " xl" : ""}">${logo(key, name, pictureFrom)}</span>`;

/* ---------- vocab + entities ---------- */
const lab = (v, k) => V[v][k].label;
const short = (v, k) => V[v][k].short || V[v][k].label;
const statusHTML = (k, text) => `<span class="st ${k}">${esc(text ?? short("status", k))}</span>`;
const confHTML = (k) => k === "none" ? "" : `<span class="conf ${k}">${esc(lab("end_confidence", k))}</span>`;
const models = Object.fromEntries(D.models.map((m) => [m.id, m]));
const lanes = Object.fromEntries(D.lanes.map((l) => [l.id, l]));
const effEnd = (l) => l.ends.expected || l.ends.announced;
const isFree = (l) => l.status === "live" || l.status === "overdue" || l.status === "listed";
const slug = (name) => name.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
const modelHref = (id) => `${D.root}models/${encodeURIComponent(id)}${D.ext}`;
const channelHref = (name) => `${D.root}channels/${slug(name)}${D.ext}`;
const mlink = (id) => `<a href="${modelHref(id)}">${esc(models[id].name)}</a>`;
const clink = (name) => `<a href="${channelHref(name)}">${esc(name)}</a>`;
/* makers (data/makers.json): every model points at one; a stealth model may carry an unconfirmed suspected_maker */
const MK = Object.fromEntries((D.makers || []).map((x) => [x.id, x]));
const makerHref = (id) => `${D.root}makers/${encodeURIComponent(id)}${D.ext}`;
const mklink = (id) => MK[id] ? `<a class="mklink" href="${makerHref(id)}">${esc(MK[id].name)}</a>` : esc(id);
const makerTile = (id, xl = false) => logoTile(id, MK[id] ? MK[id].name : id, xl);
/* a model's mark: its maker's, or for an undisclosed maker a picture from the model's own name */
const modelTile = (m, xl = false) => logoTile(m.maker, MK[m.maker] ? MK[m.maker].name : m.maker, xl, m.maker === "undisclosed" ? m.name : "");
const chanLogo = (name) => logo(name, name);
/* free programs (data/offers.json, ADR-005 / 025): allowances and grants, never ranked with $0 model lanes */
const OF = Object.fromEntries((D.offers || []).map((o) => [o.id, o]));
const offerHref = (id) => `${D.root}offers/${encodeURIComponent(id)}${D.ext}`;
const olink = (id) => OF[id] ? `<a href="${offerHref(id)}">${esc(OF[id].name)}</a>` : esc(id);
const PER_RANK = { day: 0, week: 1, month: 2, year: 3, once: 4 };
const offerAccess = (o) => o.access || (CH[o.channel] && CH[o.channel].access) || null;
/* usable in a view: Agents needs an API or CLI that allows automation; Humans and All take everything */
const offerUsable = (o, v = VIEW) => o.status !== "ended" && (v !== "agents" || (() => { const a = offerAccess(o); return !!a && a.form !== "own_app" && !(a.rules || []).includes("no_automation"); })());
const offerEase = (o) => (o.requires || []).filter((r) => r !== "account").length;  /* fewer hurdles first */
const offerSort = (a, b) => offerEase(a) - offerEase(b) || (PER_RANK[a.gets.per] ?? 9) - (PER_RANK[b.gets.per] ?? 9) || a.name.localeCompare(b.name);
const getsHTML = (o) => `<b>${esc(o.gets.text)}</b> <span class="per per-${esc(o.gets.per)}">${esc(lab("per", o.gets.per))}</span>`;
const reqHTML = (o) => (o.requires || []).length
  ? o.requires.map((r) => `<span class="req${r === "account" ? " soft" : ""}" title="${esc(V.requirement[r].help)}">${esc(lab("requirement", r))}</span>`).join("")
  : `<span class="req none">nothing</span>`;
const offersFor = (mid) => (D.offers || []).filter((o) => o.status !== "ended" && ((o.models || {}).tracked || []).includes(mid));
const suspectedHTML = (m) => m.suspected_maker ? (ZH ? ` <span class="suspect" title="${esc(m.suspected_maker.basis)}">可能归属${mklink(m.suspected_maker.maker)}·未确认</span>` : ` <span class="suspect" title="${esc(m.suspected_maker.basis)}">possibly ${mklink(m.suspected_maker.maker)} · unconfirmed</span>`) : "";
const channels = [...new Set(D.lanes.map((l) => l.channel))];
const lanesOf = (mid) => D.lanes.filter((l) => l.model === mid);
const lanesOn = (name) => D.lanes.filter((l) => l.channel === name);
const eventsOf = (mid) => D.events.filter((e) => (e.lanes || []).some((i) => lanes[i].model === mid));
const eventsOn = (name) => D.events.filter((e) => (e.lanes || []).some((i) => lanes[i].channel === name) || (e.offers || []).some((o) => OF[o] && OF[o].channel === name));

/* events have stable anchors; dates that came from an event link to it */
const evId = (e) => `ev-${e.date.replace(/[^0-9]/g, "")}-${((e.lanes || [])[0] || (e.offers || [])[0])}`;
const findEv = (l, pred) => D.events.find((e) => (e.lanes || []).includes(l.id) && pred(e));
const whenLink = (s, ev) => ev ? `<a class="when" href="#${evId(ev)}">${esc(absDate(s))}</a>` : esc(absDate(s));
const endedEvent = (l) => findEv(l, (e) => e.kind === "ended");
const approximateEnd = (l, e) => !!l.ends.approximate || /approx|upper bound|近似|上界|不晚于/i.test((l.ends.note || "") + " " + ((e && e.text) || ""));
const startEvent = (l) => l.started.date && findEv(l, (e) => e.date === l.started.date);
const announceEvent = (l) => l.ends.announced && findEv(l, (e) => e.end_date === l.ends.announced);

/* the one place that turns a lane's end into words: {main, sub} */
function endInfo(l) {
  const conf = l.ends.confidence;
  if (l.status === "ended") {
    const e = endedEvent(l);
    return { main: e ? (approximateEnd(l, e) ? (ZH ? "不晚于该日结束" : "Ended by this date") : `${Tx("ended", "ended")} ${relDays(pd(e.date).t) || absDate(e.date)}`) : Tx("ended", "ended"), sub: e ? whenLink(e.date, e) : "" };
  }
  if (l.status === "unavailable") return { main: Tx("not answering", "not answering"), sub: `${Tx("at last check,", "at last check,")} ${esc(absDate(l.checked.date))}` };
  const end = effEnd(l);
  if (!end) {
    const se = startEvent(l);
    return { main: Tx("no end announced", "no end announced"), sub: l.started.date ? `${Tx("free since", "free since")} ${whenLink(l.started.date, se)}` : "" };
  }
  const t2 = pd(end).t, n = daysTo(t2);
  /* overdue = free past its announced end (still live): the site-wide legend wording, never a past date as if it ends then */
  if (l.status === "overdue") {
    const was = `${Tx("end was", "end was")} ${whenLink(l.ends.announced, announceEvent(l))}`;
    const sub = l.ends.expected ? `${confHTML(conf)} ${esc(absDate(end))} · ${was}` : `${confHTML(conf)} ${was}`;
    return { main: Tx("past announced end · still free", "past announced end · still free"), sub };
  }
  const main = n === 0 ? Tx("ends today", "ends today") : n > 0 ? (ZH ? `${Tx("ends", "ends")} ${relDays(t2) || absDate(end)}` : `ends ${relDays(t2) || absDate(end)}`) : `${Tx("end passed", "end passed")} ${absDate(end)}`;
  let sub = `${confHTML(conf)} ${l.ends.expected ? esc(absDate(end)) : whenLink(end, announceEvent(l))}`;
  return { main, sub };
}

/* chips: a channel (on model pages) or a model (on channel pages) with its state */
/* the state in words, so a chip never relies on colour alone: "free · ends in 4 days", "listed free · no end announced" */
const stateWords = (l) => {
  const main = endInfo(l).main;
  return l.status === "live" ? `${Tx("free ·", "free ·")} ${main}` : l.status === "listed" ? `${Tx("listed free ·", "listed free ·")} ${main}` : main;
};
/* cost to start a channel (data/channels.json): badge text, tier colour, source on hover */
const CH = Object.fromEntries((D.chans || []).map((c) => [c.name, c]));
function costText(name) {
  const e = CH[name] && CH[name].entry; if (!e) return "";
  const mo = e.period === "month" ? Tx("mo", "mo") : e.period;
  return e.kind === "subscription" ? `$${e.usd}/${mo} ${Tx("plan first", "plan first")}` : e.kind === "topup" ? `$${e.usd} ${Tx("top-up first", "top-up first")}` : short("entry_kind", e.kind);
}
const costTier = (name) => CH[name] ? V.entry_kind[CH[name].entry.kind].tier : "";
const needsPay = (name) => costTier(name) === "paid";
function costHTML(name) {
  const c = CH[name]; if (!c) return "";
  const tip = `${c.entry.note}. Source: ${c.source.label}, checked ${absDate(c.checked)}`;
  return `<a class="cost ${costTier(name)}" href="${esc(c.source.url)}" target="_blank" rel="noopener" title="${esc(tip)}">${esc(costText(name))}</a>`;
}
/* how a channel's free models can be used (ADR-017): channel default, a lane may override */
/* how to get a lane free: the channel says it once; a lane adds only what differs */
const conditionOf = (l) => [CH[l.channel] && CH[l.channel].free_condition, l.free_condition].filter(Boolean).join("; ");
const accessOf = (l) => (l && l.access) || (CH[l.channel] && CH[l.channel].access) || null;
const viaAPI = (l) => { const a = accessOf(l); return !!a && a.form === "api"; };
function accessHTML(a) {
  if (!a) return "";
  const ps = a.protocols || [], label = a.form === "api" ? (ps.length === 1 ? `${Tx("API ·", "API ·")} ${lab("protocol", ps[0])}` : ps.length ? `${Tx("API ·", "API ·")} ${ps.length} ${Tx("formats", "formats")}` : "API") : lab("access_form", a.form);
  const tip = (a.form === "api" ? Tx("Formats:", "Formats:") + " " + (a.protocols || []).map((p) => lab("protocol", p)).join(", ") : V.access_form[a.form].help) + (a.source ? `. ${Tx("Source:", "Source:")} ${a.source.label}` : "");
  const rules = (a.rules || []).map((r) => `<span class="rule" title="${esc(V.access_rule[r].help)}">${esc(lab("access_rule", r))}</span>`).join("");
  return (a.source ? `<a class="access ${a.form}" href="${esc(a.source.url)}" target="_blank" rel="noopener" title="${esc(tip)}">${esc(label)}</a>` : `<span class="access ${a.form}" title="${esc(tip)}">${esc(label)}</span>`) + rules;
}
/* region-limited lanes (e.g. free in the US only): a small tag wherever the lane appears; worldwide = no region */
const regionTag = (l) => !l.region ? "" : ZH
  ? `<span class="regiontag" title="仅 ${esc(l.region)} 可用">仅限${esc(l.region)}</span>`
  : `<span class="regiontag" title="Free only in ${esc(l.region)}">${esc(l.region)} only</span>`;
const worldwide = (l) => !l.region;
/* official links of a channel: its site and its model / price list (data/channels.json links) */
function chLinks(name, short = false) {
  const c = CH[name]; if (!c || !c.links) return "";
  const a = (u, lbl) => `<a class="extlink" href="${esc(u)}" target="_blank" rel="noopener">${lbl} ${I.ext()}</a>`;
  if (short) return a(c.links.models, Tx("prices", "prices"));
  return a(c.links.site, Tx("Website", "Website")) + (c.links.models !== c.links.site ? a(c.links.models, Tx("Models & prices", "Models & prices")) : "");
}
/* ---------- use-case views (ADR-020): All · Humans · Agents ---------- */
const VIEWS = {
  all: { label: Tx("All", "All"), long: Tx("All free lanes", "All free lanes") },
  humans: { label: Tx("Humans", "Humans"), long: Tx("Usable by a human: free, no payment first (any app, CLI or API)", "Usable by a human: free, no payment first (any app, CLI or API)") },
  agents: { label: Tx("Agents", "Agents"), long: Tx("Usable by agents and scripts: free, and an API key or a CLI that allows automation", "Usable by agents and scripts: free, and an API key or a CLI that allows automation") },
};
/* display name of a view value in running text (?use= values stay English so URLs are shareable across languages) */
const viewName = (v) => ZH ? (v === "all" ? Tx("All", "All") : v === "humans" ? Tx("Humans", "Humans") : v === "agents" ? Tx("Agents", "Agents") : v) : v;
const byV = (v) => ZH ? `${viewName(v)}可用` : `usable by ${v}`;
/* why a free lane is not usable in a view ("" = usable); one definition for every page */
function whyNot(l, v) {
  if (!isFree(l)) return Tx("not free now", "not free now");
  if (v === "humans" && needsPay(l.channel)) return Tx("needs payment first", "needs payment first");
  if (v === "agents") {
    const a = accessOf(l);
    if (!a) return Tx("access not recorded", "access not recorded");
    if ((a.rules || []).includes("no_automation")) return Tx("terms forbid automation", "terms forbid automation");
    if (a.form === "own_app") return Tx("app only", "app only");
  }
  return "";
}
const usableFor = (l, v) => v === "all" ? isFree(l) : whyNot(l, v) === "";
let VIEW = (() => {
  const q = new URLSearchParams(location.search).get("use");
  if (VIEWS[q]) return q;
  try { const s = localStorage.getItem("ft-view"); if (VIEWS[s]) return s; } catch (e) {}
  return "all";
})();
const usable = (l) => usableFor(l, VIEW);
const viewHooks = [];
const onView = (fn) => { viewHooks.push(fn); fn(); };
function setView(v) {
  if (!VIEWS[v] || v === VIEW) return;
  VIEW = v;
  try { localStorage.setItem("ft-view", v); } catch (e) {}
  const u = new URL(location.href); v === "all" ? u.searchParams.delete("use") : u.searchParams.set("use", v); history.replaceState(null, "", u);
  viewHooks.forEach((fn) => fn());
  drawViewSwitch();
  if (window.fitTopbar) window.fitTopbar();
  const live = document.getElementById("view-live");
  if (live) live.textContent = ZH ? `当前显示${D.lanes.filter(usable).length}条线路${v === "all" ? "" : byV(v)}` : `Showing ${D.lanes.filter(usable).length} lanes${v === "all" ? "" : " usable by " + v}`;
}
function drawViewSwitch() {
  const el = document.getElementById("viewsw"); if (!el) return;
  const count = Object.fromEntries(Object.keys(VIEWS).map((k) => [k, D.lanes.filter((l) => usableFor(l, k)).length]));
  const seg = `<span class="vs-seg"><span class="vs-lab">${Tx("View", "View")}</span><span role="radiogroup" aria-label="${Tx("Show lanes usable by", "Show lanes usable by")}">` + Object.entries(VIEWS).map(([k, o]) =>
    `<button type="button" role="radio" data-view="${k}" aria-checked="${k === VIEW}" tabindex="${k === VIEW ? 0 : -1}" title="${esc(o.long)}">${o.label}<small>${count[k]}</small></button>`).join("") + `</span></span>`;
  /* under 1180px: one button shows the current view and its count; the menu lists the three with counts */
  const cur = VIEWS[VIEW];
  const compact = `<span class="vs-compact"><button type="button" class="vs-btn" aria-haspopup="menu" aria-expanded="false" aria-controls="vs-menu" title="${esc(cur.long)}"><span class="vs-lab">${Tx("View", "View")}</span>${cur.label}<small>${count[VIEW]}</small><span class="caret" aria-hidden="true">▾</span></button>` +
    `<span class="vs-menu" id="vs-menu" role="menu" aria-label="${esc(Tx("Show lanes usable by", "Show lanes usable by"))}" hidden>` + Object.entries(VIEWS).map(([k, o]) =>
      `<button type="button" role="menuitemradio" data-view="${k}" aria-checked="${k === VIEW}" title="${esc(o.long)}">${o.label}<small>${count[k]}</small></button>`).join("") + `</span></span>`;
  el.innerHTML = seg + compact + `<a class="vs-help" href="${D.root}methodology${D.ext}#use-case-views" title="What these views mean">${I.help("What these views mean")}</a>`;
}
function mountViewSwitch() {
  /* prerendered pages already contain the switch: reuse it, but always attach the handlers */
  const bar = document.querySelector(".topbar .in"); if (!bar) return;
  let el = document.getElementById("viewsw");
  if (!el) { el = document.createElement("div"); el.id = "viewsw"; el.className = "viewsw"; bar.insertBefore(el, bar.querySelector(".gh")); }
  if (!document.getElementById("view-live")) { const live = document.createElement("div"); live.id = "view-live"; live.className = "sr-only"; live.setAttribute("aria-live", "polite"); document.body.appendChild(live); }
  const trigger = () => el.querySelector(".vs-btn"), menu = () => el.querySelector(".vs-menu");
  const menuOpen = (open) => { const b = trigger(), m = menu(); if (!b || !m) return; b.setAttribute("aria-expanded", String(open)); m.hidden = !open; };
  el.addEventListener("click", (ev) => {
    const item = ev.target.closest("[data-view]");
    if (item) { const fromMenu = !!item.closest(".vs-menu"); setView(item.dataset.view); if (fromMenu) { menuOpen(false); trigger() && trigger().focus(); } return; }
    if (ev.target.closest(".vs-btn")) { const open = trigger().getAttribute("aria-expanded") !== "true"; menuOpen(open); if (open) (menu().querySelector('[aria-checked="true"]') || menu().querySelector("button")).focus(); }
  });
  document.addEventListener("click", (ev) => { if (!el.contains(ev.target)) menuOpen(false); });
  el.addEventListener("keydown", (ev) => {
    const m = menu();
    if (m && !m.hidden) {
      const items = [...m.querySelectorAll("[role=menuitemradio]")], i = items.indexOf(document.activeElement);
      if (ev.key === "Escape") { menuOpen(false); trigger().focus(); ev.preventDefault(); }
      else if (ev.key === "ArrowDown" || ev.key === "ArrowUp") { items[(i + (ev.key === "ArrowDown" ? 1 : items.length - 1) + items.length) % items.length].focus(); ev.preventDefault(); }
      else if (ev.key === "Tab") menuOpen(false);
      return;
    }
    if (ev.target === trigger() && (ev.key === "ArrowDown" || ev.key === "ArrowUp")) { menuOpen(true); (menu().querySelector('[aria-checked="true"]') || menu().querySelector("button")).focus(); ev.preventDefault(); return; }
    if (!["ArrowLeft", "ArrowRight"].includes(ev.key) || !ev.target.closest(".vs-seg")) return;
    const ks = Object.keys(VIEWS), i = ks.indexOf(VIEW), n = ks[(i + (ev.key === "ArrowRight" ? 1 : ks.length - 1)) % ks.length];
    setView(n); el.querySelector(`.vs-seg [data-view="${n}"]`).focus(); ev.preventDefault();
  });
  drawViewSwitch();
}
const viewNote = () => VIEW === "all" ? "" : (ZH ? `<span class="viewnote">（${viewName(VIEW)}）</span>` : `<span class="viewnote">for ${VIEW}</span>`);
/* small per-lane marks on model and channel pages */
const useMarks = (l) => ["humans", "agents"].map((v) => { const w = whyNot(l, v); return `<span class="usemark ${w ? "no" : "yes"}" title="${esc(w ? viewName(v) + "：" + w : byV(v))}">${w ? "✕" : "✓"} ${viewName(v)}</span>`; }).join("");
/* a chip prints only the exception (an end, past end, ended, not answering); the icon carries the state, the tooltip says it in full */
const chipNote = (l) => { const m = endInfo(l).main; return (m === "no end announced" || m === Tx("no end announced", "no end announced")) ? "" : m; };
const meterBadge = (l) => {
  const m = l.meter;
  if (!m) return "";
  const v = V.meter ? V.meter[m] : null;
  if (!v) return "";
  return ZH
    ? `<span class="pool-badge ${m}" title="${esc(v.help)}">${esc(v.short || v.label)}</span>`
    : `<span class="pool-badge ${m}" title="${esc(v.help)}">${esc(v.short || v.label)}</span>`;
};
const chipTo = (href, text, l) => `<a class="chip" href="${href}" title="${esc(text + ": " + stateWords(l))}" aria-label="${esc(text + ", " + stateWords(l))}">${statusHTML(l.status, text)}${regionTag(l)}${snapMark(l)}${l.meter === "pooled" ? '<span class="meter pooled" title="' + esc(Tx("shared allowance across models", "shared allowance across models")) + '">' + esc(Tx("pooled", "pooled")) + '</span>' : ""}${chipNote(l) ? `<small>${esc(chipNote(l))}</small>` : ""}</a>`;
const channelChip = (l) => chipTo(channelHref(l.channel), l.channel, l).replace("</a>", needsPay(l.channel) ? `<span class="paymark" title="${esc(costText(l.channel))}">$</span></a>` : "</a>");
const snapMark = (l) => { const m = models[l.model], s = m && m.snapshots; return (!l.serves || !s || l.serves === s[s.length - 1].id) ? "" : `<span class="snapmark" title="${esc(Tx("serves an older snapshot:", "serves an older snapshot:") + " " + l.serves)}">${esc(l.serves)}</span>`; };
const modelChip = (l) => chipTo(modelHref(l.model), models[l.model].name, l);

/* our own measurements: the site's unique data */
/* structured "Tested by us" (lanes.limits_observed): reach · capacity · cost · quirks as chips; note and provenance fold into ⓘ.
   A channel-wide limit scope (channels.json limit_scope, e.g. Zen's per-IP allowance) is said once on the channel and shown on its lanes. */
function obsParts(l) {
  const lo = l.limits_observed; if (!lo) return [];
  const p = [];
  if (lo.reach) p.push({ t: lab("reach", lo.reach) + (lo.reach === "works" ? ` · ${shortDate(lo.date)}` : lo.checks > 1 ? ` ×${lo.checks}` : ""), c: "r-" + lo.reach, h: V.reach[lo.reach].help });
  if (lo.parallel) p.push({ t: `${lo.parallel} ${Tx("parallel", "parallel")}`, c: "obs-cap", h: Tx("parallel runs worked in our test", `${lo.parallel} parallel runs worked in our test`) });
  const scope = lo.scope || (CH[l.channel] && CH[l.channel].limit_scope && CH[l.channel].limit_scope.value);
  if (scope) p.push({ t: lab("limit_scope", scope), c: "obs-cap", h: V.limit_scope[scope].help });
  if (lo.load) p.push({ t: lab("under_load", lo.load), c: "obs-cap", h: V.under_load[lo.load].help });
  if (lo.cost) p.push({ t: lab("cost_seen", lo.cost), c: "cost0", h: V.cost_seen[lo.cost].help });
  (lo.quirks || []).forEach((q) => p.push({ t: lab("quirk", q), c: "quirk", h: V.quirk[q].help }));
  return p;
}
const shortDate = (d) => { const x = new Date(pd(d).t); return `${MON[x.getUTCMonth()]} ${x.getUTCDate()}`; };
const obsText = (l) => obsParts(l).map((x) => x.t).concat(l.limits_observed && l.limits_observed.note ? [l.limits_observed.note] : []).join(" · ");
function measuredHTML(l, badge = false) {
  const lo = l.limits_observed;
  if (!lo) return `<span class="muted">${Tx("not measured", "not measured")}</span>`;
  const parts = obsParts(l), shown = badge ? parts.slice(0, 2) : parts;
  const prov = [lo.note, `${Tx("checked", "checked")} ${absDate(lo.date)}`, lo.checks > 1 ? `${lo.checks} ${Tx("checks", "checks")}` : "", lo.networks > 1 ? `${Tx("from", "from")} ${lo.networks} ${Tx("networks", "networks")}` : ""].filter(Boolean).join(" · ");
  return `<span class="obs${badge ? " badge" : ""}">${I.bolt()}${shown.map((x) => `<span class="ob ${x.c}" title="${esc(x.h)}">${esc(x.t)}</span>`).join("")}` +
    (badge ? "" : `<details class="obs-i"><summary aria-label="${esc(Tx("Details of our check", "Details of our check"))}">${helpIcon()}</summary><span>${esc(prov)}</span></details>`) + `</span>`;
}
/* a live lane not re-checked for 7 days is due for a re-check: shown, and not counted as confirmed (OBSERVE.md) */
const STALE_DAYS = 7;
const isStale = (l) => (l.status === "live" || l.status === "overdue") && -daysTo(pd(l.checked.date).t) > STALE_DAYS;
const checkedSub = (l) => {
  const age = -daysTo(pd(l.checked.date).t), due = isStale(l), old = age > 30;
  return `<span class="sub">${esc(lab("check_method", l.checked.method))} · <span class="${due || old ? "stale" : ""}" title="${due ? esc(Tx("Last checked", "Last checked") + ` ${age} ` + Tx("days ago; live lanes are re-checked within", "days ago; live lanes are re-checked within") + ` ${STALE_DAYS} ` + Tx("days", "days")) : ""}">${esc(absDate(l.checked.date))}${due ? ` · ${Tx("re-check due", "re-check due")}` : old ? ` · ${Tx("stale", "stale")}` : ""}</span></span>`;
};
function policyHTML(k) {
  const icon = k === "zero_retention" ? I.lock() : k === "may_train" ? I.eye() : I.help();
  return `<span class="pol ${k}" title="${esc(lab("data_policy", k))}">${icon}${esc(short("data_policy", k))}</span>`;
}
const idHTML = (l) => l.model_id === "not recorded"
  ? `<span class="muted">${Tx("not recorded", "not recorded")}</span>`
  : `<code class="id">${esc(l.model_id)}</code><button type="button" class="copy" data-copy="${esc(l.model_id)}" aria-label="${esc(Tx("Copy model ID", "Copy model ID") + " " + esc(l.model_id))}">${I.copy()}</button>`;
/* published limits (lanes.limits_stated): numbers first, "≈" for community readouts; the note folds into ⓘ */
const statedNums = (ls) => [ls.per_day && `${ls.per_day}/day`, ls.per_minute && `${ls.per_minute}/min`, ls.hours_day && `${ls.hours_day} h/day`, ls.tokens_day && `${ls.tokens_day / 1e6}M tok/day`].filter(Boolean).join(" · ");
const limitHTML = (l) => {
  const ls = l.limits_stated, nums = statedNums(ls);
  const head = nums ? `<b class="mono">${ls.basis === "community" ? "≈" : ""}${esc(nums)}</b>` : `<span class="muted nowrap">${esc(lab("limit_basis", ls.basis))}</span>`;
  const tip = V.limit_basis[ls.basis].help;
  const main = ls.source ? `<a href="${esc(ls.source)}" target="_blank" rel="noopener" title="${esc(tip)}">${head}</a>` : `<span title="${esc(tip)}">${head}</span>`;
  return main + (ls.note ? `<details class="obs-i"><summary aria-label="${esc(Tx("About this limit", "About this limit"))}">${helpIcon()}</summary><span>${esc(ls.note)}</span></details>` : "");
};
/* FT Intelligence (ADR-036): m.ft = {status, center, low, high, evidence, independent, exact, sources}.
   exact (3+ sources, one independent of the vendor) = an integer · fewer = a 5-point band · none = — */
const ftOf = (m) => (m.ft && m.ft.status === "ok" ? m.ft : null);
const ftValue = (m) => { const f = ftOf(m); return f ? f.center : null; };
/* ADR-037: the score on a given day: a model with several snapshots applies each snapshot's own score from its date, so an in-place upgrade does not rewrite past days */
const scoreOn = (m, dayT) => { const f = ftOf(m); if (!f) return null; const h = f.history; if (!h) return f.center; let c = h[0].center; for (const x of h) if (pd(x.date).t <= dayT) c = x.center; return c; };
const isBand = (m) => { const f = ftOf(m); return !!f && !f.exact; };
const band = (m) => { const f = ftOf(m); return f ? [f.low, f.high] : null; };
const ftLabel = (m) => { const f = ftOf(m); return f ? (f.exact ? String(Math.round(f.center)) : `${f.low}–${f.high}`) : "—"; };
const ftTxt = (m) => "FTI " + ftLabel(m);
/* one ranking for every page (ADR-006 as revised by ADR-036): by the centre; an integer score gets one rank (#7),
   a band gets the range of ranks its ends would take against the other models' centres (#10–15) */
const scoredAll = D.models.filter(ftOf).sort((a, b) => ftValue(b) - ftValue(a) || a.name.localeCompare(b.name));
/* ADR-020: rank inside the current use-case view */
const viewScored = () => VIEW === "all" ? scoredAll : scoredAll.filter((m) => lanesOf(m.id).some(usable));
let scored = scoredAll;
function rankOf(m) {
  const f = ftOf(m); if (!f) return null;
  const vals = viewScored().filter((x) => x.id !== m.id).map(ftValue);
  return { a: 1 + vals.filter((v) => v > f.high).length, b: 1 + vals.filter((v) => v > f.low).length, band: !f.exact };
}
const rankLabel = (r) => `#${r.a}${r.b > r.a ? "–" + r.b : ""}`;
function rankText(m) {
  const r = rankOf(m); if (!r) return "";
  const n = viewScored().length, where = VIEW === "all" ? Tx("with an FTI score", "with an FTI score") : `${Tx("with an FTI score", "with an FTI score")}，${byV(VIEW)}`;
  return r.b > r.a ? (ZH ? `共 ${n} 个${where}，介于 #${r.a} 和 #${r.b} 之间` : `between #${r.a} and #${r.b} of the ${n} ${where}`) : (ZH ? `共 ${n} 个${where}中排 #${r.a}` : `#${r.a} of ${n} ${where}`);
}
const SRC_TYPE = { leaderboard: ["leaderboard", "排行榜"], third_party: ["third party", "第三方"], vendor: ["vendor", "厂商自报"], community: ["community", "社区"], leak: ["leak", "泄露"] };
const srcType = (t) => (SRC_TYPE[t] || [t, t])[ZH ? 1 : 0];
function ftWhy(s) {
  if (s.why === "excluded") return esc(s.note || "");
  if (s.why === "few_refs") return ZH ? `只有 ${s.n} 个参考模型` : `only ${s.n} reference models`;
  if (s.why === "low_r") return ZH ? `相关系数 ${s.r} 偏低` : `correlation ${s.r} too low`;
  if (s.why === "older_snapshot") return ZH ? `旧快照（${esc(s.snapshot)}）的证据` : `evidence for an older snapshot (${esc(s.snapshot)})`;
  if (s.why === "harness") return ZH ? "没有同一评测框架的参考分" : "no reference runs on the same harness";
  if (s.why === "other_mode") return ZH ? "推理模式不同，不混算" : "a different reasoning mode, not mixed";
  if (s.why === "floor") return ZH ? "多数参考模型同分，无法拟合" : "most reference models share one score";
  return ZH ? "该基准尚无参考模型" : "no reference models for this benchmark";
}
function ftPanel(m) {
  const f = m.ft, n = f.evidence;
  const row = (s) => s.method === "aa"
    ? `<li><a href="${esc(s.url)}" target="_blank" rel="noopener">Artificial Analysis</a> · ${esc(srcType(s.type))}</li>`
    : `<li>${s.used ? `<b class="mono" title="${esc(Tx("this source alone puts the model at", "this source alone puts the model at"))}">${esc(s.implied)}</b> ` : ""}<a href="${esc(s.url)}" target="_blank" rel="noopener">${esc(s.name)}</a>: ${esc(s.value)} · ${esc(({vendor: ZH ? "厂商" : "vendor", independent: ZH ? "独立" : "independent", community: ZH ? "社区" : "community", selftest: ZH ? "自测" : "self-test"})[s.source_kind] || srcType(s.type))}${s.snapshot ? ` · ${esc(s.snapshot)}` : ""}${s.used ? (s.peers_used ? (ZH ? ` · 对照同表模型换算（${esc(s.peers_used.join("、"))}）` : ` · read against ${esc(s.peers_used.join(", "))} in the same table`) : "") : ` · <span class="muted">${Tx("not used:", "not used:")} ${ftWhy(s)}</span>`}</li>`;
  const head = f.status === "ok"
    ? (ZH ? `${n} 个来源，其中 ${f.independent} 个独立于厂商：中心 ${f.center}${f.exact ? "" : f.disagree ? "，来源分歧较大，所以显示为区间" : "，来源不足 3 个或没有独立来源，所以显示为区间"}${f.disagree && f.exact ? " · 来源分歧较大" : ""}。` + (f.vendor_only ? " 全部是厂商自报，可信度低。" : "")
           : `${n} source${n === 1 ? "" : "s"}, ${f.independent} independent of the vendor: centre ${f.center}${f.exact ? "" : f.disagree ? "; the sources disagree widely, so shown as a band" : "; fewer than 3 sources or none independent, so shown as a band"}${f.disagree && f.exact ? " · sources disagree widely" : ""}.` + (f.vendor_only ? " Vendor claims only: low confidence." : ""))
    : (ZH ? "暂时没有可用来源。" : "No usable source yet.");
  const stale = f.stale_snapshot ? (ZH ? " 当前快照还没有证据，这里用的是旧快照的证据，所以显示为区间。" : " No evidence for the current snapshot yet: this comes from an older snapshot, so it is shown as a band.") : "";
  return `<div class="estpanel"><p>${head}${stale}</p><ul>${f.sources.map(row).join("")}</ul><p class="muted"><a href="https://github.com/dimpurr/freetokens/blob/main/METHOD.md">${Tx("how FTI is computed", "how FTI is computed")}</a></p></div>`;
}
function ftHTML(m, bare) {
  const f = ftOf(m), has = m.ft && m.ft.sources && m.ft.sources.length;
  if (!f && !has) return `<span class="muted">—</span>`;
  return `<details class="estd"><summary class="aa${f && f.exact ? "" : " est"}" title="${esc(Tx("FT Intelligence: tap for the sources", "FT Intelligence: tap for the sources"))}">${bare ? "" : "<small>FTI</small>"}${ftLabel(m)} ${I.help()}</summary>${ftPanel(m)}</details>`;
}
/* P7: one line under the score chip when it is a band: how many sources */
const ftSrc = (m) => { const f = ftOf(m); return f ? `${f.evidence} ${ZH ? "个来源" : `source${f.evidence === 1 ? "" : "s"}`}` : ""; };
const ftSource = (m) => isBand(m) ? `<span class="sub">${ftSrc(m)}</span>` : "";

/* score bar under the FTI number, on a fixed 0–60 scale so bars compare across pages; a band draws its range */
const SCORE_MAX = 60;
function scoreBar(m) {
  const pc = (v) => Math.max(0, Math.min(100, (100 * v) / SCORE_MAX)).toFixed(1), f = ftOf(m);
  if (!f) return "";
  if (f.exact) return `<span class="sbar" aria-hidden="true"><i style="width:${pc(f.center)}%"></i></span>`;
  return `<span class="sbar" aria-hidden="true"><i class="est" style="left:${pc(f.low)}%;width:${(pc(f.high) - pc(f.low)).toFixed(1)}%"></i></span>`;
}

/* compact key shown above tables */
const keyHTML = () => [
  ...Object.keys(V.status).map((k) => statusHTML(k)),
  `<span class="measured">${I.bolt()}${Tx("tested by us", "tested by us")}</span>`,
  `<span class="pol zero_retention">${I.lock()}${Tx("no retention", "no retention")}</span>`,
  `<span class="pol may_train">${I.eye()}${Tx("may train", "may train")}</span>`,
  `<span><span class="conf official">${esc(lab("end_confidence", "official"))}</span> <span class="conf inferred">${esc(lab("end_confidence", "inferred"))}</span> ${Tx("end date", "end date")}</span>`,
].map((x) => `<span>${x}</span>`).join("");

const legendHTML = () => [["status", Tx("Status", "Status")], ["entry_kind", Tx("Cost to start a channel", "Cost to start a channel")], ["access_form", Tx("How the free models can be used", "How the free models can be used")], ["access_rule", Tx("Rules", "Rules")], ["end_confidence", Tx("End-date confidence", "End-date confidence")], ["check_method", Tx("Checked by", "Checked by")], ["channel_type", Tx("Channel type", "Channel type")], ["data_policy", Tx("Data policy", "Data policy")]].map(([v, name]) =>
  `<div><h3>${name}</h3><dl>${Object.entries(V[v]).map(([k, o]) => `<dt>${v === "status" ? statusHTML(k, o.label) : esc(o.label)}</dt>${o.help ? `<dd>${esc(o.help)}</dd>` : ""}`).join("")}</dl></div>`
).join("");

/* ---------- lane chart: bars = free period, markers = events (tap to jump) ---------- */
function renderChart(el, rows, fit = false, stick = false) {
  const ends = D.lanes.map((l) => effEnd(l) && pd(effEnd(l)).t).filter(Boolean);
  const starts = rows.map((l) => l.started.date && pd(l.started.date).t).filter(Boolean);
  const t0 = fit ? Math.min(todayT - 35 * DAY, Math.max(todayT - 120 * DAY, ...starts.map((t) => t - 3 * DAY))) : todayT - 35 * DAY;
  const t1 = Math.max(todayT + 14 * DAY, ...ends.map((t) => t + 4 * DAY));
  const x = (t) => ((Math.min(Math.max(t, t0), t1) - t0) / (t1 - t0)) * 100;
  const pct = (t) => x(t).toFixed(3) + "%";
  let ticks = "";
  const dow = new Date(t0).getUTCDay();
  for (let t = t0 + ((8 - dow) % 7) * DAY; t <= t1; t += 7 * DAY) ticks += `<div class="tick" style="left:${pct(t)}"><span>${MON[new Date(t).getUTCMonth()]} ${new Date(t).getUTCDate()}</span></div>`;
  let html = `<div class="lbl axis-l"></div><div class="axis">${ticks}<div class="todayline" style="left:${pct(todayT)}"><span>${Tx("today", "today")}</span></div></div>`;
  for (const l of rows) {
    const s = l.started.date ? pd(l.started.date).t : null;
    const ann = l.ends.announced ? pd(l.ends.announced).t : null;
    const end = effEnd(l) ? pd(effEnd(l)).t : null;
    const conf = l.ends.confidence;
    /* unknown start: begin at the model's earliest recorded start, never at the chart's edge */
    const sib = D.lanes.filter((x) => x.model === l.model && x.started.date).map((x) => pd(x.started.date).t);
    const from = s ?? (sib.length ? Math.min(...sib) : t0);
    let segs = "";
    if (l.status === "unavailable" || l.status === "ended") {
      const e = endedEvent(l), stop = e ? pd(e.date).t : todayT;
      segs += `<div class="seg past unavailable" style="left:${pct(from)};width:calc(${pct(stop)} - ${pct(from)})"></div>`;
      if (e) segs += `<div class="note" style="left:calc(${pct(stop)} + 8px)">${approximateEnd(l, e) ? (ZH ? "不晚于 " : "ended by ") : (ZH ? "结束于 " : "ended ")}${esc(absDate(e.date).replace(" UTC", ""))}</div>`;
    } else {
      const pastEnd = l.status === "overdue" && ann ? ann : todayT;
      segs += `<div class="seg past" style="left:${pct(from)};width:calc(${pct(Math.min(pastEnd, todayT))} - ${pct(from)})"></div>`;
      if (l.status === "overdue" && ann) segs += `<div class="seg over" style="left:${pct(ann)};width:calc(${pct(todayT)} - ${pct(ann)})"></div>`;
      if (end && end > todayT) {
        segs += `<div class="seg fut ${conf}" style="left:${pct(todayT)};width:calc(${pct(end)} - ${pct(todayT)})"></div>`;
        segs += `<div class="cap ${conf}" style="left:${pct(end)}"></div>`;
        segs += `<div class="note" style="left:calc(${pct(end)} + 8px)">${esc(absDate(effEnd(l)).replace(/, \d\d:\d\d UTC/, ""))} · ${esc(lab("end_confidence", conf))}</div>`;
      } else if (!end) {
        segs += `<div class="seg fut none" style="left:${pct(todayT)};width:calc(${pct(t1)} - ${pct(todayT)})"></div>`;
        segs += `<div class="note" style="left:calc(${pct(todayT)} + 8px)">${Tx("no end announced", "no end announced")}</div>`;
      } else if (l.status === "overdue") {
        segs += `<div class="note" style="left:calc(${pct(end)} + 8px)">${Tx("no new date", "no new date")}</div>`;
      }
    }
    /* stick (channel, maker pages): the label stays in view when the chart is scrolled to today */
    if (s && s < t0) segs += `<div class="${stick ? "since stuck" : "since"}">◀ ${Tx("since", "since")} ${esc(absDate(l.started.date))}</div>`;
    if (!s) segs += stick ? `<div class="since stuck" style="margin-left:calc(${pct(from)} + 4px)">${Tx("start not recorded", "start not recorded")}</div>`
                          : `<div class="since" style="left:calc(${pct(from)} + 4px)">${Tx("start not recorded", "start not recorded")}</div>`;
    for (const e of D.events.filter((e) => (e.lanes || []).includes(l.id))) {
      const tt = pd(e.date).t; if (tt < t0) continue;
      const tip = `${absDate(e.date)}: ${lab("event_kind", e.kind)}. ${e.text}`;
      segs += `<a class="ev ${e.kind}" href="#${evId(e)}" style="left:${pct(tt)}" title="${esc(tip)}" aria-label="${esc(tip)}"></a>`;
    }
    html += `<div class="lbl"><div class="m">${mlink(l.model)}</div><div class="c">${clink(l.channel)} ${statusHTML(l.status)}</div></div><div class="trk">${segs}</div>`;
  }
  el.innerHTML = html;
  /* on narrow screens the chart scrolls: start with today in view, not the oldest week */
  const sc = el.parentElement;
  requestAnimationFrame(() => { if (sc.scrollWidth > sc.clientWidth) sc.scrollLeft = Math.max(0, sc.scrollWidth * (x(todayT) / 100) - sc.clientWidth * 0.55); });
}
const chartKey = [
  `<span><i style="background:var(--live)"></i>${Tx("free so far", "free so far")}</span>`,
  `<span><i style="background:repeating-linear-gradient(135deg,var(--overdue) 0 4px,var(--overdue-soft) 4px 8px)"></i>${Tx("past announced end", "past announced end")}</span>`,
  `<span><i style="background:var(--live-soft);border:2px solid var(--live)"></i>${Tx("official end ahead", "official end ahead")}</span>`,
  `<span><i style="border:2px dashed var(--live)"></i>${Tx("inferred end ahead", "inferred end ahead")}</span>`,
  `<span><i style="background:linear-gradient(90deg,var(--live-soft),transparent)"></i>${Tx("no end announced", "no end announced")}</span>`,
  `<span><i style="background:var(--off)"></i>${Tx("ended / not answering", "ended / not answering")}</span>`,
  `<span>${Tx("● event · ◆ end announced · tap one to see it", "● event · ◆ end announced · tap one to see it")}</span>`,
].join("");

/* ---------- timeline grouped by UTC day; times link to the source ---------- */
function timelineHTML(evs, flat = false) {
  const sorted = [...evs].sort((a, b) => pd(b.date).t - pd(a.date).t);
  let out = "", lastDay = null;
  for (const e of sorted) {
    const d = pd(e.date), x = new Date(d.t);
    const dayKey = d.p === "month" ? e.date : x.toISOString().slice(0, 10);
    if (dayKey !== lastDay) {
      lastDay = dayKey;
      const label = d.p === "month" ? absDate(e.date) : `${WD[x.getUTCDay()]}, ${MON[x.getUTCMonth()]} ${x.getUTCDate()}${x.getUTCFullYear() !== thisYear ? ", " + x.getUTCFullYear() : ""}`;
      const rel = d.p === "month" ? "" : relDays(Date.parse(dayKey + "T00:00Z"));
      out += `<div class="day">${esc(label)}${rel ? `<span>${esc(rel)}</span>` : ""}</div>`;
    }
    const time = d.p === "minute" ? x.toISOString().slice(11, 16) : "";
    const timeLink = e.source.url ? `<a href="${esc(e.source.url)}" target="_blank" rel="noopener" title="Open the source">${time}</a>` : time;
    /* flat (channel, maker, offer, timeline pages): the time goes into the header row, no time column */
    const open = flat ? `<div class="it" id="${evId(e)}"><div class="b">` : `<div class="it" id="${evId(e)}"><div class="t">${timeLink}</div><div class="b">`;
    const lead = flat && time ? `<span class="t">${timeLink}</span>` : "";
    const src = e.source.url ? `<a href="${esc(e.source.url)}" target="_blank" rel="noopener">${esc(e.source.label)} ${I.ext()}</a>` : esc(e.source.label);
    out += `${open}
      <div class="h">${lead}<span class="k ${esc(e.kind)}">${esc(lab("event_kind", e.kind))}</span>${(e.lanes || []).map((i) => `<span class="lane">${mlink(lanes[i].model)} · ${clink(lanes[i].channel)}</span>${statusHTML(lanes[i].status)}`).join(" ")}${(e.offers || []).map((o) => OF[o] ? `<span class="lane">${olink(o)}</span>${statusHTML(OF[o].status)}` : "").join(" ")}</div>
      <div class="x">${esc(e.text)}${e.end_date ? ` <span class="muted">→ ${Tx("end date", "end date")} ${esc(absDate(e.end_date))}</span>` : ""}</div>
      <div class="s">${Tx("Source:", "Source:")} ${src}${e.source.note ? ` · ${esc(e.source.note)}` : ""}</div>
    </div></div>`;
  }
  return out || `<p class="muted" style="padding:12px 16px;margin:0">${Tx("No events recorded.", "No events recorded.")}</p>`;
}


/* ---------- copy buttons ---------- */
document.addEventListener("click", (ev) => {
  const b = ev.target.closest("[data-copy]"); if (!b) return;
  const old = b.innerHTML;
  const done = () => { b.textContent = Tx("copied", "copied"); setTimeout(() => (b.innerHTML = old), 1500); };
  const fallback = () => { const r = document.createRange(); r.selectNodeContents(b.previousElementSibling); const s = getSelection(); s.removeAllRanges(); s.addRange(r); b.textContent = Tx("selected", "selected"); setTimeout(() => (b.innerHTML = old), 2500); };
  try { navigator.clipboard.writeText(b.dataset.copy).then(done, fallback); } catch (e) { fallback(); }
});

const stamp = () => `<span class="fresh">${Tx("data as of", "data as of")} <b>${esc(absDate(D.built))}</b> <span class="muted">· ${Tx("today", "today")} ${esc(absDate(new Date(now).toISOString().slice(0, 10)))} UTC ·</span> <a href="${D.root}methodology${D.ext}">${Tx("methodology", "methodology")}</a></span>`;
/* P3: catalogue size + freshness in one row of figures (home) */
const fig = (n, label, cls = "") => `<span${cls ? ` class="${cls}"` : ""}><b>${n}</b>${label}</span>`;
const metaStrip = () => (VIEW === "all" ? "" : fig(D.lanes.filter(usable).length, byV(VIEW), "viewcount")) + fig(D.lanes.filter(isFree).length, Tx("free now", "free now")) + fig(D.lanes.length, Tx("lanes", "lanes")) + `<span class="tested" title="${esc(Tx("Tested by us", "Tested by us") + " " + Tx("marks limits we measured on our own account, which you won't find in announcements.", "marks limits we measured on our own account, which you won't find in announcements."))}"><b>${D.lanes.filter((l) => l.limits_observed).length}</b><span>${I.bolt()} ${Tx("tested by us", "tested by us")}</span></span>` + fig(D.models.length, Tx("models", "models")) + fig(channels.length, Tx("channels", "channels")) + fig(D.events.length, Tx("events", "events")) + stamp();

/* ---------- shared sections (home highlights and the full /lanes page) ---------- */
/* lanes: the view is the base filter; buttons refine it ("no payment needed" hides in Humans, where it is always true) */
function mountLanes(limit) {
  const filt = { type: null, status: null, tested: null, ends: null, nopay: null, api: null, world: null };
  try { Object.assign(filt, JSON.parse(localStorage.getItem("ft-filters-v2") || "{}")); } catch (e) {}
  if ($("key")) $("key").innerHTML = keyHTML();
  const keys = ["type", "status", "tested", "ends", "nopay", "api", "world"];
  const base = (l) => VIEW === "all" || usable(l);
  const passes = (l, f, v) => !v || (f === "type" ? l.type === v : f === "status" ? l.status === v : f === "tested" ? !!l.limits_observed : f === "ends" ? !!effEnd(l) : f === "nopay" ? !needsPay(l.channel) : f === "api" ? viaAPI(l) : f === "world" ? worldwide(l) : true);
  const count = (f, v) => D.lanes.filter((l) => base(l) && keys.every((k) => k === f || passes(l, k, filt[k])) && passes(l, f, v)).length;
  function renderFilters() {
    if (limit) return;
    if (VIEW === "humans") filt.nopay = null;
    const btn = (f, v, html) => {
      const n = count(f, v), pressed = (filt[f] || "") === v;
      return `<button type="button" id="f-${f}-${v || "all"}" data-f="${f}" data-v="${v}" aria-pressed="${pressed}"${n === 0 && !pressed ? " disabled" : ""}>${html}<small class="n">${n}</small></button>`;
    };
    const present = (f) => [...new Set(D.lanes.filter(base).map((l) => l[f]))];
    $("filters").innerHTML =
      `<span class="lab">${Tx("Show", "Show")}</span>` + btn("tested", "", Tx("all lanes", "all lanes")) + btn("tested", "yes", `${I.bolt()} ${Tx("tested by us", "tested by us")}`) + btn("ends", "yes", Tx("has end date", "has end date")) + (VIEW === "humans" ? "" : btn("nopay", "yes", Tx("no payment needed", "no payment needed"))) + btn("api", "yes", Tx("API key works", "API key works")) + btn("world", "yes", Tx("available worldwide", "available worldwide")) + `<span class="gap"></span>` +
      `<span class="lab">${Tx("Status", "Status")}</span>` + btn("status", "", Tx("any", "any")) + present("status").map((k) => btn("status", k, statusHTML(k))).join("") + `<span class="gap"></span>` +
      `<span class="lab">${Tx("Type", "Type")}</span>` + btn("type", "", Tx("any", "any")) + present("type").map((k) => btn("type", k, esc(lab("channel_type", k)))).join("");
  }
  function renderLanes() {
    let rows = D.lanes.filter((l) => base(l) && (limit || keys.every((k) => passes(l, k, filt[k]))));
    const total = rows.length;
    if (limit) {
      /* home: the lanes most worth a look: free now, tested by us, ending soonest, best scored */
      const sc = (l) => ftValue(models[l.model]) ?? -1, end = (l) => effEnd(l) ? pd(effEnd(l)).t : Infinity;
      rows = rows.filter(isFree).sort((a, b) => (b.status === "live") - (a.status === "live") || !!b.limits_observed - !!a.limits_observed || end(a) - end(b) || sc(b) - sc(a)).slice(0, limit);
      $("lanes-count").textContent = ZH ? `${rows.length}／${total} 条${VIEW === "all" ? "" : byV(VIEW)} · ${Tx("free now", "free now")}，${Tx("tested by us", "tested by us")}优先` : `${rows.length} of ${total}${VIEW === "all" ? "" : " usable by " + VIEW} · free now, tested by us first`;
      $("lanes-more").innerHTML = `<a class="seeall" href="${D.root}lanes${D.ext}${VIEW === "all" ? "" : "?use=" + VIEW}">${ZH ? `全部 ${total} 条线路，含筛选与完整图表 →` : `All ${total} lanes, with filters and the full chart →`}</a>`;
    } else $("lanes-count").textContent = ZH ? `${rows.length}／${D.lanes.length} 条${VIEW === "all" ? "" : " · " + byV(VIEW)}` : `${rows.length} of ${D.lanes.length}${VIEW === "all" ? "" : " · usable by " + VIEW}`;
    $("lanes").innerHTML = rows.map((l) => {
      const e = endInfo(l);
      return `<tr>
        <td class="lane"><span class="ent">${modelTile(models[l.model])}<span><span class="name">${mlink(l.model)}</span><span class="sub chan">${chanLogo(l.channel)} ${clink(l.channel)} <span class="tag" title="${esc(Tx("Channel type", "Channel type"))}">${esc(lab("channel_type", l.type))}</span></span><span class="mid">${idHTML(l)}</span></span></span></td>
        <td class="nowrap" data-label="${Tx("Status · end", "Status · end")}"><span title="${esc(lab("status", l.status))}">${statusHTML(l.status, e.main)}</span><span class="sub">${e.sub}</span></td>
        <td data-label="${Tx("Tested by us", "Tested by us")}">${measuredHTML(l)}${checkedSub(l)}</td>
        <td class="cond" data-label="${Tx("Limit · condition", "Limit · condition")}">${costHTML(l.channel)} ${regionTag(l)} ${meterBadge(l)} ${limitHTML(l)}${l.free_condition ? `<span class="sub">${esc(l.free_condition)}</span>` : ""}</td>
        <td data-label="${Tx("Data", "Data")}">${policyHTML(l.data_policy)}</td>
      </tr>`;
    }).join("") || `<tr><td colspan="5" class="muted">${Tx("No lanes match these filters.", "No lanes match these filters.")}</td></tr>`;
  }
  if ($("filters")) $("filters").addEventListener("click", (ev) => {
    const b = ev.target.closest("button"); if (!b) return;
    const v = b.dataset.v || null;
    filt[b.dataset.f] = ["ends", "nopay", "api", "world"].includes(b.dataset.f) && filt[b.dataset.f] === v ? null : v;
    try { localStorage.setItem("ft-filters-v2", JSON.stringify(filt)); } catch (e) {}
    renderFilters(); renderLanes();
  });
  onView(() => { renderFilters(); renderLanes(); });
}

/* chart: lanes usable in the view */
function mountChart(minScore) {
  onView(() => {
  const order = { overdue: 0, live: 1, listed: 2, unavailable: 3, ended: 4 };
  const rows = D.lanes.filter((l) => (VIEW === "all" || usable(l)) && (minScore == null || (isFree(l) && (effEnd(l) || (ftValue(models[l.model]) ?? -1) >= minScore)))).sort((a, b) => {
    const ea = effEnd(a) ? pd(effEnd(a)).t : Infinity, eb = effEnd(b) ? pd(effEnd(b)).t : Infinity;
    return ea - eb || order[a.status] - order[b.status];
  });
  renderChart($("chart"), rows);
  $("chartkey").innerHTML = chartKey;
});
}

/* one row of the models table (home, maker pages). The rank sits at the head of the model cell (no column of its own);
   ended lanes beyond the two most recent fold behind "+n ended", like lanes outside the view fold behind "+n other". */
const ENDED_SHOWN = 2;
function modelRow(m, i, off, TOP = 10) {
    const n = eventsOf(m.id).length;
    const c = m.context.match(/^([\d.]+[KM])\s*(.*)$/);
    const ctx = c ? `<b class="mono">${esc(c[1])}</b>${c[2] ? `<span class="sub">${esc(c[2])}</span>` : ""}` : `<span class="muted">${esc(m.context.split(" (")[0])}</span><span class="sub">${esc((m.context.split(" (")[1] || "").replace(/\)$/, ""))}</span>`;
    const img = { yes: `<span class="st live">${I.image()} yes</span>`, partial: `<span class="pol may_train">${I.image()} unreliable</span>`, no: `<span class="muted">no</span>`, not_checked: `<span class="muted">not checked</span>` }[m.image_input];
    const r = off ? null : rankOf(m);
    const ls = lanesOf(m.id), ok = VIEW === "all" ? ls : ls.filter(usable), rest = VIEW === "all" ? [] : ls.filter((l) => !usable(l));
    const endT = (l) => { const e = endedEvent(l); return e ? pd(e.date).t : 0; };
    const ended = ok.filter((l) => l.status === "ended").sort((a, b) => endT(b) - endT(a)), active = ok.filter((l) => l.status !== "ended");
    const foldEnded = ended.length > ENDED_SHOWN ? ended.slice(ENDED_SHOWN) : [];
    const shown = [...active, ...ended.slice(0, ended.length - foldEnded.length)];
    const hide = (l, why) => channelChip(l).replace('class="chip"', `class="chip off" title="${esc(l.channel + ": " + why)}"`);
    const folded = foldEnded.map((l) => hide(l, stateWords(l))).join("") + rest.map((l) => hide(l, whyNot(l, VIEW) || Tx("not free now", "not free now"))).join("");
    const nFold = foldEnded.length + rest.length;
    const foldLabel = rest.length ? `+${nFold} ${Tx("other", "other")}` : `+${nFold} ${Tx("ended", "ended")}`;
    const regionOnly = r && ok.some(isFree) && !ok.some((l) => isFree(l) && worldwide(l));
    /* meta line for the folded table (641-1099px): context, image icon, events; a value that is not there is left out */
    const sep = ` <span class="muted">·</span> `;
    const ctxMeta = c ? (c[2] ? `<b class="mono" title="${esc(m.context)}">${esc(c[1])}*</b>` : `<b class="mono">${esc(c[1])}</b>`) : `<span title="${esc(m.context)}">${esc(m.context.split(" (")[0])}</span>`;
    const imgMeta = { yes: `<span title="${esc(Tx("image input", "image input"))}">${I.image()}</span>`, partial: `<span class="pol may_train" title="${esc(Tx("image input unreliable", "image input unreliable"))}">${I.image()}</span>`, no: "", not_checked: `<span class="muted" title="${esc(Tx("image input not checked", "image input not checked"))}">${Tx("img ?", "img ?")}</span>` }[m.image_input];
    const evMeta = n ? `<a href="${modelHref(m.id)}#events">${n} ${ZH ? "个事件" : `event${n === 1 ? "" : "s"}`}</a>` : "";
    const foldMeta = [ctxMeta, imgMeta, evMeta].filter(Boolean).join(sep);
    return `<tr class="${i >= TOP ? "more" : ""}${off ? " offrow" : ""}">
      <td><span class="ent"><span class="rk${r && r.band ? " est" : ""}"${r ? ` title="${esc(rankText(m))}"` : ""}>${r ? esc(rankLabel(r)) : ""}</span>${modelTile(m)}<span><span class="name">${mlink(m.id)}</span><span class="sub">${mklink(m.maker)}${regionOnly ? " " + regionTag(ok.find(isFree)) : ""}</span><span class="sub fold-meta">${foldMeta}</span></span></span></td>
      <td class="nowrap" data-label="${Tx("FTI", "FTI")}"><span class="aacell">${ftHTML(m)}${scoreBar(m)}</span>${ftSource(m)}</td>
      <td data-label="${Tx("Free on", "Free on")}"><div class="chips">${shown.map(channelChip).join("")}${offersFor(m.id).filter((o) => offerUsable(o)).map((o) => `<a class="chip offerchip" href="${offerHref(o.id)}" title="${esc(o.name + ": " + o.gets.text + " " + lab("per", o.gets.per) + (ZH ? "（与其他模型共用的额度）" : " (an allowance shared with other models)"))}">via ${esc(o.channel || o.provider)}</a>`).join("")}${folded}${nFold ? `<button type="button" class="morechips" aria-expanded="false" data-label="${esc(foldLabel)}">${esc(foldLabel)}</button>` : ""}</div></td>
      <td class="m-hide fold" data-label="${Tx("Context", "Context")}">${ctx}</td>
      <td class="nowrap m-hide fold" data-label="${Tx("Images", "Images")}">${img}</td>
      <td class="nowrap m-hide fold" data-label="${Tx("Events", "Events")}">${n ? `<a href="${modelHref(m.id)}#events">${n} ${ZH ? "个事件" : `event${n === 1 ? "" : "s"}`}</a>` : `<span class="muted">${Tx("none", "none")}</span>`}</td>
    </tr>`;
  }

/* in-page events for cookieless analytics (OBSERVE.md §1): no-ops unless the PostHog snippet loaded */
const track = (event, props) => { try { if (window.posthog && window.posthog.capture) window.posthog.capture(event, props); } catch (e) {} };
document.addEventListener("click", (ev) => {
  const el = ev.target.closest("a, button, summary"); if (!el) return;
  const where = { page: location.pathname, section: (el.closest("section[aria-labelledby], header") || {}).id || (el.closest("section") && el.closest("section").getAttribute("aria-labelledby")) || "" };
  if (el.tagName === "A" && /^https?:/.test(el.href) && !el.href.startsWith(location.origin)) {
    const u = new URL(el.href);
    track("outbound_click", { ...where, url: el.href, host: u.hostname, text: (el.textContent || "").trim().slice(0, 60) });
  } else if (el.dataset.copy) track("copy_model_id", { ...where, model_id: el.dataset.copy });
  else if (el.dataset.view) track("view_switch", { ...where, view: el.dataset.view });
  else if (el.dataset.f) track("filter", { ...where, filter: el.dataset.f, value: el.dataset.v || "" });
  else if (el.dataset.k) track("filter", { ...where, filter: el.dataset.k, value: el.dataset.v || "" });
  else if (el.dataset.lad) track("ladder_mode", { ...where, mode: el.dataset.lad });
  else if (el.classList.contains("seeall")) track("see_all", { ...where, to: el.getAttribute("href") });
  else if (el.tagName === "SUMMARY" && el.closest("details.estd")) track("est_open", where);
}, true);
