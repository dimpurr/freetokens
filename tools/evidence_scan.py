#!/usr/bin/env python3
"""Find review candidates, never change the benchmark registry (no AA)."""
# SCAN-PATCH-1208 (FTI-PATROL-1208 §6): items 1-4 of the scanner improvements. Each change block carries a
# comment saying what changed and why, with the patrol entry it answers. CLI stays compatible (args added only).
import csv, datetime as dt, hashlib, io, json, os, re, sys, tempfile, urllib.error, urllib.request, zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = Path.home()/'scratch/DimResearchS/freetokens-watch/evidence-candidates.json'
# SCAN-PATCH-1208 item 4 (FTI-PATROL-1208 §6.8): conditional-GET cache, next to OUT (scratch, never the vault).
# Epoch sends no Last-Modified and its benchmark_data.zip (2.4MB, 90 CSVs) changes about once a week, so a weekly
# rescan used to re-download all of it; an ETag makes the second read a 304. Override with --cache-dir=DIR.
CACHE = OUT.parent/'http-cache'
TODAY = dt.date.today().isoformat()
ETAGS = {}  # url -> ETag seen this run, published in the candidates JSON: the proof a score did not drift (FTI-PATROL-1208 §6.8)
def fetch(url, max_bytes=12_000_000):
    """GET with If-None-Match; a 304 reuses the cached body instead of re-downloading (SCAN-PATCH-1208 item 4).
    Returns (body, etag). An URL that stops sending an ETag has its stored tag dropped, so we never keep
    re-validating against a value the server no longer honours."""
    CACHE.mkdir(parents=True, exist_ok=True)
    key=hashlib.sha1(url.encode()).hexdigest(); body=CACHE/(key+'.body'); tagf=CACHE/(key+'.etag')
    headers={'User-Agent':'freetokens-evidence-scan/1.0'}
    tag=tagf.read_text().strip() if tagf.exists() else ''
    if tag and body.exists(): headers['If-None-Match']=tag  # a tag with no cached body has nothing to reuse
    while True:
        try:
            with urllib.request.urlopen(urllib.request.Request(url,headers=headers),timeout=25) as res:
                data=res.read(max_bytes); new=res.headers.get('ETag') or ''
            break
        except urllib.error.HTTPError as e:
            if e.code==304 and body.exists(): data=body.read_bytes(); new=tag; break
            if e.code==304: headers.pop('If-None-Match',None); tag=''; continue  # 304 with no local copy: re-fetch unconditioned
            raise
    with tempfile.NamedTemporaryFile('wb',dir=CACHE,delete=False) as f: f.write(data); temp=f.name
    os.replace(temp,body)  # atomic: the HF cards are fetched from 6 threads
    if new: tagf.write_text(new)
    else: tagf.unlink(missing_ok=True)
    ETAGS[url]=new
    return data,new
def get(url): return fetch(url)[0]  # old signature, kept so every existing call site reads unchanged
def norm(s): return re.sub(r'[^a-z0-9]','',str(s).lower())
# SCAN-PATCH-1208 item 1 (FTI-PATROL-1208 §6.5). The old line rewrote the source's own `Model version` string
# (re.sub(r'_(?:max|high|medium|low|xhigh|default)$','',model)), so gpt-oss-20b_medium / _low / _high all became
# gpt-oss-20b and the scan published three "mutually contradictory" candidates (patrol #4/#5/#7); and because the
# set held no _none or _minimal, the best row of qwen3.5-397b-a17b (gpqa _none 86.3636 vs the published default
# 85.8586) and the only row of gemma-4-31b-it (gpqa _minimal 75.7576) never matched a model at all.
# Now the suffix is only a LOOKUP key: EFFORT tells which rows are a reasoning tier of the same model, while the
# candidate keeps the source's raw name verbatim (raw_model) plus the tier label (effort), so the ingest side can
# apply the registry's "best of effort settings" rule with the tier in plain sight. The set widens to
# _none/_minimal for the lookup only - that is what makes the previously invisible top tier visible.
EFFORT=re.compile(r'_(?:max|xhigh|high|medium|low|none|minimal|default)$',re.I)
def effort_of(model):
    m=EFFORT.search(model); return m.group(0)[1:].lower() if m else 'default'
