import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import career
import public_postings
import resume_evidence
import resume_search
import workday_public
from test_public_postings import smart_post
from test_workday_public import PAYLOAD, URL


REQUIREMENT = "Experience with TypeScript."
TAIL = "Required qualifications: " + REQUIREMENT
INTRO = "Fictional engineering team 🛰 " * 680 + "."
HTML = f"<p>{INTRO}</p><p>{TAIL}</p>"
TITLE = "Backend Engineer"
TOKEN = "fiction"
UUID = "00000000-0000-4000-8000-000000000001"


def board_row(provider):
    if provider.startswith("greenhouse"):
        host = "boards.eu.greenhouse.io" if provider.endswith("-eu") else "boards.greenhouse.io"
        return dict(title=TITLE, id=123, content=HTML,
                    absolute_url=f"https://{host}/{TOKEN}/jobs/123")
    if provider == "ashby":
        return dict(title=TITLE, descriptionPlain=INTRO+"\n"+TAIL,
                    jobUrl=f"https://jobs.ashbyhq.com/{TOKEN}/{UUID}")
    host = "jobs.eu.lever.co" if provider.endswith("-eu") else "jobs.lever.co"
    return dict(text=TITLE, id=UUID, hostedUrl=f"https://{host}/{TOKEN}/{UUID}",
                descriptionPlain=INTRO, lists=[dict(content=f"<li>{TAIL}</li>")])


class LongPostingTests(unittest.TestCase):
    def check_requirement(self, job):
        text = job["description"]
        self.assertGreaterEqual(text.find(REQUIREMENT), 18000,
                                f"tail requirement missing or misplaced in {len(text)} characters")
        result = resume_evidence.compare(text, dict(confirmed=True, confirmed_text="- Built an app using TypeScript."))
        row, = [r for r in result["items"] if r["jd_text"] == REQUIREMENT]
        self.assertEqual((row["priority"], row["verdict"]), ("required", "direct"))
        self.assertEqual(row["jd_start"], text.index(REQUIREMENT))
        self.assertEqual(text[row["jd_start"]:row["jd_end"]], REQUIREMENT)

    def test_discovery_board_descriptions(self):
        for provider in ("greenhouse", "greenhouse-eu", "ashby", "lever", "lever-eu"):
            with self.subTest(provider=provider):
                jobs = [board_row(provider)]
                feed = jobs if provider.startswith("lever") else dict(jobs=jobs)
                responses = [io.BytesIO(json.dumps(feed, ensure_ascii=False).encode())]
                if provider.startswith("greenhouse"):
                    responses.append(io.BytesIO(b'{"name":"Fiction"}'))
                with patch.object(resume_search, "urlopen", side_effect=responses):
                    name, rows = resume_search.board(provider, TOKEN)
                self.check_requirement(resume_search.job_from(provider, TOKEN, name, rows[0]))

    def test_refetch_replaces_previously_shortened_description(self):
        resume = dict(confirmed=True, confirmed_text="- Built a backend app using TypeScript.")
        lead = ("ashby", TOKEN, UUID)
        posting = board_row("ashby")
        with tempfile.TemporaryDirectory() as temp, patch.multiple(career, ROOT=Path(temp),
                DATA=Path(temp)/"data", OUT=Path(temp)/"out"), patch.object(resume_search.resume_library, "stored", return_value=resume):
            for description in (posting["descriptionPlain"][:18000], posting["descriptionPlain"]):
                resume_search.run(resume, key="fixture", finder=lambda q,k: [lead],
                                  loader=lambda a,t: ("Fiction", [dict(posting, descriptionPlain=description)]),
                                  direction="backend")
            jobs, _ = resume_search.dashboard()
            job, = jobs
            self.check_requirement(job)
            self.assertEqual(job["direct_requirements"], 1)

    def test_fixed_boards_as_control(self):
        for provider in career.ENDPOINTS:
            board = dict(company="Fiction", ats=provider, token=TOKEN)
            feed = json.dumps(dict(jobs=[board_row(provider)])).encode()
            rules = dict(lanes={"Other":{"include":[TITLE]}})
            with self.subTest(provider=provider), patch.object(career, "urlopen", return_value=io.BytesIO(feed)):
                job, = career.read_board(board, rules)
                self.check_requirement(job)

    def test_other_discovery_sources(self):
        smart = smart_post(jobAd={"sections":{"jobDescription":{"text":INTRO}, "qualifications":{"text":TAIL}}})
        workable = json.dumps({"jobs":[dict(shortcode="ABC", title=TITLE, description=INTRO, requirements=TAIL)]}).encode()
        personio = (f"<workzag-jobs><position><id>123</id><name>{TITLE}</name><jobDescriptions>"
                    f"<jobDescription><value>{INTRO}</value></jobDescription>"
                    f"<jobDescription><value>{TAIL}</value></jobDescription>"
                    "</jobDescriptions></position></workzag-jobs>").encode()
        for provider, tenant, job_id, feed in (("smartrecruiters","FictionCo","123",smart),
                                               ("workable",TOKEN,"ABC",workable),
                                               ("personio",TOKEN+".jobs.personio.de","123",personio)):
            with self.subTest(provider=provider), patch.object(public_postings, "urlopen", return_value=io.BytesIO(feed)):
                job, = public_postings.load(provider, tenant, {job_id})
                self.check_requirement(job)
        with self.subTest(provider="workday"):
            html = '<script type="application/ld+json">'+json.dumps(dict(PAYLOAD,description=HTML),ensure_ascii=False)+"</script>"
            response = io.BytesIO(html.encode())
            response.geturl = lambda: URL
            with patch.object(workday_public, "build_opener") as opener:
                opener.return_value.open.return_value = response
                self.check_requirement(workday_public.read(workday_public.parse_url(URL)))
