"""Read structured data from public Workday job detail pages, without signing in."""
import datetime as dt
import json
import re
from html.parser import HTMLParser
from urllib.parse import quote, unquote, urlsplit
from urllib.request import Request, urlopen, build_opener, HTTPRedirectHandler

from career import clean

HOST=re.compile(r"[a-z0-9][a-z0-9-]{0,62}\.wd[0-9]{1,3}\.myworkdayjobs\.com\Z",re.I)
SEG=re.compile(r"[\w .,@()'&+!-]{1,320}\Z")
LOCALE=re.compile(r"[a-z]{2}(?:-[A-Z]{2})?\Z")
REQ=re.compile(r"(?:_|--)([A-Za-z0-9][A-Za-z0-9-]{1,65}\d(?:-\d+)?)\Z")
EXPIRED=re.compile(r'no longer accepting|position (?:has been filled|is closed)',re.I)

def parse_url(url):
    if not isinstance(url,str) or len(url)>1800: return None
    try: p=urlsplit(url)
    except ValueError: return None
    if p.scheme!="https" or not HOST.fullmatch(p.netloc): return None
    parts=[unquote(s) for s in p.path.strip("/").split("/")]
    if len(parts)>4 and LOCALE.fullmatch(parts[0]): offset=1
    elif len(parts)>3 and LOCALE.fullmatch(parts[0]) and parts[2:3]==["job"]: offset=1
    else: offset=0
    rest=parts[offset:]
    if len(rest) not in (3,4) or rest[1]!="job" or not all(SEG.fullmatch(x) and x not in (".","..") for x in parts):
        return None
    req=REQ.search(parts[-1])
    return p.netloc.lower(),tuple(parts),req.group(1) if req else ""

def canonical(parsed):
    host,parts,_=parsed
    return "https://"+host+"/"+"/".join(quote(x,safe="-._~") for x in parts)

class JobHTML(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.snippets=[]; self.active=None
    def handle_starttag(self,tag,attrs):
        if tag=="script" and dict(attrs).get("type","").lower()=="application/ld+json":
            self.active=[]
    def handle_data(self,value):
        if self.active is not None: self.active.append(value)
    def handle_endtag(self,tag):
        if tag=="script" and self.active is not None:
            self.snippets.append("".join(self.active)); self.active=None

def nodes(value):
    if isinstance(value,list):
        for x in value: yield from nodes(x)
    elif isinstance(value,dict):
        yield value
        if "@graph" in value: yield from nodes(value["@graph"])

def from_html(parsed,html,today=None):
    parser=JobHTML();parser.feed(html)
    today=today or dt.date.today()
    for s in parser.snippets:
        try: data=json.loads(s)
        except ValueError: continue
        for x in nodes(data):
            typ=x.get("@type")
            if typ!="JobPosting" and not (isinstance(typ,list) and "JobPosting" in typ): continue
            title=x.get("title")
            desc=clean(x.get("description") if isinstance(x.get("description"),str) else "")
            org=x.get("hiringOrganization") or {}
            who=org.get("name") if isinstance(org,dict) else ""
            ident=x.get("identifier")
            req=ident.get("value") if isinstance(ident,dict) else ""
            req=str(req or parsed[2]).strip()
            if parsed[2] and req.casefold() != parsed[2].casefold(): continue
            if not isinstance(title,str) or not title.strip() or not isinstance(who,str) or not who.strip() or not req or not desc or EXPIRED.search(desc): continue
            until=x.get("validThrough")
            if until:
                try:
                    if dt.date.fromisoformat(str(until)[:10])<today: continue
                except ValueError: continue
            places=x.get("jobLocation") or []
            if isinstance(places,dict): places=[places]
            locations=[]
            for place in places if isinstance(places,list) else []:
                a=place.get("address",{}) if isinstance(place,dict) else {}
                if isinstance(a,dict):
                    country=a.get("addressCountry")
                    if isinstance(country,dict): country=country.get("name")
                    locations.append(", ".join(str(v) for v in (a.get("addressLocality"),a.get("addressRegion"),country) if v))
            loc=" / ".join(dict.fromkeys(z for z in locations if z))
            if not loc:
                loc=parsed[1][-2].replace("-"," ") if len(parsed[1])>=4 and parsed[1][-2]!="job" else ""
            return dict(id=req,company=who,title=title,location=loc,url=canonical(parsed),
                        description=desc,published=str(x.get("datePosted") or ""),source="resume-discovery",ats="workday",
                        board_token=parsed[0],employment=x.get("employmentType") or "",
                        workplace="remote" if x.get("jobLocationType")=="TELECOMMUTE" else "")
    return None

class SameTenantRedirect(HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        a,b=parse_url(req.full_url),parse_url(newurl)
        if not a or not b or a[0]!=b[0]: return None
        # Only same tenant and exact posting path, optionally adding a locale.
        a_parts=a[1][1:] if len(a[1])>3 and a[1][2]=="job" else a[1]
        b_parts=b[1][1:] if len(b[1])>3 and b[1][2]=="job" else b[1]
        if a_parts!=b_parts: return None
        return super().redirect_request(req,fp,code,msg,headers,canonical(b))

def read(parsed):
    op=build_opener(SameTenantRedirect())
    req=Request(canonical(parsed),headers={"Accept":"text/html","User-Agent":"CareerOps/1.0 public job discovery"})
    with op.open(req,timeout=10) as r:
        real=parse_url(r.geturl())
        if not real: return None
        return from_html(real,r.read(1_500_000).decode("utf-8",errors="replace"))
