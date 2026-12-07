"""Local, conservative JD-to-resume evidence; not a search or eligibility score."""
import hashlib
import re

# Separate from the public search vocabulary. Only specific -> general inferences.
ALIASES = {
    "Python": ("Python",), "SQL": ("SQL", "PostgreSQL", "T-SQL"),
    "TypeScript": ("TypeScript",), "JavaScript": ("JavaScript",), "C++": ("C++",),
    "Excel": ("Excel",), "AWS": ("AWS", "Amazon Web Services"),
    "Power BI": ("Power BI", "PowerBI"), "XGBoost": ("XGBoost",),
    "time series": ("time series",), "forecasting": ("forecast", "forecasting", "forecasted", "forecasts"),
    "model validation": ("model validation", "validate statistical models", "validated statistical models", "validated models", "validate models"),
    "model evaluation": ("model evaluation", "evaluate models", "evaluated models", "model validation"),
    "risk modeling": ("risk modeling", "risk modelling"), "stress testing": ("stress testing", "stress tests"),
    "reserving": ("reserving", "loss reserves"), "credit risk": ("credit risk", "credit exposure"),
    "catastrophe risk": ("catastrophe risk", "catastrophe modeling", "catastrophe modelling"),
    "geographic risk": ("geographic risk", "geographical risk", "geographic basis risk", "geographical basis risk"),
    "structured finance": ("structured finance",), "supply chain": ("supply chain",),
    "demand": ("demand",), "customer support tickets": ("customer support ticket", "customer support tickets", "support ticket", "support tickets"),
    "production": ("production environment", "production environments", "in production", "production"),
}
TOOLS = {"Python", "SQL", "Excel", "AWS", "Power BI", "XGBoost", "TypeScript", "JavaScript", "C++"}
METHODS = {"time series", "forecasting", "model validation", "model evaluation",
           "risk modeling", "stress testing", "reserving"}
DOMAINS = {"credit risk", "catastrophe risk", "geographic risk", "structured finance",
           "supply chain", "demand", "customer support tickets"}
LOCAL_SKILLS = re.compile(r"^(?:technical |core |computer )?skills\s*:?\s*$", re.I)
INLINE_SKILLS = re.compile(r"^(?:technical |core |computer )?skills\s*:\s*\S", re.I)
HEADING = re.compile(r"^(?:(?:(?:professional|work|internship|research|relevant) )?experience|(?:selected |academic |class |personal |research )?projects|internships?|education|certifications?|publications?|awards?|coursework|activities|summary)\s*:?\s*$", re.I)
BULLET = re.compile(r"^\s*(?:[•●▪◦‣·\uf0b7]|[-*]\s+|\d+[.)]\s+)\s*")
COMPANY_TITLE = re.compile(r"about (?:us|the company)|who we are|company overview", re.I)
STACK_TITLE = re.compile(r"(?:(?:our|company) )?(?:tech|technology) stack|(?:the )?technologies we use", re.I)
# A stand-alone waiver describes the stack. A mixed sentence still needs review.
STACK_TOOLS = r"[\w+#./-]+(?: (?:and|or) [\w+#./-]+)*"
STACK_WAIVER = re.compile(rf"(?:no (?:prior )?experience (?:with|in) {STACK_TOOLS} (?:is )?(?:required|needed)"
                          rf"|(?:prior )?experience (?:with|in) {STACK_TOOLS} is not (?:required|needed))[.!]?", re.I)
STACK_CONDITION = re.compile(r"\b(?:(?:applicants?|candidates?|you) (?:must|will|should|need to)"
                             r"|(?:is|are) (?:required|mandatory|preferred))\b", re.I)
CONTEXT_TITLE = re.compile(COMPANY_TITLE.pattern + r"|benefits|perks|what we offer|compensation(?: and benefits)?|accommodations", re.I)
EQUAL_OPPORTUNITY = re.compile(r"^(?:equal (?:employment |opportunity)|we are (?:proud to be )?an equal opportunity)\b", re.I)
WORKPLACE_FIELD = re.compile(r"^(?:location|work location|workplace type|work arrangement|work mode)\s*:", re.I)
CANDIDATE_CUE = re.compile(r"\b(?:(?:you|candidates?|applicants?)\s+(?:must|will|should)|must (?:have|be|know)|experience (?:with|in)|proficiency in|required qualifications|\d+\+? years? of)\b", re.I)
REQUIREMENTS = re.compile(
    r"(?:(?:required|preferred|recommended|minimum|basic|key|core)\s+)?(?:qualifications|requirements|responsibilities)"
    r"|essential duties and responsibilities|(?:required|technical) skills|(?:your )?skills (?:and|&) experience"
    r"|what (?:you (?:bring|have|will do)|you['’]ll (?:do|be doing)|will you do|we['’]re looking for)"
    r"|your work will include|who you are|nice to have|what['’]s required of me", re.I)
