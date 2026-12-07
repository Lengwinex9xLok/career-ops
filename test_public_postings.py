import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import career
import demo
import public_postings
import resume_search as search


SMART = "https://jobs.smartrecruiters.com/FictionCo/123-marker"
WORKABLE = "https://apply.workable.com/fictionco/j/ABC123/"
PERSONIO = "https://fictionco.jobs.personio.de/job/456"


def smart_post(**changes):
    row = dict(id="123", name="UX Designer", active=True, visibility="PUBLIC", postingUrl=SMART,
               company={"name": "Fiction Design"}, location={"fullLocation": "Boston, MA"},
               typeOfEmployment={"label": "Full-time"},
               jobAd={"sections": {"qualifications": {"text": "<p>Figma and wireframe design systems.</p>"}}})
    return json.dumps(row | changes).encode()


def workable_feed():
    def job(code):
        return dict(shortcode=code, title="UX Designer", description="<p>Figma and user research.</p>",
                    country="United States", employment_type="Full-time")
    return json.dumps(dict(name="Fiction Product", jobs=[job("ABC123"), job("UNSEARCHED")])).encode()


PERSONIO_FEED = b"""<workzag-jobs><position><id>456</id><name>UX Designer</name>
<office>Seattle, WA</office><schedule>full-time</schedule><jobDescriptions><jobDescription>
<name>Requirements</name><value>Figma and usability testing.</value>
</jobDescription></jobDescriptions></position></workzag-jobs>"""


