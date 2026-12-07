"""Resolve resume-search hits against public employer postings."""
import html
import json
import re
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
from xml.etree import ElementTree as ET

DOMAINS = ("jobs.smartrecruiters.com", "apply.workable.com", "jobs.personio.de", "jobs.personio.com")
PROVIDERS = {"smartrecruiters", "workable", "personio"}
TENANT = r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,78}[A-Za-z0-9])?"


def identity(url):
    host = url.netloc.lower()
    path = url.path.rstrip("/")
    if host == DOMAINS[0]:
        match = re.fullmatch(r"/(" + TENANT + r")/([0-9]{1,20})(?:-[^/]*)?", path)
        if match:
            return "smartrecruiters", match[1], match[2]
    elif host == DOMAINS[1]:
        match = re.fullmatch(r"/(" + TENANT + r")/j/([A-Za-z0-9]{1,32})(?:/apply)?", path)
        if match:
            return "workable", match[1].lower(), match[2].upper()
    elif re.fullmatch(TENANT + r"\.jobs\.personio\.(de|com)", host):
        match = re.fullmatch(r"/job/([0-9]{1,20})", path)
        if match:
            return "personio", host, match[1]
    return None


def fetch(url):
    req = Request(url, headers={"User-Agent": "CareerOps/1.0 public job discovery"})
    with urlopen(req, timeout=12) as response:
        limit = 48 * 1024 * 1024
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError("Public board response exceeds size limit")
    return data


def plain(value):
    value = re.sub(r"</(?:p|div|li|h[1-6])>|<br\s*/?>", "\n", value or "", flags=re.I)
    return html.unescape(re.sub(r"<[^>]+>", "", value)).strip()


def record(job_id, company, title, location, url, parts, published, employment, workplace=""):
    return dict(id=job_id, company=company, title=title or "", location=location,
                url=url, description="\n".join(text for part in parts if (text := plain(part))),
                published=published or "", employment=(employment or "").lower(),workplace=workplace or "")


def load(provider, tenant, ids):
    """Only return postings matching links found in this search. SmartRecruiters uses single IDs."""
    if provider == "smartrecruiters":
        job_id, = ids
        if not re.fullmatch(TENANT, tenant) or not re.fullmatch(r"[0-9]{1,20}", job_id):
            raise ValueError("Invalid public posting ID")
        j = json.loads(fetch(f"https://api.smartrecruiters.com/v1/companies/{tenant}/postings/{job_id}"))
        url = j.get("postingUrl") or ""
        page = urlsplit(url)
        key = identity(page)
        if (j.get("active") is not True or j.get("visibility") != "PUBLIC" or
                str(j.get("id")) != job_id or page.scheme != "https" or not key
                or (key[0], key[1].casefold(), key[2]) != (provider, tenant.casefold(), job_id)):
            return []
        sections = j.get("jobAd", {}).get("sections", {})
        loc = j.get("location") or {}
        qualifications = plain((sections.get("qualifications") or {}).get("text"))
        parts = []
        for key, heading in (("jobDescription", ""), ("qualifications", "Qualifications:"),
                             ("additionalInformation", "Additional information:")):
            content = (sections.get(key) or {}).get("text")
            if content:
                parts.extend((heading, content))
        job = record(job_id, j.get("company", {}).get("name") or tenant, j.get("name"),
                       loc.get("fullLocation") or ", ".join(filter(None, (loc.get("city"), loc.get("region"), loc.get("country")))),
                       url, parts, j.get("releasedDate"), (j.get("typeOfEmployment") or {}).get("label"),"remote" if loc.get("remote") is True else "")
        return [dict(job, qualifications=qualifications)]
    if provider == "workable":
        if not re.fullmatch(TENANT, tenant):
            raise ValueError("Invalid public tenant")
        board = json.loads(fetch(f"https://www.workable.com/api/accounts/{tenant}?details=true"))
        jobs = []
        for j in board["jobs"]:
            code = str(j.get("shortcode") or "").upper()
            if code not in ids:
                continue
            places = [", ".join(filter(None, (loc.get("city"), loc.get("region") or loc.get("state"),
                                               loc.get("country") or loc.get("countryName"))))
                      for loc in (j.get("locations") or []) if isinstance(loc, dict)]
            places.append(", ".join(filter(None, (j.get("city"), j.get("state"), j.get("country")))))
            jobs.append(record(code, board.get("name") or tenant, j.get("title"),
                               " / ".join(dict.fromkeys(filter(None, places))),
                               f"https://apply.workable.com/{tenant}/j/{code}/",
                               [j.get("description"), j.get("requirements")],
                               j.get("published_on"), j.get("employment_type"),j.get("workplace_type") or ("remote" if j.get("remote") is True else "")))
        return jobs
    if provider != "personio" or not re.fullmatch(TENANT + r"\.jobs\.personio\.(de|com)", tenant):
        raise ValueError("Unknown posting source")
    payload = fetch(f"https://{tenant}/xml?language=en")
    if b"<!DOCTYPE" in payload.upper() or b"<!ENTITY" in payload.upper():
        raise ValueError("Unsupported feed declaration")
    try:
        root = ET.fromstring(payload)
    except ET.ParseError as error:
        raise ValueError("Invalid Personio feed") from error
    if root.tag != "workzag-jobs":
        raise ValueError("Unexpected Personio feed")
    jobs = []
    for position in root.findall("position"):
        job_id = position.findtext("id")
        if job_id not in ids:
            continue
        parts = [piece for section in position.findall("./jobDescriptions/jobDescription") if section.findtext("value")
                 for piece in (section.findtext("name"), section.findtext("value"))]
        jobs.append(record(job_id, position.findtext("subcompany") or tenant.split(".")[0],
                           position.findtext("name"), position.findtext("office") or "",
                           f"https://{tenant}/job/{job_id}", parts, position.findtext("createdAt"),
                           position.findtext("schedule")))
    return jobs