RESPONSIBILITY = re.compile(r"responsibilities|what (?:you will do|you['’]ll (?:do|be doing)|will you do)|your work will include", re.I)
SECTION_TITLE = re.compile(r"(?:role overview|overview|about the role|the role)", re.I)
PREFERRED = re.compile(r"\b(?:preferred|recommended|desirable|nice to have|a plus|bonus)\b", re.I)
HARD = re.compile(r"\b(?:years?|months?|citizenship|citizen|sponsor(?:ship)?|work authorization|clearance|degree|bachelor|master's|phd|certification|visa|relocat\w*|licen[cs]\w*)\b", re.I)
AMBIG = re.compile(r"\b(?:or|and/or|equivalent|similar)\b|[/]+", re.I)
NEG = re.compile(r"\b(?:no|not|never|without|didn't|haven't|lack(?:ing)?)\b", re.I)
FAILED_DEPLOYMENT = re.compile(
    r"\b(?:deployment\s+(?:(?:has|had)\s+)?failed|"
    r"failed\s+(?:production\s+)?deployment|failed\s+to\s+deploy)\b", re.I)
WEAK = re.compile(r"\b(?:familiar(?:ity)?|exposure|learn(?:ed|ing)?|course(?:work)?|tutorial|training|assisted|helped|observed|planned|proposed|prototype|expected|intended)\b", re.I)
USAGE = re.compile(r"\b(?:built|used|using|wrote|developed|implemented|analy[sz]ed|analy[sz]ing|performed|validated|evaluated|deployed|maintained|tested|created|forecasted|model(?:ed|led)|applied|ran|queried|reconciled|automated|led|designed)\b", re.I)
PRACTICE = re.compile(r"\b(?:hands[- ]on|experience|proficien\w*|advanced|expert|strong|practical|applied|working|knowledge of)\b", re.I)
LANGUAGE_NAMES = {"c":"C", "c++":"C++", "rust":"Rust", "java":"Java", "go":"Go", "golang":"Go"}
LANGUAGE_NAME = r"(?:C\+\+|C|Rust|Java|Golang|Go)"
LANGUAGE = r"(?<![\w+#-])(?:C\+\+|C|Java|Golang|(?-i:Go|Rust))(?=$|[^\w+#-]|-based\b)"
PROFICIENCY_REQUIREMENT = re.compile(
    rf"proficiency in (?P<options>{LANGUAGE_NAME}(?:,\s*{LANGUAGE_NAME})*?,?\s+or\s+{LANGUAGE_NAME})"
    r" demonstrated through classes, internships, or personal projects[.!]?", re.I)
CPP_FOUNDATION = re.compile(r"(?:a )?(?:solid|strong) foundation in C\+\+,? including (.+?)[.!]?", re.I)
CPP_TOPICS = {
    "memory management": r"memory management|RAII",
    "references": r"(?:pass[- ]by[- ]reference|references?)",
    "pointers": r"(?:(?:smart |raw )?pointers?|(?:unique|shared|weak)_ptr)",
    "standard library": r"(?:standard library|STL|std::vector)",
    "object-oriented programming": r"(?:object[- ]oriented(?: programming)?|OOP)",
    "generic programming": r"(?:generic programming|(?:function|class) templates?)",
}
CPP_NAME = re.compile(r"(?<![\w+#])C\+\+(?:\d{2})?(?![\w+#])", re.I)

def cpp_foundation_topics(quote):
    match = CPP_FOUNDATION.fullmatch(quote)
    if not match:
        return ()
    topics = []
    for part in re.split(r",\s*(?:and\s+)?|\s+and\s+", match[1].lower()):
        name = re.sub(r"^(?:the |basic )+", "", part.strip()).replace("object oriented", "object-oriented")
        if name == "object-oriented":
            name = "object-oriented programming"
        if name not in CPP_TOPICS:
            return ()
        topics.append(name)
    return tuple(dict.fromkeys(topics))