def stem_of(model): return EFFORT.sub('',model)  # the name we match against our model list, source string untouched
def merge_tiers(candidates):
    """One candidate per (model, benchmark, source) - SCAN-PATCH-1208 item 2, the registry's best-of-effort rule.
    Rule, as the patrol asked for it in code comment form:
    · several reasoning tiers of the same model+benchmark (gpt-oss-20b_medium/_low/_high on gpqa_diamond) ->
      keep the tier with the HIGHEST score, because every Epoch entry in data/benchmarks.json is scored
      "Best score across scorers, %, best of effort settings". The losing tiers are not silently lost: they are
      published inside the winner's `efforts` map, so the spread that used to look like three contradictions is
      reviewable in one row.
    · the group key includes the url, so a benchmark name measured by two different sources is never merged:
      `gpqa_diamond` is Epoch's Inspect run, OpenRouter's own page, and Vals AI's 198-question re-run - three
      incomparable measurements under one name (FTI-PATROL-1208 §6.1). Dropping one of them silently would be
      the worst kind of error.
    · if any row of a group has no usable score, nothing is chosen: all rows of that group are published and
      marked needs_review=True instead of guessing (never silently lose a candidate)."""
    grouped={}
    for x in candidates: grouped.setdefault((x['model'],x['benchmark'],x['url']),[]).append(x)
    out=[]
    for rows in grouped.values():
        if len(rows)==1: out.append(rows[0]); continue
        if not all(isinstance(x.get('value'),(int,float)) for x in rows):
            for x in rows: x['needs_review']=True
            out+=rows; continue
        best=max(rows,key=lambda x:x['value'])
        best['efforts']={(rows[i].get('raw_model') or ('%s#%d'%(rows[i]['url'],i))): rows[i]['value'] for i in range(len(rows))}
        best['tiers']=len(rows)
        out.append(best)
    return out
# SCAN-PATCH-1208 item 3 (FTI-PATROL-1208 §6.6): the Terminal-Bench leaderboard is the widest coverage gain per
# line of code - the 12-08 patrol found 6 of its 17 uncovered lanes have a same-named official row here, with
# score ± CI, harness, effort and run date. The public board is server-rendered into one HTML <table> on the
# front page: no key, no login, so that is what is wired below. The key/paid half is a stub, never called:
def tbench_version(html):
    """`terminal_bench_4_1` from the page's own version text, so this source cannot collide with the registry's
    existing terminal_bench_2_1 entry (Epoch-style id naming, FTI-PATROL-1208 §6.1)."""
    m=re.search(r'Terminal-Bench\s*(\d+)\.(\d+)',html or '')
    return 'terminal_bench_%s_%s'%(m.group(1),m.group(2)) if m else 'terminal_bench'
def tbench_rows(html):
    """Public leaderboard HTML -> [{rank, model_raw, model_stem, effort, harness, score, ci_pp, run_date}].
    Column order on the 4.1 board: rank | model "( effort )" | harness | `41.2% ± 3.3%` | run date | tokens | cost.
    Rows are kept as the board writes them: harness and effort stay attached, because a `Claude Code max` row is
    not comparable with an Epoch Inspect row and must never be folded into another source's benchmark entry."""
    class Board(HTMLParser):
        def __init__(self): super().__init__(); self.cell=None; self.cells=[]; self.rows=[]; self.tr=False
        def handle_starttag(self,tag,attrs):
            if tag=='tr': self.tr=True; self.cells=[]
            if self.tr and tag=='td': self.cell=[]
        def handle_data(self,data):
            if self.cell is not None: self.cell.append(data.strip())
        def handle_endtag(self,tag):
            if tag=='td' and self.cell is not None: self.cells.append(' '.join(x for x in self.cell if x)); self.cell=None
            if tag=='tr' and self.tr: self.rows.append(self.cells); self.tr=False
    p=Board(); p.feed(html or '')
    rows=[]
    for c in p.rows:
        if len(c)<5 or not c[0].isdigit(): continue
        m=re.match(r'^(\d+(?:\.\d+)?)%\s*(?:±\s*(\d+(?:\.\d+))%)?',c[3])
        if not m: continue
        raw=re.sub(r'\s+',' ',c[1]).strip()
        e=re.search(r'\(\s*(max|xhigh|high|medium|low|none|minimal|default)\s*\)\s*$',raw,flags=re.I)
        rows.append(dict(rank=int(c[0]),model_raw=raw,model_stem=re.sub(r'\s*\([^)]*\)\s*$','',raw).strip(),
                         effort=e.group(1).lower() if e else 'default',harness=re.sub(r'\s+',' ',c[2]).strip(),
                         score=float(m.group(1)),ci_pp=float(m.group(2)) if m.group(2) else None,run_date=c[4].strip()))
    return rows
