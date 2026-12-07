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
import job_preferences as prefs
import profile_discovery as profile
import public_postings
import resume_evidence
import resume_library
import workday_public as workday

# A reusable role and skill vocabulary, not an employer roster. Only these public
# strings can reach search. Resume lines, filenames and user information stay here.
EXTRA = (
    ("actuarial", "Insurance risk", ("actuarial analyst", "reserving analyst"), ("actuarial", "reserving", "ibnr", "loss ratio", "earned premium")),
    ("analytics", "Other", ("data analyst", "business intelligence analyst"), ("data analytics", "dashboard", "power bi", "tableau", "data visualization", "cohort analysis", "cohort retention", "retention by cohort")),
    ("data-engineering", "Other", ("data engineer", "analytics engineer"), ("etl", "data pipeline", "data warehouse", "lakehouse", "data engineering")),
    ("software", "Other", ("software engineer", "software developer", "software development engineer", "SDE", "software engineer I", "application developer"), ("software engineer", "software developer", "application developer", "software development", "backend", "front end", "frontend", "react", "typescript", "rest api")),
    ("backend", "Other", ("backend engineer", "backend software engineer", "back-end developer"), ("backend", "back end", "server side", "rest api", "microservices")),
    ("frontend", "Other", ("frontend engineer", "front-end developer", "frontend software engineer", "front-end engineer"), ("frontend", "front end", "react", "web components")),
    ("audio-software", "Other", ("audio software engineer", "audio DSP engineer", "audio software developer"), ("audio filter", "audio processing", "audio software", "audio dsp", "audio plugin")),
    ("signal-processing", "Other", ("signal processing engineer", "DSP engineer", "digital signal processing engineer"), ("signal processing", "dsp latency", "dsp algorithm", "digital filter", "fir filter", "iir filter")),
    ("database", "Other", ("database developer", "database engineer", "SQL developer"), ("postgresql", "sql server", "database design", "database development", "stored procedures", "query optimization")),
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

def evidence(row):
    return row.get("confirmed_text") or row.get("text") or ""

def direction_evidence(row):
    selected = set(row.get("focus_lines", []))
    text = evidence(row)
    if not selected: return text
    return "\n".join(line if n in selected else "" for n,line in enumerate(text.splitlines(),1))

def workbench_plan():
    return career.read_json(career.DATA/"workbench_plan.json", {"stage":"","title":""})

def revision(row):
    payload = [row.get("imported",""), evidence(row), row.get("focus_lines",[]),
               career.search_preferences(), workbench_plan()["title"]]
    return hashlib.sha256(json.dumps(payload,sort_keys=True).encode()).hexdigest()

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
    context = prefs.query_context(career.search_preferences())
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
            q=f"{role} jobs {context}".strip()
            if i and item.get("public_terms"): q+=" "+item["public_terms"][0]
            rows.append((item["key"],q))
    if not rows and len(skills)>=2:
        rows.append(("skills", f'"data analyst" jobs careers {context} {skills[0]} {skills[1]}'))
    if not rows:
        return []
    # Keep one broad query per role. Use spare slots for separate sources so a
    # large platform cannot occupy all twelve results of every query.
    primary = rows[:max(1, len(subset))]
    specialized = []
    for index, domain in enumerate(("myworkdayjobs.com", *public_postings.DOMAINS)):
        key, query = primary[index % len(primary)]
        specialized.append((key, f"{query} site:{domain}"))
    return (primary + specialized + rows[len(primary):])[:10]

def direction_choices(value):
    found = tracks(value)
    known = {t["key"] for t in found}
    for key, lane, aliases, phrases in (*profile.TRACKS, *EXTRA):
        if key not in known:
            found.append(dict(key=key, lane=lane, aliases=aliases, phrases=phrases,
                              evidence=[], public_terms=[], jd_hits=[]))
    title=workbench_plan()["title"]
    if title:
        found.append(dict(key="my-target",lane="Other",aliases=(title,),phrases=(title,),
                          evidence=[],public_terms=[],jd_hits=[]))
    return found

def direction_queries(item, preferences=None):
    context = prefs.query_context(career.search_preferences() if preferences is None else preferences)
    titles = list(item["aliases"])
    if item["key"] in ("backend", "database"):
        titles.append("software engineer " + item["key"])
    queries = [(title + " jobs " + context).strip() for title in titles]
    domains = ("myworkdayjobs.com", *public_postings.DOMAINS)
    return (queries + [queries[i % len(queries)] + " site:" + domain for i, domain in enumerate(domains)])[:10]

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
        posting = public_postings.identity(u)
        if posting: return posting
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
    domains = [*ATS, "myworkdayjobs.com", *public_postings.DOMAINS]
    targeted = q.rsplit(" site:", 1)
    if len(targeted) == 2 and targeted[1] in domains:
        domains = [targeted[1]]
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
    employment = workplace = ""
    if gh:
        url=j.get("absolute_url")
        id_=str(j.get("id",""))
        title=j.get("title")
        loc=(j.get("location") or {}).get("name") or ""
        desc=career.clean(j.get("content"))
        published=j.get("updated_at") or ""
    elif ash:
        if j.get("isListed") is False: return reject("inactive_or_not_fulltime")
        employment = j.get("employmentType") or ""
        workplace = j.get("workplaceType") or ("Remote" if j.get("isRemote") else "")
        url=j.get("jobUrl")
        title=j.get("title")
        loc=j.get("location") or ""
        desc=j.get("descriptionPlain") or career.clean(j.get("descriptionHtml"))
        published=j.get("publishedAt") or ""
        id_=(identity(url) or ("","",""))[2]
    else:
        category=j.get("categories") or {}
        employment = category.get("commitment") or ""
        workplace = j.get("workplaceType") or ""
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
    # The official API may return an employer's custom canonical HTTPS URL.
    try: u=urlsplit(url or "")
    except ValueError: return None
    if u.scheme!="https" or not u.hostname or u.username or u.password or not id_: return None
    return dict(id=id_,company=name,title=title,location=loc,description=desc,
                url=urlunsplit(u._replace(fragment="")),published=published,source="resume-discovery",
                ats=atlas, board_token=token, employment=employment, workplace=workplace)

HARD_ELIGIBILITY = prefs.HARD_ELIGIBILITY
TEST_POSTING = re.compile(r"\b(?:test posting|dummy posting|do not apply)\b", re.I)
POOL_TITLE = re.compile(
    r"(?:^|[\s:|\-])(?:talent (?:pool|community)|general application|expression of interest)"
    r"\s*(?:$|[:|\-–—])", re.I)
POOL_STATEMENT = re.compile(
    r"\bthis (?:posting|role|position|requisition) is (?:for |part of )?(?:a |our )?talent (?:pool|community)\b(?! manager)"
    r"|\bthis (?:posting|application) is for future (?:opportunities|openings)\b"
    r"|\bthis posting supports current and anticipated\b[^.!?\n]*\bhiring needs[.]\s*"
    r"(?:applying allows [^.!?\n]+[.]\s*)?an immediate opening(?: or interview)? is not guaranteed\b[.]?", re.I)
COUNTRY = r"(?:Germany|Poland|Canada|United Kingdom|Singapore)"
LOCATION_RULE = re.compile(
    r"\b(?:(?:you|(?:the )?(?:applicants?|candidates?)) (?:must|may|can|need to) be "
    r"(?:located|based)|(?:this|the) (?:role|position) is (?:(?:only open|open only) to (?:candidates|applicants) (?:based|located)|based))"
    r"\s+(?:anywhere |only )?in\s+(?:the )?" + COUNTRY +
    r"(?:(?:,\s*(?:or\s+)?|\s+(?:or|and)\s+)(?:the )?" + COUNTRY + r")*"
    r"(?:\s+only)?(?=\s*(?:[.!?;]|$)|\s+and work (?:remotely|from)\b)", re.I)

LISTING_GROUPS = ("location_review", "experience_review", "education_review", "language_review", "talent_pool")

MONTHS = "January February March April May June July August September October November December".lower().split()
MONTH_NUMBER = {name: number for number, month in enumerate(MONTHS, 1) for name in (month, month[:3])}
MONTH = "(?:" + "|".join(MONTH_NUMBER) + ")"
YEAR = r"(?:19|20)\d{2}"
DEGREE_LINE = re.compile(r"^(?:education\s*:\s*)?(bachelor|associate|master|doctorate|ph\.?d|(?-i:[ABM]\.?[AS]))\b", re.I)
GRADUATED = re.compile(r"\b(?:graduated(?: in)?|graduation(?: date)?\s*:|class of)\s+", re.I)
DEGREE_DATE = re.compile(rf"(?:(?P<month>{MONTH})\.?\s+)?(?P<year>{YEAR})[.\s]*$", re.I)
GRADUATION_LIMIT = re.compile(
    rf"\b(?:graduation date|graduated?|graduating)\s+(?P<bound>before|prior to|no later than|by)\s+"
    rf"(?P<month>{MONTH})\.?\s+(?P<year>{YEAR})\b", re.I)

def graduation_evidence(row):
    """Read degree levels and the earliest possible month from confirmed education lines."""
    if row.get("confirmed") is not True:
        return None
    dates = []
    degrees = set()
    for raw in (row.get("confirmed_text") or "").splitlines():
        line = raw.strip(" \t-*•")
        date = DEGREE_DATE.search(line)
        degree = DEGREE_LINE.match(line)
        if not degree and not GRADUATED.match(line):
            continue
        if not date or len(re.findall(rf"\b{YEAR}\b", line)) != 1:
            return None
        prefix = line[:date.start()]
        marker = GRADUATED.search(prefix)
        if re.search(r"\b(?:started|enrolled|admitted|attended|enrollment|admission)\b", prefix, re.I):
            return None
        if not ((marker and marker.end() == len(prefix)) or prefix.rstrip().endswith((",", "|", ":"))):
            return None
        dates.append((int(date["year"]), MONTH_NUMBER.get((date["month"] or "").lower(), 1)))
        level = degree[1].lower().replace(".", "") if degree else "unknown"
        degrees.add({"bs":"bachelor","ba":"bachelor","as":"associate","aa":"associate",
                     "ms":"master","ma":"master"}.get(level, level))
    return {"earliest": min(dates), "degrees": degrees} if dates else None

def misses_graduation_deadline(jd, graduation):
    if not graduation or "graduat" not in jd.lower():
        return False
    section = ""
    # An alternative on the following line belongs to the same qualification.
    jd = re.sub(r"\n\s*(?:[-•]\s*)?or\s+", " or ", jd, flags=re.I)
    for sentence in re.split(r"(?<=[.!?])\s+|[\r\n]+", jd):
        clause = sentence.strip(" \t-*•")
        header = re.match(r"(basic qualifications|required qualifications|minimum qualifications|requirements|preferred qualifications|preferred majors|nice to have)\s*(?::|$)", clause, re.I)
        if header:
            section = header[1].lower()
            clause = clause[header.end():].strip()
        limit = GRADUATION_LIMIT.search(clause)
        if not limit or section.startswith(("preferred", "nice to have")):
            continue
        if re.search(r"\b(?:preferred|optional|not required|equivalent experience|equivalent work experience|unless)\b", clause, re.I):
            continue
        prefix = clause[:limit.start()]
        explicit = re.fullmatch(r"(?:(?:you|(?:all )?(?:applicants|candidates))\s+)?must (?:have )?", prefix, re.I)
        degree_cutoff = section and DEGREE_LINE.match(clause) and re.search(r"\bdegree\s*\(?\s*with (?:a )?$", prefix, re.I)
        if not (explicit or degree_cutoff):
            continue
        if degree_cutoff and re.search(r"\bor\b", prefix, re.I):
            # A trailing parenthesis can qualify just the last of several degree options.
            last = re.search(r"\bor (associate|bachelor|master)(?:['’]s)? degree\s*\(\s*with (?:a )?$", prefix, re.I)
            if not last or graduation["degrees"] != {last[1].lower()}:
                continue
        # Keep alternatives and dates with unsupported qualifiers out of automatic exclusions.
        if clause[limit.end():].strip(" \t).;"):
            continue
        cutoff = (int(limit["year"]), MONTH_NUMBER[limit["month"].lower()])
        earliest = graduation["earliest"]
        if earliest > cutoff or (earliest == cutoff and limit["bound"].lower() in ("before", "prior to")):
            return True
    return False

MASTER_CS = r"(?:master(?:['’]?s)?(?: degree)?|master of science|m\.?sc\.?|m\.?s\.?)" \
            r"(?:\s+in\s+|\s*[,|:]\s*|\s+)(?:computer science|CS)\b"
MASTER_CS_REQUIREMENT = re.compile(rf"(?:a\s+)?{MASTER_CS}(?:\s+(?:is )?required)?[.!]?", re.I)
MASTER_CS_EDUCATION = re.compile(rf"(?:education\s*:\s*)?{MASTER_CS}(?=\s*(?:$|[.,|(–—-]))", re.I)

def lacks_cs_masters_evidence(resume):
    text = resume.get("confirmed_text", "") if resume.get("confirmed") is True else ""
    if not text.strip():
        return False
    for line in text.splitlines():
        if MASTER_CS_EDUCATION.match(line.strip(" \t-*•")) and not re.search(
                r"\b(?:expected|anticipated|candidate|student|pursuing|coursework|in progress|incomplete|not completed|not awarded)\b", line, re.I):
            return False
    return True

def cs_masters_quote(job):
    text = job.get("qualifications", job.get("description", ""))
    if not MASTER_CS_REQUIREMENT.search(text):
        return ""
    _, rows, _ = resume_evidence.requirements(text)
    for quote, priority, start, end in rows:
        if priority == "preferred" or not MASTER_CS_REQUIREMENT.fullmatch(quote):
            continue
        if re.search(r"\b(?:or|and/or)\s*$", text[:start], re.I) or re.match(
                r"\s*(?:[-*•]\s*)?(?:or\b|preferred\b|(?:equivalent|comparable)\s+(?:work |practical )?experience\b)", text[end:], re.I):
            continue
        if priority == "responsibility":
            # Old SmartRecruiters rows joined qualifications to the last duty without its heading.
            if job.get("ats") != "smartrecruiters" or "qualifications" in job or text[end:].strip():
                continue
        return quote
    return ""

def group_listings(jobs, preferences, graduation=None, rejected=None, *, check_masters=False, resume=None):
    if resume is not None:
        graduation = graduation_evidence(resume)
        check_masters = lacks_cs_masters_evidence(resume)
    confirmed = (resume.get("confirmed_text") or "") if resume and resume.get("confirmed") is True else ""
    entries = resume_evidence.evidence(confirmed) if confirmed.strip() else None
    main = []
    groups = {key: [] for key in LISTING_GROUPS}
    for job in jobs:
        jd = job.get("description", "")
        if preferences["years"] is not None and prefs.minimum_years(jd) > preferences["years"]:
            if rejected is not None:
                rejected["experience"] += 1
            continue
        if misses_graduation_deadline(jd, graduation):
            if rejected is not None:
                rejected["graduation_deadline"] += 1
            continue
        title = job["title"]
        pool = POOL_STATEMENT.search(jd)
        if pool or POOL_TITLE.search(title):
            groups["talent_pool"].append(dict(job, routing_quote=pool.group() if pool else title))
            continue
        restriction = LOCATION_RULE.search(jd) if prefs.US.search(job.get("location") or "") else None
        if restriction:
            groups["location_review"].append(dict(job, routing_quote=restriction.group()))
            continue
        quotes = prefs.experience_boundary_quotes(jd, preferences["years"])
        if quotes:
            groups["experience_review"].append(dict(job, routing_quotes=quotes))
        elif check_masters and (degree_quote := cs_masters_quote(job)):
            groups["education_review"].append(dict(job, routing_quote=degree_quote))
        else:
            if entries is not None and "foundation in c++" in jd.lower():
                gap = next((row for req in resume_evidence.requirements(jd)[1]
                            if (row := resume_evidence.cpp_foundation_assessment(jd, *req, entries))
                            and row["missing"]), None)
                if gap:
                    groups["language_review"].append(dict(job, routing_quote=gap["jd_text"], missing_topics=gap["missing"]))
                    continue
            requirements = resume_evidence.development_requirements(jd) if entries is not None else ()
            for quote, options in requirements:
                example, source_unverified = resume_evidence.development_support(quote, options, entries)
                if not example or source_unverified:
                    groups["language_review"].append(dict(job, routing_quote=quote, language_options=list(options)))
                    break
            else:
                main.append(job)
    return main, groups

def match_details(job,value):
    if not value.strip() or not job.get("description"): return None
    d=job["title"]+" "+job["description"]
    vocab=tuple(dict.fromkeys({"data pipelines":"data pipeline"}.get(p,p.rstrip()) for p in (*SKILLS,*(p for t in (*profile.TRACKS,*EXTRA) for p in t[3]))))
    jd=[p for p in vocab if profile.signals(d,(p,))]
    hits=[p for p in jd if profile.signals(value,(p,))]
    gaps=[p for p in jd if p not in hits]
    return dict(hits=hits,gaps=gaps,total=len(jd),overlap=len(hits),eligibility=(
        "clearance_or_citizenship" if HARD_ELIGIBILITY.search(d) else
        "sponsorship" if prefs.visa_status(d)=="no" else
        "experience" if max((int(x.group(1)) for x in profile.YEARS.finditer(d)),default=0)>=3 else ""))

def matched(job, items, value, rules, history, rejections=None, direction=None):
    def reject(reason):
        if rejections is not None: rejections[reason]+=1
        return None
    title,d=job["title"],job["description"]
    if TEST_POSTING.search(title) or (
            re.search(r"\btest\b", title, re.I) and len(re.findall(r"(?im)^\s*test\s*$", d)) >= 2):
        return reject("non_vacancy")
    if career.duplicate(job,history): return reject("already_applied")
    reason = prefs.reason(job, rules.get("preferences",prefs.DEFAULT))
    if reason: return reject(reason)
    custom_title = direction=="my-target" and any(selection(title,t["aliases"]) for t in items)
    specialty = direction in ("backend", "database", "frontend", "audio-software", "signal-processing")
    if rules.get("hide_generic_tech",True) and profile.GENERIC.search(title) and not custom_title and not (
            (direction == "software" or specialty) and "software engineer" in title.lower()):
        return reject("title_or_scope")
    overlap = selection(d, selection(value,SKILLS))
    options=[]
    for item in items:
        in_title=profile.signals(title,(*item["aliases"],*item["phrases"]))
        in_jd=profile.signals(d,item["phrases"])
        if specialty:
            relevant = in_title or (in_jd and re.search(r"\b(?:engineer|developer|programmer|sde)\b",title,re.I))
        else:
            relevant = in_title or (len(in_jd)>=2 and overlap and re.search(r"\b(?:analyst|associate|specialist|engineer|developer)\b",title,re.I))
        if relevant:
            options.append((len(in_title)*4+len(in_jd)*2+len(overlap),item["lane"],in_title or in_jd,
                            bool(in_title and not in_jd and not overlap)))
    if not options and not items and len(overlap)>=2 and "data analyst" in career.norm(title):
        options=[(len(overlap)+3,"Other",["data analyst"],False)]
    if not options: return reject("weak_match")
    score,lane,signals,title_only=max(options,key=lambda o:o[0])
    return dict(job,lane=lane,matched=", ".join((signals+overlap)[:5]),flags=career.flags(job),score=score,
                title_only_match=title_only,sponsorship_status=prefs.visa_status(d))

def read_state():
    return career.read_json(career.OUT/"resume_discovery.json",{})

def run(row, key=None, finder=search, loader=board, workday_loader=workday.read, direction=None):
    value=direction_evidence(row)
    rev=revision(row)
    previous=read_state()
    same=previous.get("revision")==rev and previous.get("direction")==direction
    last=previous.get("last_success","") if same else ""
    if direction is None:
        items=tracks(value)
        plan=make_queries(items,value)
    else:
        items = [t for t in direction_choices(value) if t["key"] == direction]
        if not items:
            raise ValueError("请选择列表中的职位方向。")
        plan = [(direction, query) for query in direction_queries(items[0])]
    key=key if key is not None else os.getenv("TAVILY_API_KEY","")
    status=dict(revision=rev,direction=direction,time=dt.datetime.now().astimezone().isoformat(timespec="seconds"),
                last_success=last,status="ready",queries=len(plan),added=0,new_companies=0,
                roles=[x["aliases"][0] for x in items[:8]],jobs=previous.get("jobs",[]) if same else [])
    if same:
        for group in LISTING_GROUPS:
            if group in previous:
                status[group] = previous[group]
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
    pairs=list(dict.fromkeys((x[0],x[1]) for x in leads if x[0] not in public_postings.PROVIDERS and x[0]!="workday"))[:24]
    wd_hosts = {}
    wd_ids = set()
    wd_duplicates = 0
    for lead in leads:
        if lead[0] != "workday": continue
        parsed = workday.parse_url(lead[2])
        if not parsed: continue
        identity_key = (parsed[0], parsed[2].casefold() or lead[2])
        if identity_key in wd_ids:
            wd_duplicates += 1
            continue
        wd_ids.add(identity_key)
        wd_hosts.setdefault(parsed[0], []).append(lead)
    wd = [group[i] for i in range(10) for group in wd_hosts.values() if i < len(group)][:10]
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
    # Group feed hits by employer. SmartRecruiters exposes the full JD at a
    # per-posting endpoint, so one closed hit cannot discard its siblings.
    grouped = {}
    for provider, tenant, job_id in leads:
        if provider in public_postings.PROVIDERS:
            group = (provider, tenant, job_id if provider == "smartrecruiters" else "")
            grouped.setdefault(group, set()).add(job_id)
    # Share the request budget across providers before taking a second group.
    groups = list(grouped)
    buckets = [[g for g in groups if g[0] == provider] for provider in sorted(public_postings.PROVIDERS)]
    selected = [bucket[i] for i in range(max(map(len, buckets))) for bucket in buckets if i < len(bucket)][:24]
    with cf.ThreadPoolExecutor(max_workers=4) as pool:
        requests = [(g, pool.submit(public_postings.load, *g[:2], grouped[g])) for g in selected]
        for (provider, tenant, _), future in requests:
            try:
                postings = future.result()
            except (OSError, ValueError, TypeError, KeyError, AttributeError):
                failures += 1
                continue
            for job in postings:
                lead = (provider, tenant, job["id"])
                if lead not in leads or lead in present:
                    continue
                present.add(lead)
                desc = job["description"]
                if not desc or not job["title"]:
                    rejected["missing_jd"] += 1
                elif profile.CLOSED.search(desc):
                    rejected["inactive_or_not_fulltime"] += 1
                else:
                    verified[lead] = dict(job, ats=provider, board_token=tenant, source="resume-discovery",
                                          discovered_by=leads[lead], verified_at=status["time"])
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
            verified[lead]=dict(record,discovered_by=leads[lead],verified_at=status["time"])
    status["workday_pending"]=pending
    status["diagnostics"]=dict(leads=len(leads),checked=len(present),failures=failures,rejected=dict(rejected),
        workday_leads=sum(x[0]=="workday" for x in leads),workday_checked=wd_verified,workday_unavailable=wd_unavailable,
        workday_unchecked=len(wd_ids)-len(wd),workday_duplicates=wd_duplicates)
    if failures and failures>=len(plan)+len(pairs)+len(wd)+len(selected):
        return finish("provider_error")

    history=career.read_json(career.DATA/"submitted.json",[])
    rules=career.load_rules()
    rows=[m for j in verified.values() if (m:=matched(j,items,value,rules,history,rejected,direction))]
    if direction:
        for job in rows:
            verdicts = Counter(item["verdict"] for item in resume_evidence.compare(job["description"],row,job["company"])["items"])
            job["direct_requirements"] = verdicts["direct"]
            job["transferable_requirements"] = verdicts["transferable"]
        rows.sort(key=lambda j:(-j["direct_requirements"],-j["transferable_requirements"],
                                j["title_only_match"],-j["score"],j["company"],j["title"]))
    else:
        rows.sort(key=lambda j:(-j["score"],j["company"],j["title"]))
    keys=set()
    links=set()
    output=[]
    for j in rows:
        k=career.job_key(j)
        link=urlsplit(j["url"])._replace(query="",fragment="").geturl()
        if k in keys or link in links: continue
        keys.add(k);links.add(link);output.append(j)
    output, groups = group_listings(output, rules["preferences"], rejected=rejected, resume=row)
    status.update({key: rows[:20] for key, rows in groups.items()})
    output=output[:20]
    status["diagnostics"]["candidates_by_source"] = dict(Counter(j["ats"] for j in output))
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

def dashboard(row=None):
    result=read_state()
    if row is None:
        row=resume_library.stored()
    if not row or result.get("revision")!=revision(row):
        return [],{"status":"not_run"}
    result=dict(result)
    jobs=result.pop("jobs",[])
    if row.get("confirmed") is True or any(key not in result for key in LISTING_GROUPS):
        # Reclassify older snapshots without repeating their network searches.
        previous_main = len(jobs)
        jobs = jobs + [job for key in LISTING_GROUPS for job in result.get(key, [])]
        rejected = Counter(result.get("diagnostics", {}).get("rejected", {}))
        jobs, groups = group_listings(jobs, career.search_preferences(), rejected=rejected, resume=row)
        result.update(groups)
        result["reclassified"] = previous_main != len(jobs)
        if "diagnostics" in result:
            result["diagnostics"] = dict(result["diagnostics"], qualified=len(jobs),
                rejected=dict(rejected), candidates_by_source=dict(Counter(j["ats"] for j in jobs)))
    result.pop("revision",None)
    return jobs,result

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.parse_args()
    print(json.dumps(run(resume_library.stored()),ensure_ascii=True))