EITHER_LANGUAGE = r"(?:C\+\+\s+or\s+Java|Java\s+or\s+C\+\+)(?![\w+#])"
LANGUAGE_REQUIREMENT = re.compile(
    rf"(?:(?:you|candidates|applicants) must have )?(?:(?:experience developing(?: software)?|development experience) "
    rf"(?:with|in|using) (?:either )?{EITHER_LANGUAGE}|(?:either )?{EITHER_LANGUAGE} development experience)"
    rf"(?: is required| required)?[.!]?", re.I)
INLINE_LANGUAGE = re.compile(rf"\bexperience developing (?:with|in) {EITHER_LANGUAGE}(?=\s+experience working\b)", re.I)
DEVELOP_VERB = r"(?:built|wrote|implemented|developed|coded|programmed|created)"
DEVELOP_ACTION = rf"(?:{DEVELOP_VERB}(?: and (?:{DEVELOP_VERB}|maintained|deployed|tested))?|designed and {DEVELOP_VERB})"
OBJECT_WORD = r"(?!(?:in|with|using|for|to|that|which|from|and|via|by|without|written|talking|interfacing)\b)[\w/-]+"
LANGUAGE_USE = re.compile(
    rf"\b{DEVELOP_ACTION}\s+(?:(?:an?|the|production)\s+)*(?P<direct>{LANGUAGE})"
    rf"|\b{DEVELOP_ACTION}(?:\s+{OBJECT_WORD}){{0,9}}\s+(?:in|using|with)\s+(?P<using>{LANGUAGE})"
    rf"|\bused\s+(?P<tool>{LANGUAGE})\s+to\s+(?:build|write|implement|develop|code|create)\b", re.I)

PROJECT_SOURCE = re.compile(r"\b(?:coursework|(?:class|course|academic|personal) projects?|internships?)\b", re.I)
SOURCE_INTRO = re.compile(r"^(?:[-*•]\s*)?(?:during|in|for|as part of) (?:my |an? |the )?"
                          r"(?:[\w-]+ ){0,3}(?:class|course|internship|personal project)\b", re.I)

def development_example(items, options=("C++", "Java"), *, require_source=False):
    internship_heading = False
    previous_section = None
    for item in items:
        if previous_section != item["section"]:
            internship_heading = False
            previous_section = item["section"]
        if item["kind"] == "context":
            internship_heading = bool(re.match(r"^(?:[\w/-]+\s+){0,4}intern(?:ship)?\b", item["text"], re.I))
        if item["kind"] == "skill":
            continue
        known_source = internship_heading or PROJECT_SOURCE.search(item["section"]) or SOURCE_INTRO.match(item["text"])
        for clause in re.split(r"[;,!.?]|\b(?:but|while|whereas)\b", item["text"], flags=re.I):
            if require_source and not (known_source or PROJECT_SOURCE.search(clause)):
                continue
            if NEG.search(clause) or re.search(r"\b(?:would|could|plan(?:ned)?|proposed|observed|shadowed|will)\b", clause, re.I):
                continue
            clause = re.sub(r"^\s*(?:[-*•]\s*)?(?:coursework|class project|personal project|internship)\s*:\s*", "", clause, flags=re.I)
            use = LANGUAGE_USE.search(clause)
            if not use:
                continue
            subject = BULLET.sub("", clause[:use.start()]).strip()
            if subject and not re.search(r"\bI(?: also| personally)?$", subject, re.I):
                continue
            if not re.match(r"\s+(?:developers?|engineers?|teams?|instructors?|mentors?|courses?|skills|expertise)\b",
                            clause[use.end():], re.I):
                language = LANGUAGE_NAMES[use[use.lastgroup].lower()]
                if language in options:
                    return item, language
    return None
STOP = set(("a an and as at be by for from in is of on the to using with must have "
            "required minimum preferred desirable nice plus bonus familiar familiarity "
            "experience demonstrated practical hands working proficiency proficient "
            "ability use work knowledge understanding least including skills skill "
            "apply perform build develop analyze analyse support assess conduct "
            "strong excellent proven expertise advanced basic ideal candidate "
            "will should can need needs required qualifications requirements "
            "essential optional plus years year environment environments tools tool").split())

def _pattern(term):
    return r"(?<![\w+#])" + r"[\s-]+".join(map(re.escape, term.split())) + r"(?![\w+#])"

PATTERNS = {key: re.compile("|".join(_pattern(t) for t in sorted(terms,key=len,reverse=True)),re.I)
            for key,terms in ALIASES.items()}
