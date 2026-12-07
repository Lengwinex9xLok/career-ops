"""Search preferences concern postings, not personal application answers."""
import re

US = re.compile(r"\b(?:united states|usa|us|u\.s\.|new york|san francisco|boston|chicago|seattle|atlanta|denver|austin|houston|washington|durham|raleigh|dallas|phoenix|philadelphia|los angeles|san diego|pittsburgh|miami)\b|,\s*(?:AL|AK|AZ|AR|CA|CO|CT|DE|FL|GA|HI|ID|IL|IN|IA|KS|KY|LA|ME|MD|MA|MI|MN|MS|MO|MT|NE|NV|NH|NJ|NM|NY|NC|ND|OH|OK|OR|PA|RI|SC|SD|TN|TX|UT|VT|VA|WA|WV|WI|WY|DC)\b", re.I)
HARD_ELIGIBILITY = re.compile(r"\bactive\s+(?:(?:TS/SCI|top secret|secret|security)\s+)+(?:security\s+)?clearance\b|\b(?:must be|requires?|only)\s+(?:a\s+)?(?:U\.?\s*S\.?|United States)\s+citizen(?:ship)?\b|\b(?:U\.?\s*S\.?|United States)\s+citizenship\s+(?:is\s+)?required\b", re.I)

MARKETS = {
    "": "", "United States": US,
    "Canada": re.compile(r"\b(?:Canada|Toronto|Vancouver|Montreal|Montréal|Ottawa|Calgary|Ontario|Quebec)\b", re.I),
    "United Kingdom": re.compile(r"\b(?:United Kingdom|UK|London|Manchester|England|Scotland|Wales)\b", re.I),
    "Germany": re.compile(r"\b(?:Germany|Deutschland|Berlin|Munich|München|Hamburg)\b", re.I),
    "Singapore": re.compile(r"\bSingapore\b", re.I),
}
LEVELS = {"":"", "early":"early career new grad", "intern":"internship", "senior":"senior"}
DEFAULT = dict(market="", locations=[], exclude_titles=[], sponsorship="any", level="", years=None,
               work_mode="", employment="", hide_clearance=False)
CHOICES = dict(market=MARKETS, level=LEVELS, sponsorship=("any","exclude_no","yes_only"),
               work_mode=("","remote","hybrid","onsite"), employment=("","full","part","contract","intern"))

def validate(value):
    if not isinstance(value,dict) or set(value) != set(DEFAULT):
        raise ValueError("请检查求职偏好字段。")
    p = dict(value)
    for key, choices in CHOICES.items():
        if not isinstance(p[key],str) or p[key] not in choices:
            raise ValueError("请选择列表中的筛选条件。")
    if type(p["hide_clearance"]) is not bool or (p["years"] is not None and
            (type(p["years"]) is not int or not 0 <= p["years"] <= 50)):
        raise ValueError("请检查许可选项和经验年限。")
    for key in ("locations","exclude_titles"):
        terms=p[key]
        if not isinstance(terms,list) or len(terms)>30 or any(not isinstance(t,str) or not 0<len(t.strip())<=64 for t in terms):
            raise ValueError("地点或标题关键词最多 30 个，每个 1–64 字。")
        p[key]=list(dict.fromkeys(t.strip() for t in terms))
    return p

NO_VISA = re.compile(r"\b(?:no|without|(?:will not|cannot|can.t|unable to|not able to|does not|do not|not eligible to)\s+(?:(?:provide|offer|support|receive)\s+)?)\s*(?:(?:employment|work|visa|immigration)\s+)?sponsor(?:ship)?\b|\b(?:visa|immigration|employment) sponsorship (?:is )?(?:unavailable|not (?:available|provided|offered|supported))\b|\bwithout (?:the need for |requiring )?(?:visa |immigration )?sponsorship\b",re.I)
YES_VISA = re.compile(r"\b(?:offers?|provides?) (?:work |employment |immigration |visa )sponsorship\b|\b(?:visa|immigration|employment) sponsorship (?:is )?(?:available|provided|offered)\b",re.I)
YEARS = re.compile(r"\b(\d{1,2})(?:\s*[-–—]\s*\d{1,2}|\+)?\s+years?\s+(?:of\s+)?(?:[\w+#-]+\s+){0,4}experience\b",re.I)
YEAR_WORDS = {word: n for n, word in enumerate("one two three four five six seven eight nine ten".split(), 1)}
YOE_RANGE = re.compile(r"\b(\d{1,2})\s*[-–—]\s*(\d{1,2})\s+YOE\b(?!\s+(?:in|with|using|of|on)\b)", re.I)
STRICT_YEARS = re.compile(
    r"(?:^|:\s*|\b(?:you (?:have|must have)|(?:candidates?|applicants?) (?:with|must have))\s+)"
    r"less than (\d{1,2}|" + "|".join(YEAR_WORDS) + r") years?\b"
    r"(?: of (?:(?:software )?engineering |professional |relevant )?experience\b)?"
    r"(?=\s*(?:[.!?;]|$))", re.I)
WRITTEN_MINIMUM = re.compile(
    r"(?:^\s*(?:[-*•]\s*)?|:\s*|\b(?:you|applicants?|candidates?)\s+(?:must have|need(?:s)?|are required to have)\s+)"
    r"(?:a\s+)?(?:minimum(?: of)?|at least)\s+(" + "|".join(YEAR_WORDS) + r")\s+years?\b"
    r"(?:\s+(?:of\s+)?(?:[\w+#-]+\s+){0,4}experience\b|\s*$)", re.I)
