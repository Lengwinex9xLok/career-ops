import base64
import io
import json
import tempfile
import threading
import unittest
import zipfile
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from unittest.mock import patch

import career
import demo
import resume_search as rs

def docx(lines):
    stream=io.BytesIO()
    with zipfile.ZipFile(stream,"w") as z:
        z.writestr("[Content_Types].xml","<Types/>")
        ns="http://schemas.openxmlformats.org/wordprocessingml/2006/main"
        paras="".join(f"<w:p><w:r><w:t>{x}</w:t></w:r></w:p>" for x in lines)
        z.writestr("word/document.xml",f'<w:document xmlns:w="{ns}"><w:body>{paras}</w:body></w:document>')
    return base64.b64encode(stream.getvalue()).decode()

class SearchFlow(unittest.TestCase):
    def test_cpp_foundation_topic_evidence_and_scope(self):
        ev = rs.resume_evidence
        quote = "Solid foundation in C++, including memory management and pointers."
        def compare(jd, text):
            return ev.compare(jd, dict(confirmed=True, confirmed_text=text))["items"]
        jd = "Qualifications:\n" + quote
        for text, missing in (
            ("Skills: C++, memory management, pointers", ["memory management", "pointers"]),
            ("Built a C++ parser.\nStudied memory management and pointers in C.", ["memory management", "pointers"]),
            ("Built a tool in C++ and used pointers in Go.", ["memory management", "pointers"]),
            ("Studied C++ pointers.\nI have not studied C++ memory management.", ["memory management"]),
        ):
            with self.subTest(text=text):
                item, = compare(jd, text)
                self.assertEqual(item["verdict"], "confirm")
                self.assertEqual(item["missing"], missing)
        item, = compare(jd, "Studied memory management in C++17.\nUsed smart pointers in C++.")
        self.assertEqual(item["verdict"], "direct")
        self.assertEqual([e["line_id"] for e in item["evidence"]], [1, 2])
        for jd in ("Nice to have:\n"+quote, "Your work will include:\n"+quote, "Our tech stack:\n"+quote,
                   "Qualifications:\n"+quote+"\nor equivalent experience.",
                   "Qualifications:\nSolid foundation in C++, including memory management or pointers."):
            with self.subTest(jd=jd):
                self.assertFalse(any(i["rule"] == "cpp_foundation" for i in compare(jd, "Built Python apps.")))
                jobs = [dict(title="Engineer", description=jd)]
                main, _ = rs.group_listings(jobs, {"years":2}, resume=dict(confirmed=True,confirmed_text="Built Python apps."))
                self.assertEqual(main, jobs)

    def test_cpp_foundation_in_search_and_cached_results(self):
        quote = ("Solid foundation in C++, including memory management, references and pointers, "
                 "the standard library, and basic object-oriented and generic programming.")
        jd = "What You'll Do:\nWrite Python tests.\nWhat We're Looking For:\n" + quote
        posting = dict(id="41", title="Software Engineer", content=jd, location={"name":"United States"},
                       absolute_url="https://job-boards.greenhouse.io/fiction/jobs/41")
        for line, verdict in (
            ("Built Python APIs.", "not_found"),
            ("Built a parser in C++.", "confirm"),
            ("Coursework: Studied C++ memory management, references, pointers, the standard library, "
             "object-oriented programming and generic programming.", "direct"),
        ):
            with self.subTest(line=line), tempfile.TemporaryDirectory() as folder, patch.multiple(
                    career, ROOT=Path(folder), DATA=Path(folder)/"data", OUT=Path(folder)/"out"):
                row = dict(confirmed=True, confirmed_text="Software engineer\nBuilt Python test tools.\n"+line)
                career.save(career.DATA/"my_resume.json", row)
                rs.run(row, key="fixture", direction="software", finder=lambda q,k:[("greenhouse","fiction","41")],
                       loader=lambda ats,tenant:("Fiction", [posting]))
                page = demo.listing()
                self.assertEqual([j["id"] for j in page["jobs"]], ["41"] if verdict=="direct" else [])
                req, = [i for i in rs.resume_evidence.compare(jd,row)["items"] if i["jd_text"]==quote]
                self.assertEqual(req["verdict"], verdict)
                self.assertEqual(jd[req["jd_start"]:req["jd_end"]], quote)
                if verdict == "direct":
                    self.assertEqual(req["missing"], [])
                    self.assertEqual(req["evidence"][0]["line_id"], 3)
                    continue
                held, = page["discovery"]["language_review"]
                self.assertEqual(held["routing_quote"], quote)
                self.assertIn("memory management", req["missing"])
                self.assertEqual(held["missing_topics"], req["missing"])
                old = rs.read_state()
                old["jobs"], old["language_review"] = [dict(held)], []
                for field in ("missing_topics","routing_quote"):
                    old["jobs"][0].pop(field)
                old["diagnostics"]["qualified"] = 1
                career.save(career.OUT/"resume_discovery.json",old)
                cached = demo.listing()
                self.assertEqual(cached["jobs"], [])
                self.assertEqual(cached["discovery"]["language_review"][0]["missing_topics"], req["missing"])

    def test_proficiency_list_evidence_boundaries(self):
        ev = rs.resume_evidence
        quote = "Proficiency in C, Rust, or Go demonstrated through classes, internships, or personal projects."
        jd = "Qualifications:\n" + quote
        for text, verdict in (
                ("Coursework\n- Implemented a parser in C.", "direct"),
                ("During my internship, I wrote a storage tool in Rust.", "direct"),
                ("Experience\nSoftware Engineering Intern\n- Built a cache in Go.", "direct"),
                ("Personal project: Wrote a database in Golang.", "direct"),
                ("Coursework\n- Developed Rust-based storage tools.", "direct"),
                ("Personal projects\n- Built a cache in C++.\n- Built a database in Go.", "direct"),
                ("Personal projects\n- Built a cache in C++.", "not_found"),
                ("Personal projects\n- Built a cache in C#.", "not_found"),
                ("Personal projects\n- Built a Go-to-market dashboard.", "not_found"),
                ("Skills: C, Rust, Go.\nCoursework\n- Built a cache in Python.", "not_found"),
                ("Coursework\n- Studied Rust syntax.", "not_found"),
                ("Experience\n- Built a cache in Go.", "confirm"),
                ("Experience\n- Wrote a class in C.", "confirm")):
            with self.subTest(text=text):
                profile = dict(confirmed=True, confirmed_text=text)
                item, = ev.compare(jd, profile)["items"]
                self.assertEqual(item["verdict"], verdict)
                main, _ = rs.group_listings([dict(title="Software Engineer",description=jd)], career.prefs.DEFAULT, resume=profile)
                self.assertEqual(bool(main), verdict == "direct")
                self.assertEqual(jd[item["jd_start"]:item["jd_end"]],quote)
        for header in ("Preferred qualifications", "Responsibilities", "Our tech stack"):
            with self.subTest(header=header):
                self.assertFalse(ev.development_requirement(header+":\n"+quote))
        # Knowing an option for one requirement cannot clear another requirement in the same JD.
        pair = "Experience developing with C++ or Java."
        job = dict(title="Software Engineer", description=jd+"\nRequired qualifications:\n"+pair)
        _, groups = rs.group_listings([job], career.prefs.DEFAULT,
                                      resume=dict(confirmed=True, confirmed_text="Coursework\n- Built a cache in Go."))
        self.assertEqual(groups["language_review"][0]["routing_quote"], pair)

    def test_proficiency_options_in_search_and_cached_results(self):
        quote = "Proficiency in C, C++, Rust, Java, or Go demonstrated through classes, internships, or personal projects"
        jd = ("Our tech stack:\nC and Rust.\nResponsibilities:\nDevelop storage tools using C, Rust, and Python.\n"
              "What we're looking for:\n- " + quote)
        posting = dict(id="31", title="Software Engineer", content=jd, location={"name":"United States"},
                       absolute_url="https://job-boards.greenhouse.io/fiction/jobs/31")
        for language in ("Python", "C", "C++", "Rust", "Java", "Go"):
            with self.subTest(language=language), tempfile.TemporaryDirectory() as folder, patch.multiple(
                    career, ROOT=Path(folder), DATA=Path(folder)/"data", OUT=Path(folder)/"out"):
                resume = dict(confirmed=True, confirmed_text=f"Software engineer\nPersonal projects\n- Built a storage index in {language}.")
                career.save(career.DATA/"my_resume.json", resume)
                rs.run(resume, key="fixture", direction="software", finder=lambda q,k:[("greenhouse","fiction","31")],
                       loader=lambda ats,tenant:("Fiction", [posting]))
                page = demo.listing()
                supported = language != "Python"
                self.assertEqual([j["id"] for j in page["jobs"]], ["31"] if supported else [])
                req, = [r for r in rs.resume_evidence.compare(jd,resume)["items"] if r["jd_text"] == quote]
                self.assertEqual(req["verdict"], "direct" if supported else "not_found")
                if supported:
                    self.assertEqual(req["matched"], [language])
                    self.assertEqual(req["evidence"][0]["line_id"], 3)
                    continue
                held, = page["discovery"]["language_review"]
                self.assertEqual(held["routing_quote"], quote)
                self.assertEqual(held["language_options"], ["C","C++","Rust","Java","Go"])
                old = rs.read_state()
                old["language_review"] = []
                old["jobs"] = [dict(held)]
                old["jobs"][0].pop("routing_quote")
                old["jobs"][0].pop("language_options")
                old["diagnostics"]["qualified"] = 1
                career.save(career.OUT/"resume_discovery.json", old)
                refreshed = demo.listing()
                self.assertEqual(refreshed["jobs"], [])
                self.assertEqual(refreshed["discovery"]["language_review"][0]["routing_quote"], quote)

    def test_language_alternative_in_search_and_cached_results(self):
        quote = "Experience developing with C++ or Java."
        jd = "We build dispatch software.\nRequired qualifications:\n" + quote
        posting = dict(id="17", title="Software Engineer", content=jd, location={"name":"United States"},
                       absolute_url="https://job-boards.greenhouse.io/fiction/jobs/17")
        for language in ("Python", "Java", "C++"):
            with self.subTest(language=language), tempfile.TemporaryDirectory() as folder, patch.multiple(
                    career, ROOT=Path(folder), DATA=Path(folder)/"data", OUT=Path(folder)/"out"):
                resume = dict(confirmed=True, confirmed_text=f"Software engineer\nExperience\n- Built dispatch services in {language}.")
                career.save(career.DATA/"my_resume.json", resume)
                rs.run(resume, key="fixture", direction="software", finder=lambda q,k:[("greenhouse","fiction","17")],
                       loader=lambda ats,tenant:("Fiction", [posting]))
                page = demo.listing()
                expected = [] if language == "Python" else ["17"]
                self.assertEqual([j["id"] for j in page["jobs"]], expected)
                req, = [i for i in rs.resume_evidence.compare(jd,resume)["items"] if i["jd_text"] == quote]
                self.assertEqual(req["verdict"], "direct" if expected else "not_found")
                if expected:
                    self.assertEqual(req["matched"], [language])
                    self.assertEqual(req["missing"], [])
                    self.assertEqual(req["evidence"][0]["line_id"], 3)
                    continue
                held, = page["discovery"]["language_review"]
                self.assertEqual(held["routing_quote"], quote)
                old = rs.read_state()
                old.pop("language_review")
                old["jobs"] = [dict(held)]
                old["jobs"][0].pop("routing_quote")
                old["diagnostics"]["qualified"] = 1
                career.save(career.OUT/"resume_discovery.json", old)
                refreshed = demo.listing()
                self.assertEqual(refreshed["jobs"], [])
                self.assertEqual(refreshed["discovery"]["diagnostics"]["qualified"], 0)
                self.assertEqual(refreshed["discovery"]["language_review"][0]["routing_quote"], quote)

    def test_language_alternative_evidence_scope(self):
        ev = rs.resume_evidence
        quote = "experience developing with C++ or Java"
        flat = "Welcome. What’s Required of Me? Experience working with storage "+quote+" experience working in Linux."
        self.assertEqual(ev.development_requirement(flat), quote)
        for line, supported in (
            ("Developed Java services.", True), ("Used C++ to implement the scheduler.", True),
            ("Developed Java-based services.", True),
            ("Built a prototype in Java.", True), ("- Built dispatch services\n  using C++.", True),
            ("Built and maintained REST APIs in Java.", True), ("Designed and built C++ services.", True),
            ("Built a dispatch API using C++.", True), ("Developed web tools in JavaScript.", False),
            ("Skills: Java, C++\nExperience\nBuilt dispatch APIs in Python.", False),
            ("Built Python APIs.\nStudied Java.", False), ("Never developed Java services.", False),
            ("Built Python APIs and worked with Java engineers.", False),
            ("Built a Python client to call services written in Java.", False),
            ("Another team developed the service in Java.", False),
        ):
            with self.subTest(line=line):
                row = dict(confirmed=True, confirmed_text=line)
                result, = [i for i in ev.compare(flat,row)["items"] if i["jd_text"] == quote]
                self.assertEqual(flat[result["jd_start"]:result["jd_end"]], quote)
                self.assertEqual(result["verdict"], "direct" if supported else "not_found")
        for jd in ("Preferred qualifications:\n"+quote, "Our tech stack:\nC++ or Java",
                   "Requirements:\nNo "+quote+" required.", "Requirements:\n"+quote+" or Python.",
                   flat.replace("storage "+quote, "storage. No prior "+quote),
                   "Requirements:\n"+quote+"\nor equivalent practical experience."):
            with self.subTest(jd=jd):
                self.assertFalse(ev.development_requirement(jd))

    def test_graduation_cutoff_boundaries_and_evidence(self):
        strict = "Applicants must have graduated before December 2014."
        inclusive = "Basic Qualifications:\nBachelor's degree (with a graduation date no later than December 2014)"
        alternatives = inclusive.replace("Bachelor's degree", "Associate's degree or Bachelor's degree")
        for line, jd, excluded in (
            ("Graduated in 2024", strict, True), ("Graduated in 2014", strict, False),
            ("Graduated in November 2014", strict, False), ("Graduated in December 2014", strict, True),
            ("Graduated in December 2014", inclusive, False), ("Graduated in January 2015", inclusive, True),
            ("Software Engineer, May 2024", strict, False), ("Graduated in 2024", "Applications must arrive before December 2014.", False),
            ("Graduated in 2024", inclusive.replace("Basic Qualifications", "Preferred Qualifications"), False),
            ("Graduated in 2024", inclusive+"\nor equivalent work experience.", False),
            ("Education: BS Computer Science, 2012\nMS Computer Science, 2024", inclusive, False),
            ("Education: BS Computer Science\nMS Computer Science, 2024", inclusive, False),
            ("BS Computer Science, enrolled: May 2024", strict, False),
            ("Education: AS Computer Science, May 2024", alternatives, False),
            ("Education: Associate's degree, May 2024", alternatives, False),
            ("Graduated in 2024", alternatives, False),
            ("Education: AS Computer Science, 2020\nBS Computer Science, 2024", alternatives, False),
            ("Education: BS Computer Science, May 2024", alternatives, True),
            ("Graduated in 2024", inclusive.replace("with a graduation date", "without any requirement for a graduation date"), False),
        ):
            with self.subTest(line=line, jd=jd):
                graduation = rs.graduation_evidence(dict(confirmed=True, confirmed_text=line))
                self.assertEqual(rs.misses_graduation_deadline(jd, graduation), excluded)
        for row in (dict(confirmed=False, confirmed_text="Graduated in 2024"),
                    dict(confirmed=True, text="Graduated in 2024")):
            self.assertIsNone(rs.graduation_evidence(row))

    def test_graduation_deadline_in_search_and_cached_results(self):
        resume = dict(confirmed=True, confirmed_text="Built Python APIs as a software engineer.\nEducation: BS Computer Science, May 2024.", focus_lines=[1])
        descriptions = {
            "1": "We build Python APIs. Applicants must have graduated before December 2014.",
            "2": "We build Python APIs.\nBasic Qualifications:\nAssociate's degree or Bachelor's degree (with a graduation date no later than December 2014)",
            "3": "We build Python APIs. The company was founded in December 2014.",
        }
        posts = [dict(id=i, title="Software Engineer", content=jd, location={"name":"United States"},
                      absolute_url=f"https://job-boards.greenhouse.io/fiction/jobs/{i}") for i,jd in descriptions.items()]
        with tempfile.TemporaryDirectory() as folder, patch.multiple(career, ROOT=Path(folder),
                DATA=Path(folder)/"data", OUT=Path(folder)/"out"):
            career.save(career.DATA/"my_resume.json", resume)
            rs.run(resume, key="fixture", direction="software", finder=lambda q,k:[("greenhouse","fiction",i) for i in descriptions],
                   loader=lambda ats,tenant:("Fiction", posts))
            page = demo.listing()
            self.assertEqual([j["id"] for j in page["jobs"]], ["3"])
            self.assertEqual(page["discovery"]["diagnostics"]["rejected"], {"graduation_deadline": 2})
            old = rs.read_state()
            old["jobs"] = [dict(page["jobs"][0], id=p["id"], url=p["absolute_url"], description=p["content"]) for p in posts]
            old["diagnostics"].update(qualified=3, rejected={})
            career.save(career.OUT/"resume_discovery.json", old)
            for _ in range(2):
                refreshed = demo.listing()
                self.assertEqual([j["id"] for j in refreshed["jobs"]], ["3"])
                self.assertEqual(refreshed["discovery"]["diagnostics"]["rejected"], {"graduation_deadline": 2})

    def test_experience_boundary_search_and_cached_disclosure(self):
        inclusive = "This role is for candidates with 0–2 YOE and an interest in APIs."
        exclusive = "You have less than two years of engineering experience."
        description = f"About the role. {inclusive}\nRequirements:\n - {exclusive} We build Python APIs."
        resume = dict(confirmed=True, confirmed_text="Software engineer with two years of experience building Python APIs.")
        posting = dict(id="7", title="Software Engineer", content=description, location={"name": "United States"},
                       absolute_url="https://job-boards.greenhouse.io/fiction/jobs/7")
        with tempfile.TemporaryDirectory() as folder, patch.multiple(career, ROOT=Path(folder),
                DATA=Path(folder)/"data", OUT=Path(folder)/"out"):
            career.save(career.DATA/"my_resume.json", resume)
            career.save(career.DATA/"search_preferences.json", dict(career.prefs.DEFAULT, years=2))
            def search():
                rs.run(resume, key="fixture", direction="software", finder=lambda q,k:[("greenhouse","fiction","7")],
                       loader=lambda ats,tenant:("Fiction", [posting]))
            search()
            page = demo.listing()
            self.assertEqual([j["id"] for j in page["jobs"]], [])
            held, = page["discovery"]["experience_review"]
            self.assertEqual(held["routing_quotes"], [inclusive, exclusive])
            self.assertTrue(all(q in held["description"] for q in held["routing_quotes"]))
            self.assertEqual(page["discovery"]["diagnostics"]["qualified"], 0)
            legacy = rs.read_state()
            legacy.pop("experience_review")
            legacy["jobs"] = [dict(held, routing_quotes=[])]
            pool = dict(held, id="8", title="Talent Pool", url=held["url"]+"8")
            legacy["talent_pool"] = [pool]
            career.save(career.OUT/"resume_discovery.json", legacy)
            page = demo.listing()
            self.assertEqual(page["jobs"], [])
            self.assertEqual(page["discovery"]["experience_review"][0]["routing_quotes"], [inclusive, exclusive])
            self.assertEqual([j["id"] for j in page["discovery"]["talent_pool"]], ["8"])
            # The candidate controls this comparison through the saved experience setting.
            career.save(career.DATA/"search_preferences.json", dict(career.prefs.DEFAULT, years=1))
            search()
            adjusted = demo.listing()
            self.assertEqual([j["id"] for j in adjusted["jobs"]], ["7"])
            self.assertEqual(adjusted["discovery"]["experience_review"], [])

    def test_experience_boundary_controls(self):
        first = "Candidates should have 0-2 YOE."
        second = "You have less than two years of engineering experience."
        for years, jd, review in (
            (2, second+" "+first, True), (1, first+" "+second, False),
            (None, first+" "+second, False), (2, first, False), (2, second, False),
            (2, first+" The company was founded less than two years ago.", False),
            (2, first+" Our team members average less than two years of engineering experience.", False),
            (2, first+"\nPreferred qualifications:\n"+second, False),
            (2, first+" You have less than two years of SQL experience.", False),
            (2, "Candidates with 0-2 YOE in Python may apply. "+second, False),
        ):
            job = dict(id="fiction", title="Software Engineer", description=jd)
            with self.subTest(years=years, jd=jd):
                main, groups = rs.group_listings([job], dict(career.prefs.DEFAULT, years=years))
                self.assertEqual(bool(main), not review)
                if review:
                    self.assertEqual(groups["experience_review"][0]["routing_quotes"], [second, first])

    def test_search_routes_years_location_and_pool_before_display(self):
        row = dict(confirmed=True, confirmed_text="Software engineer with two years of experience. Built Python APIs.")
        descriptions = {
            "1": "Minimum four years of experience.",
            "2": "You may be located anywhere in Germany or Poland and work remotely.",
            "3": "This posting supports current and anticipated early-career hiring needs. An immediate opening or interview is not guaranteed.",
            "4": "Our clients are located in Germany or Poland. Four years of experience preferred. Join our talent community for alerts. An immediate opening or interview is not guaranteed.",
        }
        postings = [dict(id=i, title="Software Engineer", content=desc, location={"name":"United States"},
                         absolute_url=f"https://job-boards.greenhouse.io/fiction/jobs/{i}")
                    for i, desc in descriptions.items()]
        with tempfile.TemporaryDirectory() as folder, patch.multiple(career, ROOT=Path(folder),
                DATA=Path(folder)/"data", OUT=Path(folder)/"out"):
            career.save(career.DATA/"my_resume.json",row)
            career.save(career.DATA/"search_preferences.json",dict(career.prefs.DEFAULT,market="United States",years=2))
            rs.run(row,key="fixture",direction="software",
                   finder=lambda q,k:[("greenhouse","fiction",i) for i in descriptions],
                   loader=lambda ats,tenant:("Fiction",postings))
            page = demo.listing()
            groups = page["discovery"]
            for group, actual, expected in (
                ("years", [j["id"] for j in page["jobs"] if j["id"]=="1"], []),
                ("location_review", [j["id"] for j in groups.get("location_review",[])], ["2"]),
                ("talent_pool", [j["id"] for j in groups.get("talent_pool",[])], ["3"]),
                ("main", [j["id"] for j in page["jobs"]], ["4"]),
            ):
                with self.subTest(group=group):
                    self.assertEqual(actual,expected)
            for group in ("location_review","talent_pool"):
                for job in groups.get(group,[]):
                    self.assertIn(job["routing_quote"],descriptions[job["id"]])
            self.assertEqual(groups["talent_pool"][0]["routing_quote"],descriptions["3"])
            # A saved pre-routing snapshot should display the same queues on refresh.
            legacy = rs.read_state()
            legacy.pop("talent_pool")
            legacy.pop("location_review")
            legacy["jobs"] = [dict(page["jobs"][0], id=i, description=desc,
                                   url=f"https://job-boards.greenhouse.io/fiction/jobs/{i}")
                              for i,desc in descriptions.items()]
            legacy["diagnostics"] = dict(legacy["diagnostics"], qualified=4, rejected={})
            career.save(career.OUT/"resume_discovery.json",legacy)
            refreshed = demo.listing()
            self.assertEqual([j["id"] for j in refreshed["jobs"]],["4"])
            for group in ("location_review","talent_pool"):
                self.assertEqual([r["id"] for r in refreshed["discovery"][group]],[r["id"] for r in groups[group]])
            self.assertEqual(refreshed["discovery"]["diagnostics"]["rejected"],{"experience":1})

    def test_specialist_role_options_from_experience(self):
        samples = [
            ("Built React components in TypeScript and improved keyboard accessibility.", {"frontend"}),
            ("Implemented real-time audio filters in C++ and reduced DSP latency.", {"audio-software", "signal-processing"}),
            ("Used SQL to measure retention by cohort and presented weekly revenue trends.", {"analytics"}),
        ]
        with tempfile.TemporaryDirectory() as folder, patch.multiple(career, ROOT=Path(folder),
                DATA=Path(folder)/"data", OUT=Path(folder)/"out"):
            for experience, expected in samples:
                with self.subTest(experience=experience):
                    row = dict(confirmed=True, confirmed_text="Experience\n" + experience)
                    options = rs.resume_library.public(row)["role_options"]
                    recommended = {r["id"] for r in options if r["lines"] == ["2"] and r["queries"]}
                    self.assertTrue(expected <= recommended, recommended)
            for unrelated in ("Coordinated shipments and reacted quickly to delivery delays.",
                              "Processed audio invoices in SQL.", "Managed DSP advertising campaigns."):
                with self.subTest(unrelated=unrelated):
                    self.assertFalse(rs.tracks(unrelated))
            self.assertTrue(rs.tracks("Calibrated forecasting models."))
            self.assertIn("software", {r["key"] for r in rs.tracks("Led software engineering projects.")})
            items = rs.tracks(samples[1][0])
            job = dict(id="1", company="Fiction", title="Software Engineer", location="Boston",
                       description="Design audio filters for embedded devices.")
            audio = [r for r in items if r["key"] == "audio-software"]
            self.assertIsNotNone(rs.matched(job, audio, samples[1][0], {}, [], direction="audio-software"))
            self.assertIsNone(rs.matched(dict(job, description="Work on payment services."), audio,
                                         samples[1][0], {}, [], direction="audio-software"))

    def test_workday_shares_ten_checks_across_employers(self):
        row = dict(confirmed=True, confirmed_text="Built backend services in Python.")
        leads = [rs.identity(f"https://{tenant}.wd5.myworkdayjobs.com/Careers/job/Boston/Backend_R-{n}")
                 for tenant, values in (("one", range(1001,1012)), ("two", [2001])) for n in values]
        leads.insert(1, rs.identity(leads[0][2].replace("/Careers/", "/en-US/Careers/")))
        def read(parsed):
            host, _, req = parsed
            return dict(id=req, company=host, title="Backend Engineer", description="Build backend services.",
                        url=rs.workday.canonical(parsed), ats="workday", board_token=host, location="Boston")
        with tempfile.TemporaryDirectory() as folder, patch.multiple(career, ROOT=Path(folder),
                DATA=Path(folder)/"data", OUT=Path(folder)/"out"), patch.object(rs.resume_library,"stored",return_value=row):
            rs.run(row, key="fixture", finder=lambda q,k: leads, workday_loader=read, direction="backend")
            jobs, state = rs.dashboard()
            self.assertEqual({j["id"] for j in jobs}, {"R-2001", *(f"R-{n}" for n in range(1001,1010))})
            self.assertEqual(state["diagnostics"]["workday_unchecked"], 2)
            self.assertEqual(state["diagnostics"]["workday_duplicates"], 1)
            self.assertEqual(state["diagnostics"]["workday_unavailable"], 0)
            no_ids = [rs.identity("https://one.wd5.myworkdayjobs.com/Careers/job/Boston/"+slug)
                      for slug in ("Backend-Platform", "Backend-Storage")]
            with patch.object(rs.workday, "read", return_value=None) as read_no_id:
                rs.run(row, key="fixture", finder=lambda q,k: no_ids, workday_loader=read_no_id, direction="backend")
                self.assertCountEqual([call.args[0] for call in read_no_id.call_args_list],
                                      [rs.workday.parse_url(lead[2]) for lead in no_ids])

    def test_local_plan_and_selected_evidence_are_independent(self):
        with tempfile.TemporaryDirectory() as folder, patch.multiple(career,ROOT=Path(folder),
                DATA=Path(folder)/"data",OUT=Path(folder)/"out"):
            imported=rs.resume_library.import_doc(dict(name="fixture.docx",content=docx([
                "Built backend services.", "Ran usability testing in Figma."])))
            library=rs.resume_library
            row=library.confirm(dict(revision=imported["imported"],text=imported["text"]))
            original=library.original()
            focused=library.focus(dict(revision=row["revision"],lines=[2]))
            suggested={r["id"]:r for r in focused["role_options"] if r["lines"]}
            self.assertNotIn("backend",suggested)
            self.assertEqual(suggested["design"]["lines"],["2"])
            career.save(career.DATA/"workbench_plan.json",dict(stage="private-stage",title="Audio DSP Engineer"))
            options=library.public(library.stored())["role_options"]
            target=next(r for r in options if r["id"]=="my-target")
            self.assertTrue(all("Audio DSP Engineer" in q and "private-stage" not in q for q in target["queries"]))
            self.assertEqual(original,library.original())
            self.assertEqual(library.stored()["confirmed_text"],imported["text"])
            replacement=library.confirm(dict(revision=row["imported"],text="Different confirmed text."))
            self.assertFalse(replacement.get("focus_lines"))

    def test_backend_direction_uses_preview_and_matches_duties(self):
        text = "Experience\n- Built backend services in Python with PostgreSQL.\n- Evaluated agentic AI."
        row = dict(confirmed=True, confirmed_text=text)
        early = dict(career.prefs.DEFAULT, level="early")
        with patch.object(career,"search_preferences",return_value=early):
            options = {r["id"]: r for r in rs.resume_library.public(row)["role_options"]}
        backend = options["backend"]
        self.assertEqual(backend["lines"], ["2"])
        self.assertTrue(options["database"]["lines"])
        self.assertTrue(options["ai-evaluation"]["lines"])
        self.assertFalse(options["design"]["lines"])
        queries = []
        def finder(query, key):
            queries.append(query)
            return [("greenhouse","fiction",str(i)) for i in range(1,5)]
        def loader(atlas, token):
            jobs = [
                ("Software Engineer I", "Build backend services.\nRequired qualifications:\n- Familiarity with Python"),
                ("Software Engineer, New Grad", "Build mobile UI components in Swift."),
                ("Backend Engineer", "Work with our delivery team."),
                ("Senior Software Engineer", "Build backend services in Python."),
            ]
            return "Fiction", [dict(id=i,title=title,content=jd,location={"name":"Boston, MA"},
                absolute_url=f"https://job-boards.greenhouse.io/fiction/jobs/{i}") for i,(title,jd) in enumerate(jobs,1)]
        with tempfile.TemporaryDirectory() as folder, patch.multiple(career,ROOT=Path(folder),
                DATA=Path(folder)/"data",OUT=Path(folder)/"out"), patch.object(rs.resume_library,"stored",return_value=row):
            career.save(career.DATA/"search_preferences.json",early)
            rs.run(row,key="fixture",finder=finder,loader=loader,direction="backend")
            jobs,state=rs.dashboard()
            self.assertCountEqual(queries,backend["queries"])
            self.assertTrue(all("backend" in q or "back-end" in q for q in queries))
            self.assertEqual([j["id"] for j in jobs],["1","3"])
            self.assertGreater(jobs[0]["direct_requirements"],0)
            self.assertEqual(state["direction"],"backend")
            self.assertTrue(jobs[1]["title_only_match"])

    def test_end_to_end(self):
        with tempfile.TemporaryDirectory() as d, patch.multiple(career,DATA=Path(d)/"data",OUT=Path(d)/"out"), patch.dict(rs.os.environ,{"TAVILY_API_KEY":"test-not-real"}):
            applied=career.DATA/"submitted.json"
            career.save(applied,[{"company":"New Insurer","id":"11","title":"Portfolio Risk Analyst"}])
            before=applied.read_bytes()
            server=ThreadingHTTPServer(("127.0.0.1",0),demo.Handler)
            thread=threading.Thread(target=server.serve_forever,daemon=True)
            thread.start()
            root=f"http://127.0.0.1:{server.server_port}"
            with urlopen(root+"/api/jobs") as r: token=json.load(r)["token"]
            def post(path,value,good=True):
                headers={"Origin":root,"Content-Type":"application/json","X-Career-Token":token if good else "invalid"}
                with urlopen(Request(root+path,json.dumps(value).encode(),headers),timeout=10) as r:
                    return json.load(r)
            def find(q, key):
                self.assertNotIn("SecretName", q)
                self.assertNotIn("example.test", q)
                if "actuarial" not in q: return []
                return [("greenhouse","new-insurer","10"),("greenhouse","new-insurer","11"),
                        ("greenhouse","new-insurer","12"),("greenhouse","new-insurer","13")]
            def load(at, tenant):
                self.assertEqual((at,tenant),("greenhouse","new-insurer"))
                rows=[]
                for id_,title,loc,desc in [
                    (10,"Actuarial Analyst","New York, NY","Loss ratio, actuarial reserving, IBNR, Python and SQL."),
                    (11,"Portfolio Risk Analyst","Boston, MA","Actuarial reserving and Python."),
                    (12,"Senior Actuarial Analyst","New York, NY","Actuarial reserving and Python."),
                    (13,"Actuarial Analyst","London, UK","Actuarial reserving and Python."),
                    (14,"Actuarial Analyst II","New York, NY","Never returned by search."),
                ]:
                    rows.append(dict(id=id_,title=title,location={"name":loc},content=desc,
                        absolute_url=f"https://job-boards.greenhouse.io/new-insurer/jobs/{id_}"))
                return "New Insurer",rows
            def execute(row,direction): return original(row,finder=find,loader=load,direction=direction)
            original=rs.run
            try:
                p=post("/api/preferences",{})
                post("/api/preferences",{"preferences":dict(p,level="early",market="United States")})
                row=post("/api/my-resume/import",{"name":"source.docx","content":docx(["SecretName, me@example.test","Actuarial reserving, IBNR, and loss ratio using Python and SQL"])})
                self.assertFalse(row["confirmed"])
                with self.assertRaises(HTTPError) as ctx: post("/api/discover",{},False)
                self.assertEqual(ctx.exception.code,403)
                with patch.object(rs,"run") as outbound:
                    with self.assertRaises(HTTPError) as ctx: post("/api/discover",{"revision":row["revision"]})
                    self.assertEqual(ctx.exception.code,409)
                    confirmed = post("/api/my-resume/confirm",{"text":row["text"],"revision":row["imported"]})
                    permit = {"revision":confirmed["revision"],"direction":"actuarial"}
                    option = next(t for t in confirmed["role_options"] if t["id"]=="actuarial")
                    self.assertTrue(option["lines"])
                    self.assertTrue(option["queries"])
                    with self.assertRaises(HTTPError) as ctx: post("/api/discover",{"revision":"outdated"})
                    self.assertEqual(ctx.exception.code,409)
                    outbound.assert_not_called()
                with patch.object(rs,"run",side_effect=execute):
                    result=post("/api/discover",permit)
                    new=[j for j in result["jobs"] if j.get("source")=="resume-discovery"]
                    self.assertEqual([(x["company"],x["id"]) for x in new],[("New Insurer","10")])
                    self.assertEqual(result["discovery"]["new_companies"],1)
                    self.assertEqual(result["discovery"]["added"],1)
                    result=post("/api/discover",permit)
                    self.assertEqual(result["discovery"]["added"],0)
                with self.assertRaises(HTTPError):
                    post("/api/discover",dict(permit,direction="unlisted private phrase"))
                with patch.dict(rs.os.environ,{"TAVILY_API_KEY":""}):
                    result=post("/api/discover",permit)
                    self.assertEqual(result["discovery"]["status"],"missing_key")
                    self.assertEqual(result["jobs"][0]["id"],"10")
                    other=post("/api/discover",dict(permit,direction="backend"))
                    self.assertEqual(other["discovery"]["direction"],"backend")
                    self.assertFalse(any(j.get("source")=="resume-discovery" for j in other["jobs"]))
                replacement = post("/api/my-resume/import",{"name":"replacement.docx","content":docx(["React and TypeScript frontend"])})
                with urlopen(root+"/api/jobs") as r: result=json.load(r)
                self.assertFalse(any(x.get("source")=="resume-discovery" for x in result["jobs"]))
                with self.assertRaises(HTTPError): post("/api/my-resume/delete",permit)
                self.assertEqual(post("/api/my-resume/delete",{"revision":replacement["revision"]}),{})
                self.assertFalse((career.DATA/"my_resume.json").exists())
                self.assertFalse((career.OUT/"resume_discovery.json").exists())
                self.assertEqual(applied.read_bytes(),before)
            finally:
                server.shutdown(); server.server_close(); thread.join()
    def test_clearance_is_a_hard_filter(self):
        self.assertTrue(rs.HARD_ELIGIBILITY.search("Minimum: Active Top Secret clearance."))
        self.assertTrue(rs.HARD_ELIGIBILITY.search("U.S. citizenship is required."))
        self.assertFalse(rs.HARD_ELIGIBILITY.search("Applicants may need a background check."))
    def test_provider_link_boundary(self):
        self.assertEqual(rs.identity("https://job-boards.greenhouse.io/new/jobs/123?track=1"),("greenhouse","new","123"))
        self.assertEqual(rs.identity("https://jobs.ashbyhq.com/new/00000000-0000-4000-8000-000000000901"),("ashby","new","00000000-0000-4000-8000-000000000901"))
        self.assertEqual(rs.identity("https://jobs.lever.co/new/00000000-0000-4000-8000-000000000901"),("lever","new","00000000-0000-4000-8000-000000000901"))
        for url in ("https://job-boards.greenhouse.io.example.org/new/jobs/123","https://jobs.lever.co@localhost/new/00000000-0000-4000-8000-000000000901",
                    "http://jobs.ashbyhq.com/new/00000000-0000-4000-8000-000000000901", "https://jobs.lever.co/new/..", "https://job-boards.greenhouse.io/new/jobs/12/extra"):
            self.assertIsNone(rs.identity(url))
        self.assertTrue(any("software developer" in q for _,q in rs.make_queries(rs.tracks("React frontend"),"React frontend")))

if __name__=="__main__":
    unittest.main()
