"""Profile-led discovery. Search titles/skills publicly; keep profile and matching local."""
import argparse, datetime as dt, json, os, re
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen
from career import ROOT, OUT, DATA, duplicate, in_scope, load_rules, norm, read_json, save

# Role vocabulary, not a company list. Each cluster needs specific evidence, not generic Python.
TRACKS = (
    ("model-validation", "Risk and markets", ("model validation", "credit risk modeling", "model verification"),
     ("model validat", "model verific", "calibrat", "held out", "false positives", "out of sample")),
    ("credit-risk", "Risk and markets", ("credit risk analyst", "counterparty risk analyst", "structured finance analyst"),
     ("credit risk", "stress test", "financial risk", "cash flow model", "structured finance", "loan portfolio", "basis risk")),
    ("catastrophe-risk", "Insurance risk", ("catastrophe risk analyst", "insurance linked securities analyst", "reinsurance analytics"),
     ("catastrophe", "weather", "reinsurance", "actuarial", "insurance linked securities", "reserving")),
    ("ai-evaluation", "Applied AI", ("agentic AI model evaluation", "AI evaluation analyst", "applied AI analyst"),
     ("agentic", "reranking", "agent retrieval", "genai", "model evaluation", "retrieval evaluation")),
)
NO_SPONSOR = re.compile(r"\b(?:indefinite|unrestricted|permanent)\s+(?:right|authorization|work authorization)\s+to\s+work|\b(?:no|without|not require)\s+(?:(?:current|future|employment|visa|immigration)\s+)*sponsorship\b|\b(?:will not|cannot|does not)\s+(?:(?:offer|provide)\s+)?sponsor", re.I)
CLOSED = re.compile(r"no longer (?:accepting|posted|available)|position (?:has been filled|is closed)", re.I)
YEARS = re.compile(r"\b(?:(?:at least|minimum(?: of)?)\s+)?(\d{1,2})(?:\s*[-–—]\s*\d{1,2}|\+)?\s+years?\s+(?:of\s+)?(?:(?:relevant|overall|professional|related|full.time|work)\s+)*experience\b", re.I)
GENERIC = re.compile(r"\b(?:software engineer|quantitative trader|quant trader)\b", re.I)

@lru_cache(maxsize=512)
def signal_pattern(phrase):
    # These legacy vocabulary entries intentionally include word stems.
    stems = {"model validat", "model verific", "calibrat", "stress test", "cash flow model"}
    suffix = r"\w*" if phrase in stems else r"(?:s|es)?"
    if phrase.endswith("engineer"):
        suffix = r"(?:s|ing)?"
    elif phrase in {"react", "sql", "aws", "dsp"}:
        suffix = ""
    return re.compile(r"\b" + re.escape(norm(phrase)) + suffix + r"\b")

def signals(value, phrases):
    value = norm(value)
    return [p for p in phrases if signal_pattern(p).search(value)]

def plan(profile, jd=""):
    items = []
    tracks = TRACKS
    if "search_tracks" in profile:
        tracks = []
        for row in profile["search_tracks"]:
            aliases, phrases = tuple(row["queries"]), tuple(row["signals"])
            if not aliases or not phrases or any(not isinstance(s,str) or not re.fullmatch(r"[A-Za-z0-9 -]{2,70}",s) for s in (*aliases,*phrases)):
                raise ValueError("Track queries/signals must be short public English role or skill terms.")
            tracks.append((row["id"],row["lane"],aliases[:3],phrases))
    for key, lane, aliases, phrases in tracks:
        evidence = [i for i, v in profile.get("evidence", {}).items() if signals(v, phrases)]
        jd_hits = signals(jd, (*aliases, *phrases))
        if evidence or jd_hits:
            items.append(dict(key=key, lane=lane, aliases=aliases, phrases=phrases, evidence=evidence, jd_hits=jd_hits))
    return sorted(items, key=lambda x: (len(x["jd_hits"]), len(x["evidence"])), reverse=True)

def query_strings(items, limit=10):
    # Only curated public role terms leave the computer; no resume, sample JD, PII or history.
    suffix = ' jobs ("analyst" OR "associate" OR "early careers") United States'
    return ['"' + x["aliases"][i] + '"' + suffix for i in range(3) for x in items if i < len(x["aliases"])][:limit]

