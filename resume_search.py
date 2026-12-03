"""Find candidates from uploaded resume evidence, never submit applications."""
import argparse
from collections import Counter
import concurrent.futures as cf
import datetime as dt
import hashlib
import json
import os
import re
from urllib.parse import urlsplit, urlunsplit
from urllib.request import Request, urlopen

import career
import profile_discovery as profile
import resume_library
import workday_public as workday

# A reusable role and skill vocabulary, not an employer roster. Only these public
# strings can reach search. Resume lines, filenames and user information stay here.
EXTRA = (
    ("actuarial", "Insurance risk", ("actuarial analyst", "reserving analyst"), ("actuarial", "reserving", "ibnr", "loss ratio", "earned premium")),
    ("analytics", "Other", ("data analyst", "business intelligence analyst"), ("data analytics", "dashboard", "power bi", "tableau", "data visualization")),
    ("data-engineering", "Other", ("data engineer", "analytics engineer"), ("etl", "data pipeline", "data warehouse", "lakehouse", "data engineering")),
    ("software", "Other", ("software developer", "application developer"), ("software development", "backend", "front end", "frontend", "react", "typescript", "rest api")),
    ("product", "Other", ("product analyst", "product operations analyst"), ("product analytics", "user research", "product strategy", "product operations", "product management")),
    ("accounting", "Other", ("financial analyst", "accounting analyst"), ("accounting", "financial reporting", "financial statement", "financial modeling", "budgeting")),
    ("marketing", "Other", ("marketing analyst", "growth analyst"), ("marketing analytics", "marketing campaign", "search engine optimization", "customer acquisition", "conversion rate")),
    ("security", "Other", ("security analyst", "information security analyst"), ("information security", "security operations", "identity management", "security monitoring")),
    ("design", "Other", ("ux designer", "product designer"), ("figma", "wireframe", "usability testing", "design system", "interaction design")),
    ("people", "Other", ("human resources coordinator", "people operations analyst"), ("human resources", "employee onboarding", "talent acquisition", "payroll", "workforce planning")),
    ("lab", "Other", ("research technician", "laboratory technician"), ("laboratory", "microscopy", "flow cytometry", "sample preparation", "chromatography")),
    ("clinical", "Other", ("clinical research coordinator", "clinical data coordinator"), ("clinical trials", "patient recruitment", "study protocol", "clinical data management")),
    ("education", "Other", ("instructional designer", "learning and development specialist"), ("instructional design", "curriculum development", "learning management", "course design")),
    ("structured-finance", "Risk and markets", ("structured finance analyst", "securitization analyst"), ("structured finance", "securitization", "cash flow modeling", "asset backed securities")),
    ("operations", "Other", ("operations analyst", "supply chain analyst"), ("operations management", "supply chain", "logistics", "inventory management", "procurement")),
)
SKILLS = ("python", "sql", "excel", "tableau", "power bi", "javascript", "typescript", "react", "snowflake", "dbt", "spark", "aws", "azure", "xgboost", "r programming", "financial modeling", "stress testing", "cash flow", "data pipelines", "data visualization", "statistical modeling")
ATS = {
    "boards.greenhouse.io":"greenhouse", "job-boards.greenhouse.io":"greenhouse",
    "boards.eu.greenhouse.io":"greenhouse-eu", "job-boards.eu.greenhouse.io":"greenhouse-eu",
    "jobs.ashbyhq.com":"ashby", "jobs.lever.co":"lever", "jobs.eu.lever.co":"lever-eu",
}
BOARD_HOST = {
    "greenhouse":"https://boards-api.greenhouse.io/v1/boards/",
    "greenhouse-eu":"https://boards-api.eu.greenhouse.io/v1/boards/",
    "ashby":"https://api.ashbyhq.com/posting-api/job-board/",
    "lever":"https://api.lever.co/v0/postings/",
    "lever-eu":"https://api.eu.lever.co/v0/postings/",
}
JOB_ID = re.compile(r"[A-Za-z0-9_-]{1,90}\Z")
US = re.compile(r"\b(?:united states|usa|us|u\.s\.|new york|san francisco|boston|chicago|seattle|atlanta|denver|austin|houston|washington|durham|raleigh|dallas|phoenix|philadelphia|los angeles|san diego|pittsburgh|miami)\b|,\s*(?:AL|AK|AZ|AR|CA|CO|CT|DE|FL|GA|HI|ID|IL|IN|IA|KS|KY|LA|ME|MD|MA|MI|MN|MS|MO|MT|NE|NV|NH|NJ|NM|NY|NC|ND|OH|OK|OR|PA|RI|SC|SD|TN|TX|UT|VT|VA|WA|WV|WI|WY|DC)\b", re.I)