class PublicPostingTests(unittest.TestCase):
    def test_cs_masters_qualification_in_search_and_cached_results(self):
        quote = "Masters in computer science."
        duties = "Responsibilities:\nBuild web interfaces in JavaScript and Python."
        feed = smart_post(name="Software Engineer", jobAd={"sections":{
            "jobDescription":{"text":duties}, "qualifications":{"text":quote}}})
        resume = dict(confirmed=True, confirmed_text="Education: BS Computer Science, May 2024.\nBuilt Python APIs.")
        with tempfile.TemporaryDirectory() as folder, patch.multiple(career, ROOT=Path(folder),
                DATA=Path(folder)/"data", OUT=Path(folder)/"out"), patch.object(public_postings, "fetch", return_value=feed):
            career.save(career.DATA/"my_resume.json", resume)
            search.run(resume, key="fixture", direction="software", finder=lambda q,k:[search.identity(SMART)])
            page = demo.listing()
            self.assertEqual([j["id"] for j in page["jobs"]], [])
            job, = page["discovery"]["education_review"]
            self.assertEqual(job["routing_quote"], quote)
            _, requirements, _ = search.resume_evidence.requirements(job["description"])
            self.assertEqual([p for q,p,_,_ in requirements if q == quote], ["unknown"])
            self.assertEqual(page["discovery"]["diagnostics"]["qualified"], 0)
            legacy = search.read_state()
            legacy.pop("education_review")
            legacy["jobs"] = [dict(job, description=duties+"\n"+quote)]
            legacy["jobs"][0].pop("routing_quote")
            legacy["jobs"][0].pop("qualifications")
            legacy["diagnostics"].update(qualified=1, rejected={})
            career.save(career.OUT/"resume_discovery.json", legacy)
            page = demo.listing()
            self.assertEqual(page["jobs"], [])
            self.assertEqual(page["discovery"]["education_review"][0]["routing_quote"], quote)
            self.assertEqual(page["discovery"]["diagnostics"]["qualified"], 0)

    def test_masters_review_uses_qualification_and_confirmed_degree(self):
        quote = "Masters in computer science."
        for line, expected in (
            ("BS in Computer Science, May 2024", True), ("M.S. in Computer Science, May 2024", False),
            ("Education: MSc Computer Science", False), ("MS in Physics, May 2024", True),
            ("MS in Computer Science (expected May 2028)", True),
            ("MS in Computer Science (not completed)", True),
            ("Mentored graduates with a master's in computer science.", True),
        ):
            with self.subTest(line=line):
                self.assertEqual(search.lacks_cs_masters_evidence(dict(confirmed=True, confirmed_text=line)), expected)
        self.assertFalse(search.lacks_cs_masters_evidence(dict(confirmed=False, text="BS Computer Science")))
        for qualifications in ("Preferred qualifications:\n"+quote, "Bachelor’s or Master's degree in Computer Science.",
                               quote+"\nOr equivalent practical experience.", "Bachelor's degree or\n"+quote,
                               "Master's degree in Computer Science preferred.", ""):
            with self.subTest(qualifications=qualifications):
                self.assertFalse(search.cs_masters_quote(dict(description=quote, qualifications=qualifications)))
        self.assertEqual(search.cs_masters_quote(dict(qualifications="Master’s degree in Computer Science is required.")),
                         "Master’s degree in Computer Science is required.")

    def test_matching_title_with_unrelated_duties_is_identified(self):
        resume = "Used Python and SQL for actuarial reserving and IBNR analysis."
        job = dict(id="I1", company="Synthetic", location="Boston, MA", title="Actuarial Analyst")
        for duties, title_only in (
            ("Make cold calls and sell event sponsorship packages.", True),
            ("Review actuarial reserving estimates and IBNR triangles.", False),
        ):
            with self.subTest(duties=duties):
                result = search.matched(dict(job, description=duties), search.tracks(resume),
                                        resume, {"lanes": {}}, [])
                self.assertEqual(result["title_only_match"], title_only)

    def test_public_feed_can_contain_placeholders_or_general_applications(self):
        resume = "Designed a Figma design system, wireframes and usability testing."
        tracks = search.tracks(resume)
        rules = {"lanes": {}, "hide_generic_tech": False}
        for title, desc, expected in (
            ("UX Designer [Sharin - Test]", "Figma design system requirements\nTEST\nTEST\nTEST", False),
            ("UX Designer - Test Posting", "Figma and usability testing.", False),
            ("Talent Pool: UX Designer", "Figma and usability testing.", False),
            ("UX Designer", "Use Figma to test user flows and plan usability testing.", True),
        ):
            with self.subTest(title=title):
                job = dict(id="P1", company="Example", location="Boston, MA", title=title, description=desc)
                match = search.matched(job, tracks, resume, rules, [])
                main, groups = search.group_listings([match] if match else [], career.prefs.DEFAULT)
                self.assertEqual(bool(main), expected)
                self.assertEqual(bool(groups["talent_pool"]), title.startswith("Talent Pool:"))

    def test_discover_from_resume_without_configured_employers(self):
        links = [SMART, WORKABLE, PERSONIO]
        fetched = []
        queries = []

        def finder(query, key):
            self.assertNotIn("PrivateName", query)
            queries.append(query)
            return [search.identity(url) for url in links]

        def fetch(url):
            fetched.append(url)
            return {
                "https://api.smartrecruiters.com/v1/companies/FictionCo/postings/123": smart_post(),
                "https://www.workable.com/api/accounts/fictionco?details=true": workable_feed(),
                "https://fictionco.jobs.personio.de/xml?language=en": PERSONIO_FEED,
            }[url]

        with tempfile.TemporaryDirectory() as folder, patch.multiple(career, ROOT=Path(folder),
                DATA=Path(folder)/"data", OUT=Path(folder)/"out"), patch.object(public_postings, "fetch", fetch):
            for text, expected in [("PrivateName used Figma for usability testing and wireframes.", 3),
                                   ("PrivateName uses actuarial reserving and IBNR.", 0)]:
                resume = {"confirmed_text": text}
                queries.clear()
                with patch.object(search.resume_library, "stored", return_value=resume):
                    search.run(resume, key="fiction", finder=finder)
                    jobs, state = search.dashboard()
                    self.assertEqual(len(jobs), expected)
                    self.assertTrue(any(("ux designer" if expected else "actuarial analyst") in q for q in queries))
                    if jobs:
                        self.assertEqual({j["id"] for j in jobs}, {"123", "ABC123", "456"})
                        self.assertEqual(set(state["diagnostics"]["candidates_by_source"]), public_postings.PROVIDERS)
                        self.assertTrue(all(j["description"] and j["verified_at"] for j in jobs))
                    else:
                        listing = demo.listing()
                        self.assertEqual(listing["jobs"], [])
                        self.assertFalse(listing["sample"])
        self.assertEqual(len(fetched), 6)

    def test_inactive_or_mismatched_detail_is_not_verified(self):
        for changes in ({"active": False}, {"visibility":"INTERNAL"}, {"id":"999"},
                        {"postingUrl": SMART.replace("FictionCo", "DifferentCo")}):
            with self.subTest(changes=changes), patch.object(public_postings, "fetch", return_value=smart_post(**changes)):
                self.assertEqual(public_postings.load("smartrecruiters", "FictionCo", {"123"}), [])

    def test_source_links_and_targeted_queries(self):
        self.assertEqual(search.identity(WORKABLE+"apply?tracking=1"), ("workable", "fictionco", "ABC123"))
        self.assertEqual(search.identity(PERSONIO.replace(".de/", ".com/")),
                         ("personio", "fictionco.jobs.personio.com", "456"))
        for url in (SMART.replace(".com/", ".com.invalid/"), WORKABLE.replace("https:", "http:"),
                    WORKABLE.replace(".com/", ".com@elsewhere.test/"), PERSONIO+"/apply",
                    "https://apply.workable.com/j/ABC123/"):
            self.assertIsNone(search.identity(url), url)
        plan = search.make_queries(search.tracks("Figma and usability testing"), "Figma and usability testing")
        self.assertLessEqual(len(plan), 10)
        with patch.object(search, "public_json", return_value={"results":[]}) as called:
            for _, query in plan:
                search.search(query, "fixture")
                domains = called.call_args.args[1]["include_domains"]
                if " site:" in query:
                    self.assertEqual(domains, [query.rsplit(" site:", 1)[1]])
                else:
                    self.assertTrue(set(public_postings.DOMAINS).issubset(domains))