TERM_PATTERN = re.compile("|".join(_pattern(t) for t in
    sorted({a for terms in ALIASES.values() for a in terms},key=len,reverse=True)),re.I)

def facets(text):
    # 'on-demand' is no evidence of demand as an object.
    text = re.sub(r"\bon[- ]demand\b"," ",text,flags=re.I)
    found = {k for k,p in PATTERNS.items() if p.search(text)}
    if "model validation" in found and "model evaluation" not in found:
        found.add("model evaluation")
    return found

def evidence(text):
    physical = text.splitlines()
    items, section = [], "Experience"
    pending = None
    for n, line in enumerate(physical, 1):
        line = line.rstrip()
        if not line.strip():
            pending = None
            continue
        clean = line.strip()
        if LOCAL_SKILLS.fullmatch(clean) or HEADING.fullmatch(clean):
            section, pending = clean.rstrip(":"), None
            continue
        if INLINE_SKILLS.match(clean):
            section, pending = "Skills", None
            items.append(dict(line_id=n,end_line=n,section=section,text=clean,kind="skill"))
            continue
        skill = bool(LOCAL_SKILLS.fullmatch(section))
        leader = BULLET.match(line)
        continuation = line[:1].isspace() or bool(re.match(r"^(?:and|with|using|including|for|in)\b",clean))
        # Without indentation, join only a bare destination, not a separate release note.
        if pending and re.fullmatch(r"to production[.!]?", clean):
            previous = pending["text"].splitlines()[-1]
            if re.search(r"\bdeployed\b", previous, re.I) and not previous.endswith((".", "!", "?", ";", ":")):
                continuation = True
        if pending is not None and not leader and not skill and continuation:
            pending["text"] += "\n"+line
            pending["end_line"] = n
            continue
        kind = "skill" if skill else ("bullet" if leader or USAGE.match(clean) else "context")
        record = dict(line_id=n,end_line=n,section=section,text=clean,kind=kind)
        items.append(record)
        pending = record if leader and not skill else None
    return items

def _requirement_rows(jd, company=""):
    structured = len([line for line in jd.splitlines() if line.strip()]) > 1
    items, context = [], []
    priority, context_kind, section = "unknown", "", 0
    employer_heading = "about " + company.strip().casefold() if company else None
    offset = 0
    for raw_line in jd.splitlines(keepends=True):
        leader = BULLET.match(raw_line)
        prefix = leader.end() if leader else 0
        content = raw_line[prefix:]
        start = offset + prefix + len(content) - len(content.lstrip())
        offset += len(raw_line)
        line = content.strip()
        if not line:
            continue
        chunks = [line] if structured else re.split(r"(?<=[.!?;])\s+(?=[A-Z0-9])", line)
        for chunk in chunks:
            part = chunk.strip()
            if not part:
                continue
            index = jd.index(part, start)
            start = index + len(part)
            heading, _, body = part.partition(":")
            title = heading.rstrip(" .?")
            stack_heading = STACK_TITLE.fullmatch(title)
            if REQUIREMENTS.fullmatch(title):
                section += 1
                context_kind = ""
                if PREFERRED.search(title):
                    priority = "preferred"
                elif RESPONSIBILITY.search(title):
                    priority = "responsibility"
                elif re.search(r"\b(required|requirements|minimum|basic)\b",title,re.I):
                    priority = "required"
                elif re.fullmatch(r"qualifications|what we['’]re looking for", title, re.I):
                    priority = "qualification"
                else:
                    priority = "unknown"
                if not body.strip():
                    continue
                index += len(heading) + 1 + len(body) - len(body.lstrip())
                part = body.strip()
            elif SECTION_TITLE.fullmatch(title) and not body.strip():
                section += 1
                priority, context_kind = "unknown", ""
                continue
            elif stack_heading:
                section += 1
                priority, context_kind = "unknown", "tech_stack"
            elif CONTEXT_TITLE.fullmatch(title) or title.casefold() == employer_heading or EQUAL_OPPORTUNITY.match(part):
                section += 1
                priority = "unknown"
                context_kind = "company" if COMPANY_TITLE.fullmatch(title) or title.casefold() == employer_heading else "general"
            if context_kind == "tech_stack":
                cue_text = body.strip() if stack_heading else part
                candidate = (CANDIDATE_CUE.match(cue_text) or STACK_CONDITION.search(cue_text)) and not STACK_WAIVER.fullmatch(cue_text)
                if candidate and stack_heading:
                    part = cue_text
                    index = start - len(part)
            else:
                candidate = context_kind and CANDIDATE_CUE.search(part)
            if candidate:
                section += 1
                priority, context_kind = "unknown", ""
            kind = context_kind
            if WORKPLACE_FIELD.match(part) and not CANDIDATE_CUE.search(part):
                kind = "workplace"
            if kind:
                context.append(dict(jd_text=part, jd_start=index, jd_end=start, kind=kind))
                continue
            local = "preferred" if PREFERRED.search(part) else (
                "required" if re.search(r"\b(?:must|required|minimum)\b",part,re.I) else priority)
            if local == "qualification":
                local = "required" if PROFICIENCY_REQUIREMENT.fullmatch(part) or cpp_foundation_topics(part) else "unknown"
            # Older flattened Workday descriptions can put adjacent qualification bullets on one line.
            if not structured and local != "preferred" and re.search(r"what['’]s required of me\?\s*$", jd[:index], re.I):
                match = INLINE_LANGUAGE.search(part)
                if match and not re.search(r"\b(?:preferred|optional|no|not|or)\s+(?:(?:prior|any|previous)\s+)*$", part[:match.start()], re.I):
                    for a,b,priority_here in ((0,match.start(),local),(match.start(),match.end(),"required"),(match.end(),len(part),local)):
                        chunk = part[a:b].strip()
                        if chunk:
                            pos = index + part.index(chunk, a, b)
                            items.append((chunk,priority_here,pos,pos+len(chunk),section))
                    continue
            items.append((part, local, index, start, section))
    return ("structured" if structured else "flattened"), items, context