def evidence(row):
    return row.get("confirmed_text") or row.get("text") or ""

def revision(row):
    return hashlib.sha256((str(row.get("imported",""))+"\n"+evidence(row)).encode()).hexdigest()

def selection(value, words):
    s = " "+career.norm(value)+" "
    return [w for w in words if " "+career.norm(w)+" " in s]

def tracks(value):
    lines = {str(i): l.strip() for i,l in enumerate(value.splitlines(),1) if l.strip()}
    found=[]
    for key,lane,aliases,phrases in (*profile.TRACKS,*EXTRA):
        if key=="credit-risk": phrases=tuple(p for p in phrases if p!="basis risk")
        by_line={i:profile.signals(v,phrases) for i,v in lines.items()}
        terms=list(dict.fromkeys(p for ps in by_line.values() for p in ps))
        if terms:
            found.append(dict(key=key,lane=lane,aliases=aliases,phrases=phrases,
                evidence=[i for i,ps in by_line.items() if ps],public_terms=terms,jd_hits=[]))
    if not any(t["key"]=="structured-finance" for t in found):
        financial=selection(value,("financial risk","reserving","earned premiums","credit risk","financial modeling","capital markets"))
        tools=selection(value,("python","sql","excel","statistical modeling"))
        if financial and len(tools)>=2:
            key,lane,aliases,phrases=next(t for t in EXTRA if t[0]=="structured-finance")
            terms=financial+tools
            found.append(dict(key=key,lane=lane,aliases=aliases,phrases=phrases,
                evidence=[i for i,v in lines.items() if selection(v,terms)],public_terms=terms,
                adjacent=True,jd_hits=[]))
    return sorted(found,key=lambda t:(bool(t.get("adjacent")),-len(t["public_terms"]),-len(t["evidence"])))

def make_queries(items, value):
    # Interleave role families; add one explicitly detected transferable skill only
    # on the second pass. Never interpolate resume/JD free text.
    skills = selection(value, SKILLS)
    rows = []
    subset=items[:6]
    adjacent=next((t for t in items if t.get("adjacent")),None)
    if adjacent and adjacent not in subset: subset=[*subset[:5],adjacent]
    for i in (0,1):
        for item in subset:
            aliases=item["aliases"]
            if len(aliases)<=i: continue
            role=aliases[i]
            q=f"{role} jobs entry level associate early career United States"
            if i and item.get("public_terms"): q+=" "+item["public_terms"][0]
            rows.append((item["key"],q))
    if not rows and len(skills)>=2:
        rows.append(("skills", f'"data analyst" jobs careers United States {skills[0]} {skills[1]}'))
    specialized=[(t["key"],t["aliases"][0]+" jobs United States site:myworkdayjobs.com")
                 for t in ([adjacent] if adjacent else [])+subset[:2]]
    return (specialized+rows)[:10]

def public_json(url, payload=None, key=""):
    headers = {"Accept":"application/json","User-Agent":"CareerOps/1.0 public job discovery"}
    if payload is not None:
        headers.update({"Authorization":"Bearer "+key,"Content-Type":"application/json"})
    req = Request(url,data=json.dumps(payload).encode() if payload is not None else None,headers=headers)
    with urlopen(req,timeout=9) as response:
        return json.loads(response.read(12_000_000))

def identity(link):
    if not isinstance(link,str) or len(link)>2000: return None
    try:
        u=urlsplit(link)
        if u.scheme!="https": return None
        w=workday.parse_url(link)
        if w: return ("workday",w[0],workday.canonical(w))
        if u.netloc.lower() not in ATS: return None
    except ValueError:
        return None
    pts=u.path.strip("/").split("/")
    if len(pts)==3 and pts[1]=="jobs": pts=[pts[0],pts[2]]
    if len(pts)!=2 or not all(JOB_ID.fullmatch(p) for p in pts): return None
    atlas=ATS[u.netloc.lower()]
    if atlas.startswith("greenhouse") and not pts[1].isdigit(): return None
    if atlas in ("ashby","lever","lever-eu") and not re.fullmatch(r"[0-9a-fA-F-]{36}",pts[1]): return None
    return atlas,pts[0].lower(),pts[1].lower()