# ADR-037 near-match, same shape as watch.py's snapshot_hint: a board row named `DeepSeek V4.1 Flash 1017` is most
# likely the in-place 1017 snapshot of the model we track as `DeepSeek V4.1 Flash`. Only a hint: such a row is
# published with needs_review=True and the raw name, and a person decides (snapshot or separate model).
DATED_SUFFIX=re.compile(r'[\s_\-](?:\d{4}|\d{6}|\d{8})$')
TBENCH_URL='https://www.tbench.ai/'
def tbench_candidates(board,names,add):
    """Match board rows against the model list and hand each hit to add() (SCAN-PATCH-1208 item 3). Returns
    (benchmark_id, hits). A row is published only when its name resolves to exactly one tracked model - the same
    one-name rule the Epoch block uses; two models under one name means no candidate at all. Harness, effort, CI
    and run date ride along, because that is what the ingest side has to write into the variant field."""
    bid=tbench_version(board); hits=0
    for r in tbench_rows(board):
        note='Terminal-Bench official board; harness-specific, verify identity and benchmark version'
        hit=names.get(norm(r['model_stem']),set()); review={}
        near=DATED_SUFFIX.sub('',r['model_stem'])
        if len(hit)!=1 and near!=r['model_stem']:
            hit=names.get(norm(near),set())
            if len(hit)==1: review=dict(needs_review=True); note=note+' · dated ID matched by stem: snapshot or separate model? (ADR-037)'
        if len(hit)==1:
            hits+=1
            add(next(iter(hit)),TBENCH_URL,bid,r['score'],'independent',note,raw_model=r['model_raw'],effort=r['effort'],harness=r['harness'],ci_pp=r['ci_pp'],run_date=r['run_date'],board_rank=r['rank'],**review)
    return bid,hits
# TBENCH_RUN_API - the interface stub for the half that needs a key (hosted evaluation runs and the private task
# set: https://www.tbench.ai/run , account + API key; the public page exposes no JSON endpoint - I found none in
# the front-page HTML). Deliberately NOT wired into main(): writing a stub costs nothing, running it would need a
# credential this scanner must not read. To implement later: read the key from an env var named in the brief
# (never argv, never a file in the repo), and score only against a benchmark entry made for that harness.
def tbench_runs(api_key=None):  # pragma: no cover - interface stub only (SCAN-PATCH-1208 item 3)
    raise NotImplementedError('Terminal-Bench hosted runs need an account + API key; not implemented in SCAN-PATCH-1208. Use the public leaderboard read in main() instead.')