def requirements(jd):
    fmt, rows, _ = _requirement_rows(jd)
    return fmt, [row[:4] for row in rows], False

def _mandatory_clause(jd, quote, priority, start, end):
    return ((priority == "required" or jd.strip() == quote)
            and not re.search(r"\bor\s*$", jd[:start], re.I)
            and not re.match(r"\s*(?:[-*•]\s*)?(?:or\b|preferred\b|equivalent experience\b)", jd[end:], re.I))

def cpp_foundation_assessment(jd, quote, priority, start, end, entries):
    topics = cpp_foundation_topics(quote)
    if not topics or not _mandatory_clause(jd, quote, priority, start, end):
        return None
    matched, citations = set(), []
    for item in entries:
        supported = set()
        for clause in re.split(r"[;.!?]|\b(?:but|whereas|while)\b", item["text"], flags=re.I):
            if not CPP_NAME.search(clause) or NEG.search(clause):
                continue
            if re.search(r"\b(?:plan(?:ned)? to|hope to|want to|will|intend to|observed|shadowed)\b", clause, re.I):
                continue
            clause = re.sub(r"^\s*(?:[-*•]\s*)?(?:(?:coursework|class project|personal project|internship)\s*:\s*)?(?:I\s+)?", "", clause, flags=re.I)
            if item["kind"] == "skill":
                supported.add("C++")
                continue
            if not (USAGE.match(clause) or re.match(r"(?:studied|learned|practiced|completed)\b", clause, re.I)):
                continue
            supported.add("C++")
            if re.search(r"\b(?:Python|Java(?:Script)?|TypeScript|Rust|Golang|Go)\b|\bC(?!\+\+)\b", clause, re.I):
                continue
            for topic in topics:
                if re.search(r"\b(?:" + CPP_TOPICS[topic] + r")\b", clause, re.I):
                    supported.add(topic)
        if supported - matched:
            citations.append(item)
            matched.update(supported)
    required = ("C++", *topics)
    missing = [name for name in required if name not in matched]
    verdict = "direct" if not missing else "confirm" if matched else "not_found"
    reason = {"direct":"已确认的 C++ 学习或实践经历覆盖了岗位列出的基础知识。",
              "confirm":"已找到 C++ 证据，部分基础知识还需核对。",
              "not_found":"已确认的简历正文中未找到这条 C++ 基础要求的证据。"}[verdict]
    row = dict(jd_text=quote, priority=priority, verdict=verdict, display_verdict=verdict, rule="cpp_foundation",
               reason=reason, matched=[name for name in required if name in matched], missing=missing, evidence=citations)
    if verdict == "confirm":
        row["confirmation"] = dict(gap="还缺少这些知识点的依据："+"、".join(missing)+"。",
                                   evidence_to_check="请核对课程、项目或工作经历中学习或使用这些 C++ 知识点的原句。")
    return row