def search(q,key):
    domains=["myworkdayjobs.com"] if "site:myworkdayjobs.com" in q else [*ATS,"myworkdayjobs.com"]
    response = public_json("https://api.tavily.com/search",
        dict(query=q,search_depth="basic",max_results=12,include_answer=False,
             include_raw_content=False,auto_parameters=False,include_domains=domains), key)
    if not isinstance(response.get("results"),list):
        raise ValueError("Search reply missing results")
    return [identity(r.get("url")) for r in response["results"] if isinstance(r,dict)]

def board(atlas,token):
    base=BOARD_HOST[atlas]+token
    if atlas.startswith("greenhouse"):
        response=public_json(base+"/jobs?content=true")
        name=public_json(base).get("name") or token
        return name,response["jobs"]
    if atlas=="ashby":
        response=public_json(base)
        return token,response["jobs"]
    return token,public_json(base+"?mode=json")

def job_from(atlas,token,name,j,rejections=None):
    def reject(reason):
        if rejections is not None: rejections[reason]+=1
        return None
    ash=atlas=="ashby"
    gh=atlas.startswith("greenhouse")
    if gh:
        url=j.get("absolute_url")
        id_=str(j.get("id",""))
        title=j.get("title")
        loc=(j.get("location") or {}).get("name") or ""
        desc=career.clean(j.get("content"))
        published=j.get("updated_at") or ""
    elif ash:
        if j.get("isListed") is False or j.get("employmentType") not in ("FullTime",None): return reject("inactive_or_not_fulltime")
        url=j.get("jobUrl")
        title=j.get("title")
        loc=j.get("location") or ""
        desc=j.get("descriptionPlain") or career.clean(j.get("descriptionHtml"))
        published=j.get("publishedAt") or ""
        id_=(identity(url) or ("","",""))[2]
    else:
        category=j.get("categories") or {}
        commitment=(category.get("commitment") or "").lower()
        if commitment and not re.search(r"full.time",commitment): return reject("inactive_or_not_fulltime")
        url=j.get("hostedUrl")
        id_=str(j.get("id",""))
        title=j.get("text")
        loc=", ".join(category.get("allLocations") or [category.get("location") or ""])
        desc=" ".join([j.get("descriptionPlain") or career.clean(j.get("description")),
                       *(career.clean(x.get("content")) for x in j.get("lists",[])),
                       j.get("additionalPlain") or ""])
        published=""
    if not isinstance(title,str) or not title or not desc: return reject("missing_jd")
    if profile.CLOSED.search(desc): return reject("inactive_or_not_fulltime")
    if not US.search(loc): return reject("location")
    if HARD_ELIGIBILITY.search(desc): return reject("clearance_or_citizenship")
    # The official API may return an employer's custom canonical HTTPS URL.
    try: u=urlsplit(url or "")
    except ValueError: return None
    if u.scheme!="https" or not u.hostname or u.username or u.password or not id_: return None
    return dict(id=id_,company=name,title=title,location=loc,description=desc[:18000],
                url=urlunsplit(u._replace(fragment="")),published=published,source="resume-discovery",
                ats=atlas, board_token=token)

HARD_ELIGIBILITY = re.compile(r"\bactive\s+(?:(?:TS/SCI|top secret|secret|security)\s+)+(?:security\s+)?clearance\b|\b(?:must be|requires?|only)\s+(?:a\s+)?(?:U\.?\s*S\.?|United States)\s+citizen(?:ship)?\b|\b(?:U\.?\s*S\.?|United States)\s+citizenship\s+(?:is\s+)?required\b", re.I)