INTERN = re.compile(r"\b(?:intern|internship|co-op|working student)\b",re.I)
SENIOR = re.compile(r"\b(?:senior|sr|staff|principal|lead|director|head|manager|vice president|vp|chief|executive)\b",re.I)
EMPLOYMENT = {"full":r"full[ _-]?time","part":r"part[ _-]?time","contract":r"contract(?:or)?|temporary","intern":INTERN.pattern}
MODE = {"hybrid":r"\bhybrid\b","onsite":r"\bon[ -]?site\b|in[ -]office","remote":r"\bremote\b|work from home"}

def visa_status(text):
    answers=set()
    for clause in re.split(r"(?<=[.!?;])\s+|\n",text):
        if clause.rstrip().endswith("?") or re.search(r"\b(?:may|might|case.by.case|not guaranteed)\b",clause,re.I):
            continue
        if re.search(r"(?:event|marketing|commercial) sponsorship|sponsor (?:events|conferences)",clause,re.I):
            continue
        if (NO_VISA.search(clause) or re.search(r"\b(?:not|never)\s+(?:currently\s+|able to\s+|available to\s+)*(?:offer|provide|support)\s+(?:visa |employment |immigration )?sponsorship\b",clause,re.I)):
            answers.add("no")
        elif YES_VISA.search(clause): answers.add("yes")
    return next(iter(answers)) if len(answers)==1 else "unknown"

def minimum_years(text):
    minimum=0
    preferred_section=False
    for line in text.splitlines():
        if re.match(r"\s*(?:(?:preferred|desired) qualifications\b|(?:nice to have|bonus points)\s*:?\s*$)",line,re.I): preferred_section=True
        elif re.match(r"\s*(?:(?:minimum|required|basic) qualifications\b|required skills\b|requirements\s*:)",line,re.I): preferred_section=False
        for clause in re.split(r"[.;]",line):
            if preferred_section or re.search(r"\b(?:preferred|desired|optional|nice to have|up to)\b",clause,re.I): continue
            minimum=max([minimum]+[int(y) for y in YEARS.findall(clause)])
            if not re.search(r"\b(?:no|not|or)\b",clause,re.I):
                minimum=max([minimum]+[YEAR_WORDS[m.casefold()] for m in WRITTEN_MINIMUM.findall(clause)])
    return minimum

def experience_boundary_quotes(text, years):
    """Find two role-level statements that disagree at the user's exact upper boundary."""
    if years is None or "yoe" not in text.lower():
        return []
    inclusive = strict = None
    preferred = False
    for index, raw in enumerate(re.split(r"(?<=[.!?])\s+|[\r\n]+", text)):
        sentence = re.sub(r"^\s*[-*•]\s+", "", raw).strip()
        if re.match(r"(?:preferred qualifications|nice to have|bonus points)\b", sentence, re.I):
            preferred = True
        elif re.match(r"(?:requirements|required qualifications|minimum qualifications|basic qualifications)\b", sentence, re.I):
            preferred = False
        if preferred or re.search(r"\b(?:preferred|optional|ideally|either)\b", sentence, re.I):
            continue
        if not inclusive and any(int(low) <= years == int(high) for low, high in YOE_RANGE.findall(sentence)):
            inclusive = (index, sentence)
        cap = STRICT_YEARS.search(sentence)
        if cap and not strict:
            limit = cap[1].lower()
            if (int(limit) if limit.isdecimal() else YEAR_WORDS[limit]) == years:
                strict = (index, sentence)
        if inclusive and strict:
            return list(dict.fromkeys(quote for _, quote in sorted((inclusive, strict))))
    return []

def reason(job, p):
    title=job.get("title","")
    loc=job.get("location","") or ""
    jd=job.get("description","") or ""
    market=p["market"]
    if market and not MARKETS[market].search(loc): return "location"
    if p["locations"] and not any(re.search(r"(?<!\w)"+re.escape(t)+r"(?!\w)",loc,re.I) for t in p["locations"]): return "location"
    if any(re.search(r"(?<!\w)"+re.escape(t)+r"(?!\w)",title,re.I) for t in p["exclude_titles"]): return "title_or_scope"
    level=p["level"]
    if ((level=="early" and (INTERN.search(title) or SENIOR.search(title))) or
        (level=="intern" and not INTERN.search(title)) or (level=="senior" and not SENIOR.search(title))): return "title_or_scope"
    visa=visa_status(jd)
    if (p["sponsorship"]=="exclude_no" and visa=="no") or (p["sponsorship"]=="yes_only" and visa!="yes"): return "sponsorship"
    if p["hide_clearance"] and HARD_ELIGIBILITY.search(jd): return "clearance_or_citizenship"
    if p["years"] is not None and minimum_years(jd)>p["years"]: return "experience"
    kind=p["employment"]
    employment=job.get("employment") or ""
    if isinstance(employment,list): employment=" ".join(map(str,employment))
    employment+=" "+" ".join(re.findall(r"(?:employment type|job type|schedule)\s*:\s*(full[ -]?time|part[ -]?time|internship|contract|temporary)",jd,re.I))
    if kind and not re.search(EMPLOYMENT[kind],employment+" "+title,re.I): return "employment"
    mode=p["work_mode"]
    if mode:
        place=loc+" "+str(job.get("workplace") or "")+" "+title
        place+=" "+" ".join(re.findall(r"(?:this (?:role|position|job) is|work(?:place)? (?:mode|type|arrangement)\s*:)\s+(?:100% |fully )?(remote|hybrid|on[ -]?site|in[ -]office)\b",jd,re.I))
        if mode=="remote" and re.search(r"\bhybrid\b|\bnot remote\b",place,re.I): return "work_mode"
        if not re.search(MODE[mode],place,re.I): return "work_mode"
    return ""

def query_context(p):
    return " ".join(t for t in (LEVELS[p["level"]],p["market"]) if t)