def development_options(jd, quote, priority, start, end):
    proficiency = PROFICIENCY_REQUIREMENT.fullmatch(quote)
    if not (proficiency or LANGUAGE_REQUIREMENT.fullmatch(quote)):
        return ()
    if not _mandatory_clause(jd, quote, priority, start, end):
        return ()
    if proficiency:
        return tuple(LANGUAGE_NAMES[m.lower()] for m in re.findall(LANGUAGE_NAME, proficiency["options"], re.I))
    return ("C++", "Java")

def development_requirements(jd):
    if "proficiency in" in jd.lower() or re.search(EITHER_LANGUAGE, jd, re.I):
        for quote, priority, start, end in requirements(jd)[1]:
            options = development_options(jd, quote, priority, start, end)
            if options:
                yield quote, options

def development_requirement(jd):
    return next((quote for quote, _ in development_requirements(jd)), "")

def development_support(quote, options, entries):
    """Return the best language example and whether its required context is unresolved."""
    if PROFICIENCY_REQUIREMENT.fullmatch(quote):
        example = development_example(entries, options, require_source=True)
        if example:
            return example, False
        example = development_example(entries, options)
        return example, bool(example)
    return development_example(entries, options), False

EXPERIENCE_TYPES = {
    "实习": r"internships?|internship experience",
    "科研": r"(?:academic )?research(?: experience| assistantships?)?",
    "助教（TA）": r"TA(?:s| experience)?|teaching assistant(?:ships?| roles?| experience)?",
}
EXPERIENCE_TERM = "(?:" + "|".join(EXPERIENCE_TYPES.values()) + ")"
EXPERIENCE_LIST = EXPERIENCE_TERM + r"(?:(?:,\s*(?:and\s+)?|\s+and\s+)" + EXPERIENCE_TERM + ")*"
COUNT_POLICY = re.compile(
    rf"(?P<types>{EXPERIENCE_LIST})\s+(?P<decision>counts?|(?:do|does) not count|"
    r"(?:is|are) (?:not )?(?:counted|included|excluded))"
    r"(?: (?:towards?|in) (?:(?P<pair>either) requirement|"
    r"the (?P<named>[\w+# -]+?) experience requirement|"
    r"(?:this |the )?(?:experience |minimum )?requirement))?", re.I)
DURATION = re.compile(r"\b(?:years?|months?)\b", re.I)
INLINE_POLICY = re.compile(rf",\s*(including|excluding)\s+({EXPERIENCE_LIST})$", re.I)
SOURCE_CLAUSE = re.compile(r"\S.*?(?:;|\.(?=\s|$)|$)")


def _policy_targets(match, section_years, nearby, structured):
    if match["named"]:
        target = re.compile(_pattern(match["named"]), re.I)
        rows = [row for row in section_years if target.search(row[0])]
        return rows, len(rows) > 1
    if match["pair"]:
        if structured and len(nearby) == 2:
            return nearby, False
        return section_years, True
    return nearby, len(nearby) > 1


def _experience_policies(reqs, fmt):
    decisions, citations = {}, {}
    section_years, nearby = [], []
    last_section = None
    previous_was_year = False
    for req, _, start, _, section in reqs:
        if section != last_section:
            section_years, nearby = [], []
            last_section = section
        for source in SOURCE_CLAUSE.finditer(req):
            text = source[0]
            clause = text.rstrip(".;").rstrip()
            if DURATION.search(clause):
                if start not in decisions:
                    if not previous_was_year:
                        nearby = []
                    decisions[start] = {label: set() for label in EXPERIENCE_TYPES}
                    citations[start] = []
                    section_years.append((req, start))
                    nearby.append((req, start))
                previous_was_year = True
                suffix = INLINE_POLICY.search(clause)
                if not suffix:
                    continue
                targets, ambiguous = [(req, start)], False
                subjects = suffix[2]
                status = "可计入" if suffix[1].lower() == "including" else "不计入"
            else:
                previous_was_year = False
                match = COUNT_POLICY.fullmatch(clause)
                if match:
                    targets, ambiguous = _policy_targets(match, section_years, nearby, fmt == "structured")
                    subjects = match["types"]
                    decision = match["decision"].lower()
                    status = "不计入" if "not" in decision or "excluded" in decision else "可计入"
                    if decision.endswith("not excluded"):
                        status = "待核对"
                elif re.match(EXPERIENCE_LIST + r"\s+(?:(?:may|might|can)\s+count|counts?\s+(?:only|if))\b", clause, re.I):
                    targets, ambiguous = nearby, len(nearby) > 1
                    subjects, status = clause, "待核对"
                else:
                    nearby = []
                    continue
            citation = dict(jd_text=text, jd_start=start + source.start(), jd_end=start + source.end(),
                            candidates=[label for label, _ in targets] if ambiguous else [])
            for _, target_start in targets:
                citations[target_start].append(citation)
                for label, pattern in EXPERIENCE_TYPES.items():
                    if re.search(r"\b(?:" + pattern + r")\b", subjects, re.I):
                        decisions[target_start][label].add("待核对" if ambiguous else status)
    policies = {}
    for start, categories in decisions.items():
        summary = "；".join(label + "：" + (next(iter(values)) if len(values) == 1 else "待核对")
                           for label, values in categories.items())
        refs = citations[start]
        policies[start] = dict(summary=summary, quotes=[ref["jd_text"] for ref in refs], citations=refs)
    return policies