def main(argv=None):
    argv=sys.argv[1:] if argv is None else argv
    global CACHE
    for a in argv:
        if a.startswith('--cache-dir='): CACHE=Path(a.split('=',1)[1]).expanduser()  # added flag; old invocations unchanged
    models=json.loads((ROOT/'data/models.json').read_text()); lanes=json.loads((ROOT/'data/lanes.json').read_text()); scores=json.loads((ROOT/'data/ft_scores.json').read_text())['scores']; bench=json.loads((ROOT/'data/benchmarks.json').read_text())
    ids={l['model'] for l in lanes if l['status'] in ('live','listed') and scores[l['model']].get('evidence',0)<3}; selected=[m for m in models if m['id'] in ids]; names={}
    for m in selected:
        for name in (m['name'],m['id']): names.setdefault(norm(re.sub(r'\s*\(stealth\)$','',name,flags=re.I)),set()).add(m['id'])
    candidates=[]; errors=[]
    def add(mid,url,bid,val,kind,extra='',**fields):
        candidates.append(dict(model=mid,url=url,benchmark=bid,value=val,source_kind=kind,fetched=TODAY,detail=extra,**fields))
    # Epoch's own CSVs only; never *_external or files mentioning Artificial Analysis.
    try:
        z=zipfile.ZipFile(io.BytesIO(get('https://epoch.ai/data/benchmark_data.zip')))
        for info in z.infolist():
            if not info.filename.endswith('.csv') or info.file_size>8_000_000 or info.filename.endswith('_external.csv'): continue
            raw=z.read(info).decode('utf-8-sig','replace')
            if 'artificialanalysis' in raw.lower(): continue
            for row in csv.DictReader(io.StringIO(raw)):
                raw_model=row.get('Model version',''); model=stem_of(raw_model)  # item 1: stem for lookup, raw kept below
                hit=names.get(norm(model),set()); value=row.get('Best score (across scorers)') or row.get('mean_score')
                if len(hit)==1 and value:
                    try: add(next(iter(hit)),'https://epoch.ai/benchmarks',Path(info.filename).stem,round(float(value)*100,4),'independent','Epoch raw; verify model and benchmark',raw_model=raw_model,effort=effort_of(raw_model))
                    except ValueError: pass
    except Exception as e: errors.append('Epoch:'+type(e).__name__)
    # HF model cards already explicitly linked to a model: extract numeric rows only as candidates.
    cards={}
    for c in bench['claims']:
        match=re.match(r'https://huggingface\.co/([^/\s]+)/([^/\s?#]+)',c.get('url',''))
        if c['model'] in ids and match and match.group(1) not in ('datasets','spaces'):
            cards.setdefault(f'https://huggingface.co/{match.group(1)}/{match.group(2)}',set()).add(c['model'])
    def card(url):
        text=get(url+'/raw/main/README.md').decode('utf-8','replace'); rows=[]
        for line in text.splitlines():
            if '|' not in line or not re.search(r'(?i)gpqa|humanity.s last exam|terminal.bench|swe.bench|livecodebench',line): continue
            cells=[x.strip(' *`') for x in line.strip().strip('|').split('|')];
            if len(cells)>1:
                m=re.search(r'(?<![\d.])(\d+(?:\.\d+)?)\s*%?',cells[1])
                if m: rows.append((cells[0],float(m.group(1))))
        return rows
    with ThreadPoolExecutor(max_workers=6) as pool:
        fs={pool.submit(card,u):u for u in cards}
        for f in as_completed(fs):
            u=fs[f]
            try:
                for b,v in f.result():
                    for mid in cards[u]: add(mid,u,b,v,'vendor','card table candidate; verify column and variant')
            except Exception as e: errors.append('HF:'+type(e).__name__)
    # OpenRouter GPQA HTML: only exact free model IDs, one public row per model.
    class Table(HTMLParser):
        def __init__(self): super().__init__(); self.inrow=False; self.href=[]; self.text=[]; self.rows=[]
        def handle_starttag(self,tag,attrs):
            if tag=='tr': self.inrow=True; self.href=[]; self.text=[]
            if self.inrow and tag=='a': self.href += [dict(attrs).get('href','')]
        def handle_data(self,data):
            if self.inrow: self.text.append(data.strip())
        def handle_endtag(self,tag):
            if tag=='tr' and self.inrow: self.rows.append((self.href,' '.join(x for x in self.text if x))); self.inrow=False
    try:
        parser=Table();parser.feed(get('https://openrouter.ai/benchmarks/gpqa-diamond').decode('utf-8','replace'))
        modelids={l['model_id'].removesuffix(':free').lower():l['model'] for l in lanes if l['model'] in ids and l.get('model_id')}
        for hrefs,text in parser.rows:
            vals=re.findall(r'(?<!\d)(\d{1,3}(?:\.\d+)?)\s*%',text)
            if not vals: continue
            for href in hrefs:
                mid=modelids.get(href.strip('/').lower())
                if mid: add(mid,'https://openrouter.ai/benchmarks/gpqa-diamond','gpqa_diamond',float(vals[0]),'independent','OpenRouter default route; verify match and run date')
    except Exception as e: errors.append('OpenRouter:'+type(e).__name__)
    # Terminal-Bench public board, no key and no login (item 3); matching and flags live in tbench_candidates().
    try:
        tbench_candidates(get(TBENCH_URL).decode('utf-8','replace'),names,add)
    except Exception as e: errors.append('TBench:'+type(e).__name__)
    merged=merge_tiers(candidates)  # item 2: one best-of-effort row per model+benchmark+source
    unique={(x['model'],x['url'],x['benchmark'],x['value']):x for x in merged}; data={'generated':TODAY,'models_checked':len(selected),'candidates':list(unique.values()),'errors':errors,'source_etags':dict(ETAGS),'note':'Unverified candidates; never automatically ingest. Epoch AI data CC BY 4.0.'}
    OUT.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.NamedTemporaryFile('w',dir=OUT.parent,delete=False,encoding='utf-8') as f: json.dump(data,f,ensure_ascii=False,indent=2);f.write('\n'); temp=f.name
    os.replace(temp,OUT)
    print(f"FTI evidence: {len(selected)} models, {len(unique)} candidates, {len(errors)} source errors; review {OUT}")
    return 1 if len(errors)>0 and not unique else 0
if __name__=='__main__': sys.exit(main())