def match_details(job,value):
    if not value.strip() or not job.get("description"): return None
    d=job["title"]+" "+job["description"]
    vocab=tuple(dict.fromkeys({"data pipelines":"data pipeline"}.get(p,p.rstrip()) for p in (*SKILLS,*(p for t in (*profile.TRACKS,*EXTRA) for p in t[3]))))
    jd=[p for p in vocab if profile.signals(d,(p,))]
    hits=[p for p in jd if profile.signals(value,(p,))]
    gaps=[p for p in jd if p not in hits]
    return dict(hits=hits,gaps=gaps,total=len(jd),overlap=len(hits),eligibility=(
        "clearance_or_citizenship" if HARD_ELIGIBILITY.search(d) else
        "sponsorship" if profile.NO_SPONSOR.search(d) else
        "experience" if max((int(x.group(1)) for x in profile.YEARS.finditer(d)),default=0)>=3 else ""))

def matched(job, items, value, rules, history, rejections=None):
    def reject(reason):
        if rejections is not None: rejections[reason]+=1
        return None
    title,d=job["title"],job["description"]
    if career.duplicate(job,history): return reject("already_applied")
    if (not career.in_scope(title,job["location"],rules) or
        (rules.get("hide_generic_tech",True) and profile.GENERIC.search(title))):
        return reject("title_or_scope")
    if rules.get("hide_possible_no_sponsorship",True) and profile.NO_SPONSOR.search(d):
        return reject("sponsorship")
    if max((int(x.group(1)) for x in profile.YEARS.finditer(d)),default=0)>=3:
        return reject("experience")
    overlap = selection(d, selection(value,SKILLS))
    options=[]
    for item in items:
        in_title=profile.signals(title,(*item["aliases"],*item["phrases"]))
        in_jd=profile.signals(d,item["phrases"])
        if in_title or (len(in_jd)>=2 and overlap and re.search(r"\b(?:analyst|associate|specialist|engineer|developer)\b",title,re.I)):
            options.append((len(in_title)*4+len(in_jd)*2+len(overlap),item["lane"],in_title or in_jd))
    if not options and not items and len(overlap)>=2 and "data analyst" in career.norm(title):
        options=[(len(overlap)+3,"Other",["data analyst"])]
    if not options: return reject("weak_match")
    score,lane,signals=max(options,key=lambda o:o[0])
    return dict(job,lane=lane,matched=", ".join((signals+overlap)[:5]),flags=career.flags(job),score=score)

def read_state():
    return career.read_json(career.OUT/"resume_discovery.json",{})