def _confirmation_guide(row):
    req = row["jd_text"]
    rule = row["rule"]
    if rule == "development_source":
        return ("这条经历没有说明是否来自课程、实习或个人项目。", "请核对项目背景，或向招聘方确认是否接受这段经历。")
    if rule == "manual_requirement":
        if re.search(r"\b(?:years?|months?)\b", req, re.I):
            return ("先核对 JD 对实习、科研和助教（TA）的计入口径，再核对累计时长。",
                    "口径待核对的经历请先查职位原文，必要时向招聘方确认。对可计入的经历查看起止年月，重叠月份只算一次。")
        if HARD.search(req):
            return (f"需要人工核实岗位门槛「{req}」。", "对照岗位原文逐项核实对应资格、条件或凭证。")
        if AMBIG.search(req):
            return (f"需弄清「{req}」中哪些条件可以替代。", "查看职位原文，找出适用的条件，再核对能支持该条件的经历原句。")
        return (f"「{req}」中条件的适用范围待核对。", "在职位原文中查看上下文，确认要求适用于哪项工作，再对照经历原句。")

    if rule in {"unparsed_scope", "unparsed_requirement", "extra_scope"}:
        return (f"「{req}」的具体要求尚未完全解析。", "先查看 JD 上下文确定具体要求，再找说明本人工作内容的原句。")

    missing = row["missing"]
    if "production" in missing or "production" in row["matched"]:
        tools = "、".join(sorted((set(missing) | set(row["matched"])) & TOOLS))
        subject = f"使用 {tools} " if tools else ""
        gap = f"缺少能说明本人在生产环境中{subject}做过什么的经历原句。"
        if row["evidence"][0]["kind"] == "skill":
            gap = "当前引用来自技能栏。" + gap
        other = sorted(set(missing) - TOOLS - {"production"})
        if other:
            gap += "这条要求还需核对「" + "、".join(other) + "」。"
        return (gap, f"若有这段经历，找出同一条项目或工作记录，说明生产系统是什么、本人{subject}完成了什么工作。")
    if missing:
        terms = "、".join(missing)
        return (f"所引原句还缺少「{terms}」的依据。", f"找一条能同时说明本人做了什么，以及如何用到「{terms}」的经历原句。")
    terms = "、".join(row["matched"])
    return (f"原句提到了「{terms}」，实际使用情况仍待核对。", "找一条项目或工作记录，说明本人承担的任务、用到的方法或工具。")