def brave(queries, key):
    found = {}
    for query in queries:
        url = "https://api.search.brave.com/res/v1/web/search?" + urlencode(dict(q=query, count=10, country="US"))
        req = Request(url, headers={"X-Subscription-Token":key,"Accept":"application/json"})
        with urlopen(req, timeout=15) as r:
            body = json.load(r)
        for result in body.get("web", {}).get("results", []):
            link = result.get("url","")
            loc = urlsplit(link)
            if loc.scheme == "https" and loc.hostname and not loc.username and not loc.password:
                found.setdefault(loc._replace(query="",fragment="").geturl(), dict(url=link,title=result.get("title",""),query=query))
    return list(found.values())

def rank(jobs, items, history, rules, today=None):
    today = today or dt.date.today()
    output = []
    for job in jobs:
        if not all(job.get(k) for k in ("title","company","id","url","description")):
            continue
        url = urlsplit(job["url"])
        if url.scheme != "https" or not url.hostname or url.username or url.password:
            continue
        text, title = job["description"], job["title"]
        if (job.get("official_open") is not True or CLOSED.search(text) or NO_SPONSOR.search(text)
            or not in_scope(title,job.get("location",""),rules) or (rules.get("hide_generic_tech",True) and GENERIC.search(title))
            or duplicate(job,history) or any(norm(j["company"]) == norm(job["company"]) and str(j.get("id","")) == str(job["id"]) for j in history)):
            continue
        try:
            age = (today - dt.date.fromisoformat(job.get("verified_date",""))).days
            if not 0 <= age <= 3 or (job.get("closes") and dt.date.fromisoformat(job["closes"]) < today):
                continue
        except ValueError:
            continue
        best = None
        for item in items:
            keywords = signals(title + " " + text, (*item["aliases"], *item["phrases"]))
            overlap = len(set(keywords) & set(item["jd_hits"]))
            if not keywords:
                continue
            score = min(len(keywords),6)*2 + min(len(item["evidence"]),3) + overlap*2
            if best is None or score > best[0]:
                best = (score,item,keywords)
        if not best or best[0] < 5:
            continue
        score,item,keywords = best
        minimum = max((int(m.group(1)) for m in YEARS.finditer(text)), default=0)
        if minimum >= 3:
            continue
        rank_flags = ["Verify start date and sponsorship with employer."]
        if minimum >= 1:
            rank_flags.append(f"Verify the stated {minimum}+ years of relevant experience; do not count research as employment.")
        output.append(dict(job,lane=item["lane"],match_evidence_ids=item["evidence"],jd_matches=keywords,
                           search_score=score-(4 if minimum else 0),watch_only=bool(minimum),flags=rank_flags))
    unique = {}
    for job in sorted(output,key=lambda j:(j["watch_only"],-j["search_score"],j["title"])):
        unique.setdefault((norm(job["company"]),str(job["id"])),job)
    return list(unique.values())[:3]

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--profile",type=Path,default=DATA/"profile.json")
    p.add_argument("--rules",type=Path,help="Optional local screening rules, e.g. a different country's locations.")
    p.add_argument("--target-jd",type=Path,help="Optional local example JD; never uploaded.")
    p.add_argument("--verified",type=Path,help="Local JSON of officially checked job records.")
    p.add_argument("--live-search",action="store_true",help="Search public pages; hits remain unverified leads.")
    p.add_argument("--from-my-resume",action="store_true",help="Use confirmed evidence from the local My Resume panel.")
    p.add_argument("--save",action="store_true",help="Write out/profile_discovery.json for local review.")
    args = p.parse_args()
    profile = read_json(args.profile,{})
    if args.from_my_resume:
        import resume_library
        row = resume_library.stored()
        if not row.get("confirmed_text"):
            p.error("Confirm the imported resume evidence in the My Resume panel first.")
        profile["evidence"] = {f"Resume-{i}":v.strip() for i,v in enumerate(row["confirmed_text"].splitlines(),1) if v.strip()}
    jd = args.target_jd.read_text(encoding="utf-8-sig")[:24000] if args.target_jd else ""
    items = plan(profile,jd)
    queries = query_strings(items)
    queue = rank(read_json(args.verified,[]) if args.verified else [],items,read_json(DATA/"submitted.json",[]),read_json(args.rules,{}) if args.rules else load_rules())
    key = os.environ.get("BRAVE_SEARCH_API_KEY","")
    if args.live_search and not key:
        p.error("BRAVE_SEARCH_API_KEY not set; preview without --live-search.")
    leads = brave(queries,key) if args.live_search else []
    result = dict(queries=queries, tracks=[dict(track=i["key"],evidence=i["evidence"],target_jd_matches=i["jd_hits"]) for i in items],
                  verified_shortlist=queue, unverified_search_leads=leads)
    if args.save:
        save(OUT/"profile_discovery.json",result)
    print(json.dumps(result,ensure_ascii=True,indent=2))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