def run(row, key=None, finder=search, loader=board, workday_loader=workday.read):
    value=evidence(row)
    rev=revision(row)
    previous=read_state()
    same=previous.get("revision")==rev
    last=previous.get("last_success","") if same else ""
    items=tracks(value)
    plan=make_queries(items,value)
    key=key if key is not None else os.getenv("TAVILY_API_KEY","")
    status=dict(revision=rev,time=dt.datetime.now().astimezone().isoformat(timespec="seconds"),
                last_success=last,status="ready",queries=len(plan),added=0,new_companies=0,
                roles=[x["aliases"][0] for x in items[:8]],jobs=previous.get("jobs",[]) if same else [])
    def finish(code):
        status["status"]=code
        # Another upload/confirmation may have replaced this evidence while network I/O ran.
        if rev!=revision(resume_library.stored()):
            return {"status":"resume_changed","added":0}
        career.save(career.OUT/"resume_discovery.json",status)
        return {k:v for k,v in status.items() if k not in ("jobs","revision")}
    if not value.strip(): return finish("no_text")
    if not plan: return finish("no_signals")
    if not key: return finish("missing_key")

    leads={}
    failures=0
    with cf.ThreadPoolExecutor(max_workers=4) as pool:
        for q,future in [(q,pool.submit(finder,q,key)) for _,q in plan]:
            try: links=future.result()
            except (OSError,ValueError,TypeError,KeyError):
                failures+=1
                continue
            for link in links:
                if link: leads.setdefault(link,q)
    # Verify only IDs surfaced in this search and request only known public ATS endpoints.
    pairs=list(dict.fromkeys((x[0],x[1]) for x in leads if x[0]!="workday"))[:24]
    wd=[]; wd_hosts=set()
    for lead in leads:
        if lead[0]!="workday" or lead[1] in wd_hosts or len(wd)>=10: continue
        wd.append(lead); wd_hosts.add(lead[1])
    verified={}; rejected=Counter(); present=set()
    with cf.ThreadPoolExecutor(max_workers=6) as pool:
        for (atlas,token),future in [(b,pool.submit(loader,*b)) for b in pairs]:
            try: name,rows=future.result()
            except (OSError,ValueError,TypeError,KeyError):
                failures+=1
                continue
            for j in rows:
                raw_id=str(j.get("id") or (identity(j.get("jobUrl")) or ("","",""))[2]).lower()
                lead=(atlas,token,raw_id)
                if lead not in leads or lead in present: continue
                present.add(lead)
                record=job_from(atlas,token,name,j,rejected)
                if record:
                    verified[lead]=dict(record,discovered_by=leads[lead],verified_at=status["time"])
    wd_verified=0; wd_unavailable=0; pending=[]
    def pending_url(lead,reason):
        if len(pending)>=8: return
        parsed=workday.parse_url(lead[2])
        if not parsed: return
        name=parsed[0].split(".",1)[0]
        title=parsed[1][-1].rsplit("_",1)[0].replace("-"," ")
        pending.append(dict(company=name,title=title,url=lead[2],reason=reason))
    with cf.ThreadPoolExecutor(max_workers=3) as pool:
        for lead, future in [(x,pool.submit(workday_loader,workday.parse_url(x[2]))) for x in wd]:
            try: record=future.result()
            except (OSError,ValueError,TypeError,KeyError):
                failures+=1; wd_unavailable+=1; pending_url(lead,"unreachable"); continue
            if not record:
                wd_unavailable+=1; pending_url(lead,"unverified"); continue
            wd_verified+=1;present.add(lead)
            if not US.search(record["location"]):
                rejected["location"]+=1
            elif HARD_ELIGIBILITY.search(record["description"]):
                rejected["clearance_or_citizenship"]+=1
            elif "PART_TIME" in record.get("employment",""):
                rejected["inactive_or_not_fulltime"]+=1
            else:
                verified[lead]=dict(record,discovered_by=leads[lead],verified_at=status["time"])
    status["workday_pending"]=pending
    status["diagnostics"]=dict(leads=len(leads),checked=len(present),failures=failures,rejected=dict(rejected),
        workday_leads=sum(x[0]=="workday" for x in leads),workday_checked=wd_verified,workday_unavailable=wd_unavailable)
    if failures and failures>=len(plan)+len(pairs)+len(wd):
        return finish("provider_error")

    history=career.read_json(career.DATA/"submitted.json",[])
    rules=career.load_rules()
    rows=[m for j in verified.values() if (m:=matched(j,items,value,rules,history,rejected))]
    rows.sort(key=lambda j:(-j["score"],j["company"],j["title"]))
    keys=set()
    links=set()
    output=[]
    for j in rows:
        k=career.job_key(j)
        link=urlsplit(j["url"])._replace(query="",fragment="").geturl()
        if k in keys or link in links: continue
        keys.add(k);links.add(link);output.append(j)
    output=output[:20]
    status["diagnostics"].update(qualified=len(output),rejected=dict(rejected))
    baseline,_=career.dashboard_jobs()
    existing={career.job_key(j) for j in [*status["jobs"],*baseline]}
    existing_urls={urlsplit(j["url"])._replace(query="",fragment="").geturl().rstrip("/") for j in baseline}
    def is_new(j):
        u=urlsplit(j["url"])._replace(query="",fragment="").geturl().rstrip("/")
        return career.job_key(j) not in existing and u not in existing_urls
    status["diagnostics"]["already_in_queue"]=sum(not is_new(j) for j in output)
    already={career.norm(b["company"]) for b in career.read_json(career.ROOT/"boards.json",[])}
    known={(b["ats"],b["token"].lower()) for b in career.read_json(career.ROOT/"boards.json",[])}
    status.update(jobs=output,added=sum(is_new(j) for j in output),
                  new_companies=len({career.norm(j["company"]) for j in output
                       if career.norm(j["company"]) not in already and (j["ats"],j["board_token"]) not in known}))
    if not failures and not wd_unavailable:
        status["last_success"]=status["time"]
    return finish("partial" if failures or wd_unavailable else "ready")

def dashboard():
    result=read_state()
    row=resume_library.stored()
    if not row or result.get("revision")!=revision(row):
        return [],{"status":"not_run"}
    result=dict(result)
    jobs=result.pop("jobs",[])
    result.pop("revision",None)
    return jobs,result

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.parse_args()
    print(json.dumps(run(resume_library.stored()),ensure_ascii=True))