def _item(req, priority, rows, jd_format, *, development_options=(), example=None, source_unverified=False):
    needed = facets(req)
    # Validation itself entails the more general evaluation only on the evidence side.
    if "model validation" in needed and not re.search(r"\b(?:model evaluation|evaluate models)\b",req,re.I):
        needed.discard("model evaluation")
    unknown = set(re.findall(r"[a-z][a-z'-]+", TERM_PATTERN.sub(" ",req).lower())) - STOP
    tooling = bool(needed and needed <= TOOLS and not PRACTICE.search(req))
    def result(verdict, rule, reason, matches=(), item=None):
        row = dict(jd_text=req,priority=priority,verdict=verdict,rule=rule,reason=reason,
                    display_verdict="unparsed" if rule in {"unparsed_requirement", "unparsed_scope", "extra_scope"} else verdict,
                    matched=sorted(matches),missing=sorted(needed-set(matches)),
                    evidence=[] if item is None else [item])
        if verdict == "confirm":
            gap, evidence_to_check = _confirmation_guide(row)
            row["confirmation"] = {"gap": gap, "evidence_to_check": evidence_to_check}
        return row
    if development_options:
        if example:
            item, language = example
            needed = {language}
            if source_unverified:
                return result("confirm","development_source",f"有 {language} 开发经历，尚需核对经历类型。",needed,item)
            return result("direct","development_alternative",f"这条经历说明使用 {language} 进行开发，满足其中一项。",needed,item)
        needed = set()
        return result("not_found","development_alternative","已确认正文中未找到使用下列任一语言的实作经历："+"、".join(development_options)+"。")
    if HARD.search(req) or NEG.search(req) or AMBIG.search(req) or (jd_format=="flattened"
            and len(needed)>1 and not tooling and re.search(r"\band\b",req,re.I)):
        return result("confirm","manual_requirement","要求涉及门槛、否定或备选条件，请按原文核对。")
    if not needed:
        return result("confirm","unparsed_requirement","未能解析这条要求，保留原文供核对。")
    candidates = []
    for item, available in rows:
        line = item["text"]
        matches = available & needed
        if not matches:
            continue
        practiced = item["kind"] == "bullet" and bool(USAGE.search(line)) and not WEAK.search(line)
        # A failed deployment can show tool use, but cannot establish production experience.
        if "production" in needed and FAILED_DEPLOYMENT.search(line):
            practiced = False
        # Domain, action and production must come from the same evidence item.
        all_have = needed == matches
        if all_have and not unknown and (practiced or (tooling and item["kind"]=="skill")):
            return result("direct","same_evidence",
                "技能栏直接列出该工具，只支持熟悉程度。" if item["kind"]=="skill" else
                "同一条简历经历覆盖了识别出的要求。",matches,item)
        transfer = practiced and bool(matches & METHODS) and bool(needed-matches) \
            and needed-matches <= DOMAINS and not unknown
        if transfer:
            rank, verdict, rule, reason = 4,"transferable","method_only","方法可以迁移，但岗位要求的对象或行业没有直接证据。"
        elif practiced and all_have and unknown:
            rank, verdict, rule, reason = 3,"confirm","extra_scope","部分文字超出可核对的范围，请对照岗位和简历原句。"
        else:
            rank, verdict, rule, reason = 1,"confirm","partial_evidence","只找到部分证据；不能据此确认场景、经历或全部要求。"
        candidates.append((rank,len(matches),verdict,rule,reason,matches,item))
    if candidates:
        _,_,verdict,rule,reason,matches,item=max(candidates,key=lambda c:(c[0],c[1]))
        return result(verdict,rule,reason,matches,item)
    if unknown:
        return result("confirm","unparsed_scope","部分要求未能可靠解析，请对照 JD 原文。")
    return result("not_found","no_confirmed_evidence","已确认的简历里没有找到支持这条要求的证据。")

def compare(jd, resume, company=""):
    fmt, reqs, context = _requirement_rows(jd or "", company)
    confirmed = (resume.get("confirmed_text") or "") if resume.get("confirmed") is True else ""
    rev = hashlib.sha256(confirmed.encode()).hexdigest()[:16] if confirmed.strip() else None
    out = dict(jd_format=fmt, resume_rev=rev, truncated=False, items=[], context=context)
    if not rev:
        return dict(out,status="needs_resume")
    if not reqs:
        return dict(out,status="no_requirements")
    entries = evidence(confirmed)
    rows=[(item, facets(item["text"])) for item in entries if not NEG.search(item["text"])]
    policies = _experience_policies(reqs, fmt)
    # Fold only a complete, cited row into its year requirement. Identical text
    # elsewhere and rows containing additional qualifications remain visible.
    cited_spans = {(ref["jd_start"], ref["jd_end"])
                   for policy in policies.values() for ref in policy["citations"]}
    for req, priority, start, end, _ in reqs:
        if start not in policies and (start, end) in cited_spans:
            continue
        options = development_options(jd,req,priority,start,end)
        example, source_unverified = development_support(req, options, entries) if options else (None, False)
        item = cpp_foundation_assessment(jd, req, priority, start, end, entries) or _item(
            req, priority, rows, fmt, development_options=options, example=example, source_unverified=source_unverified)
        if item["rule"] == "manual_requirement" and start in policies:
            item["confirmation"]["experience_policy"] = policies[start]
        item.update(jd_start=start, jd_end=end)
        out["items"].append(item)
    order={"required":0,"responsibility":1,"unknown":1,"preferred":2}
    out["items"].sort(key=lambda item:order[item["priority"]])
    return dict(out,status="ready")
