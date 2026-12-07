import json
import threading
import unittest
from http.client import HTTPConnection, HTTPResponse
from unittest.mock import patch

import demo
from resume_evidence import compare
from test_demo_dependencies import observe_post_body_reads

def item_for(jd,text):
    return compare(jd,{"confirmed":True,"confirmed_text":text})["items"][0]

class ResumeEvidenceTests(unittest.TestCase):
    def test_python_depends_on_employer_stack_or_candidate_requirement(self):
        resume = dict(confirmed=True, confirmed_text="- Built reports using Python.")
        for heading in ("Technologies we use", "Our tech stack", "Technology stack"):
            for inline in (False, True):
                stack = heading + (": Python." if inline else ":\r\n- Python.")
                required = "Required qualifications:\r\n- Python."
                for jd, has_stack, has_required in ((stack, True, False), (required, False, True),
                                                    (stack+"\r\n"+required, True, True),
                                                    (required+"\r\n"+stack, True, True)):
                    with self.subTest(jd=jd):
                        result = compare(jd, resume)
                        expected = [("Python.", "required", "direct")] if has_required else []
                        self.assertEqual([(r["jd_text"],r["priority"],r["verdict"]) for r in result["items"]], expected)
                        stack_text = "".join(r["jd_text"] for r in result["context"] if r["kind"]=="tech_stack")
                        self.assertEqual("Python." in stack_text, has_stack)
                        for row in result["items"]+result["context"]:
                            self.assertEqual(jd[row["jd_start"]:row["jd_end"]], row["jd_text"])
                        if has_required:
                            self.assertEqual(result["items"][0]["jd_start"],jd.index("Python.",jd.index("Required qualifications")))

    def test_required_skills_ends_stack_and_cites_second_python(self):
        jd = ("Our tech stack:\n- Python.\nRequired skills:\n- Python.\n"
              "Your work will include:\n- Weekly reports.")
        resume = dict(confirmed=True, confirmed_text="- Built reports using Python.")
        result = compare(jd, resume)
        self.assertEqual([(r["jd_text"], r["priority"]) for r in result["items"]],
                         [("Python.", "required"), ("Weekly reports.", "responsibility")])
        row = result["items"][0]
        self.assertEqual(row["verdict"], "direct")
        self.assertEqual((row["jd_start"], row["jd_end"]),
                         (jd.rindex("Python."), jd.rindex("Python.") + len("Python.")))
        self.assertIn(("Python.", jd.index("Python.")),
                      [(r["jd_text"], r["jd_start"]) for r in result["context"]])

    def test_work_will_include_list_ends_at_next_heading(self):
        resume = dict(confirmed=True, confirmed_text="- Used Python and SQL to build reports.")
        duties = ["Risk dashboards.", "Data exports.", "Weekly reports."]
        jd = ("Your work will include:\r\n• Risk dashboards.\r\n1. Data exports.\r\n"
              "- Weekly reports.\r\nPreferred qualifications: SQL.\r\nRequired qualifications: Python.")
        rows = compare(jd, resume)["items"]
        self.assertEqual([r["jd_text"] for r in rows if r["priority"]=="responsibility"], duties)
        self.assertEqual({r["jd_text"]:r["priority"] for r in rows if r["jd_text"] not in duties},
                         {"SQL.":"preferred","Python.":"required"})
        for row in rows:
            self.assertEqual(jd[row["jd_start"]:row["jd_end"]],row["jd_text"])

    def test_stack_learning_note_keeps_next_duty_and_explicit_requirement(self):
        resume = dict(confirmed=True, confirmed_text="Skills: Python, SQL")
        jd = ("Technologies we use:\nPython.\nNo prior experience with Python is required.\n"
              "Your work will include:\n- Building dashboards.\nOur tech stack: Python.\nApplicants must know SQL.")
        result = compare(jd, resume)
        self.assertEqual({r["jd_text"]:r["priority"] for r in result["items"]},
                         {"Building dashboards.":"responsibility", "Applicants must know SQL.":"required"})
        self.assertIn("No prior experience with Python is required.",
                      [r["jd_text"] for r in result["context"] if r["kind"]=="tech_stack"])

    def test_explicit_candidate_condition_can_end_a_stack_without_a_heading(self):
        for condition in ("SQL is required.", "No prior experience with Python is required but proficiency in SQL is required."):
            jd = f"Our tech stack:\nOur engineers have experience with Python.\nPython.\n{condition}"
            with self.subTest(condition=condition):
                result = compare(jd, dict(confirmed=True, confirmed_text="- Used Python and SQL."))
                self.assertEqual([(r["jd_text"],r["priority"]) for r in result["items"]], [(condition,"required")])
                self.assertEqual(result["context"][-1]["jd_text"],"Python.")

    def test_stack_heading_overrides_required_until_a_real_condition(self):
        jd = "Required qualifications:\nTechnologies we use:\n- Python.\nOur tech stack: Applicants must know SQL."
        result = compare(jd, dict(confirmed=True,confirmed_text="Skills: Python, SQL"))
        self.assertIn("Python.", [r["jd_text"] for r in result["context"] if r["kind"]=="tech_stack"])
        row, = result["items"]
        self.assertEqual((row["jd_text"],row["priority"],row["jd_start"]),
                         ("Applicants must know SQL.","required",jd.index("Applicants")))

    def test_requirements_after_fortieth_row_and_duplicate_source_spans(self):
        phrase = "Experience with SQL."
        resume = dict(confirmed=True, confirmed_text="- Used SQL to prepare reports.")
        for count in (39, 40, 41):
            jd = "Responsibilities:\r\n" + "\r\n".join(
                ["Design tools for 🛰️ Cafe\u0301."] * (count-1) + [phrase])
            before = compare(jd, resume)
            self.assertEqual(len(before["items"]), count)
            self.assertFalse(before["truncated"])
            jd += "\r\nBenefits:\r\nAnnual bonus.\r\nRequired Qualifications: " + phrase
            result = compare(jd, resume)
            self.assertEqual(len(result["items"]), count+1)
            hits = [r for r in result["items"] if r["jd_text"] == phrase]
            self.assertEqual([(r["priority"],r["jd_start"]) for r in hits],
                             [("required",jd.rindex(phrase)), ("responsibility",jd.index(phrase))])
            for row in result["items"]:
                self.assertEqual(jd[row["jd_start"]:row["jd_end"]],row["jd_text"])

    def test_context_fields_stay_out_of_chart_and_keep_their_source(self):
        jd = ("About us:\nWe build tools for schools.\nLocation: Remote (US)\n"
              "What you'll do:\nDesign dashboards.\nPreferred qualifications: Familiarity with Python.")
        result = compare(jd, dict(confirmed=True,confirmed_text="Skills: Python"))
        self.assertEqual([(r["jd_text"], r["priority"]) for r in result["items"]],
                         [("Design dashboards.", "responsibility"), ("Familiarity with Python.","preferred")])
        context = result["context"]
        self.assertIn(("We build tools for schools.","company"), [(r["jd_text"],r["kind"]) for r in context])
        self.assertIn(("Location: Remote (US)","workplace"), [(r["jd_text"],r["kind"]) for r in context])
        for row in context:
            self.assertEqual(jd[row["jd_start"]:row["jd_end"]],row["jd_text"])
        named = compare(jd.replace("About us", "About Lunar Tools"),
                        dict(confirmed=True,confirmed_text="Skills: Python"), "Lunar Tools")
        self.assertEqual([r["jd_text"] for r in result["items"]],[r["jd_text"] for r in named["items"]])
        mixed = "About us: We build tools. Applicants must know SQL."
        flat = "Benefits. Annual bonus. Required qualifications: Familiarity with Python."
        for source, phrase in ((mixed, "Applicants must know SQL."), (flat, "Familiarity with Python.")):
            row = item_for(source, "Skills: SQL, Python")
            self.assertEqual(row["jd_text"], phrase)
            self.assertEqual(row["jd_start"], source.index(phrase))

    def test_comparison_separates_parser_limits_and_preserves_inline_requirements(self):
        jd = ("Overview\nAbout the Role\nKey Responsibilities\nWhat you’ll do:\n"
              "Build widgets for a lunar telescope.\nRequirements include Python.\n"
              "Required qualifications: Experience with TypeScript.\n3 years of experience.")
        rows = compare(jd, dict(confirmed=True, confirmed_text="- Built a dashboard using TypeScript."))["items"]
        self.assertCountEqual([x["jd_text"] for x in rows], [
            "Build widgets for a lunar telescope.", "Requirements include Python.",
            "Experience with TypeScript.", "3 years of experience."])
        by_text = {x["jd_text"]: x["display_verdict"] for x in rows}
        self.assertEqual(by_text["Build widgets for a lunar telescope."], "unparsed")
        self.assertEqual(by_text["3 years of experience."], "confirm")
        self.assertEqual(by_text["Experience with TypeScript."], "direct")
        for row in rows:
            self.assertEqual(jd[row["jd_start"]:row["jd_end"]], row["jd_text"])

    def test_named_tools_recognize_usage_without_promoting_an_unrelated_skill(self):
        cases = [
            ("Experience with TypeScript.", "- Built a web application using TypeScript.", "direct"),
            ("Familiarity with C++.", "Skills: C++", "direct"),
            ("Familiarity with JavaScript.", "Skills: Java", "not_found"),
            ("Familiarity with C++.", "Skills: C, C#", "not_found"),
            ("Experience with TypeScript.", "Skills: TypeScript", "confirm"),
            ("Experience with TypeScript in production.", "Skills: TypeScript", "confirm"),
            ("TypeScript or JavaScript.", "- Built a web application using TypeScript.", "confirm"),
            ("Experience with TypeScript.", "- Never used TypeScript.", "not_found"),
        ]
        for jd, text, expected in cases:
            with self.subTest(jd=jd, text=text):
                self.assertEqual(item_for(jd,text)["verdict"], expected)

    def test_linked_year_policy_is_counted_once_without_losing_its_quote(self):
        policy = "Internships do not count."
        year = "3 years of Python experience."
        # The first copy has no associated requirement in its own section.
        jd = f"Preferred qualifications:\n{policy}\nRequired qualifications:\n{year}\n{policy}"
        rows = compare(jd, dict(confirmed=True, confirmed_text="Skills: Python"))["items"]
        self.assertEqual([row["jd_text"] for row in rows], [year, policy])
        self.assertEqual(rows[1]["jd_start"], jd.index(policy))
        citation, = rows[0]["confirmation"]["experience_policy"]["citations"]
        self.assertEqual(citation["jd_start"], jd.rindex(policy))
        self.assertEqual(jd[citation["jd_start"]:citation["jd_end"]], policy)
        mixed = f"{year}\n{policy} Must know SQL."
        self.assertIn(policy+" Must know SQL.", [r["jd_text"] for r in compare(
            mixed, dict(confirmed=True, confirmed_text="Skills: SQL"))["items"]])

    def test_duplicate_jd_sentences_keep_their_original_positions(self):
        phrase = "Use Python."
        resume = {"confirmed": True, "confirmed_text": "Skills: Python"}
        structured = "🔎 示例\r\nPreferred qualifications:   Use Python.\r\nRequired qualifications:\r\n  - Use Python.  "
        flattened = "🔎 示例. Use Python. Check SQL. Use Python."
        for jd, priorities in ((structured, ["required", "preferred"]),
                               (flattened, ["unknown", "unknown"])):
            with self.subTest(jd=jd):
                rows = compare(jd, resume)["items"]
                for row in rows:
                    self.assertEqual(jd[row["jd_start"]:row["jd_end"]], row["jd_text"])
                duplicates = [row for row in rows if row["jd_text"] == phrase]
                self.assertEqual([row["priority"] for row in duplicates], priorities)
                expected = [jd.index(phrase), jd.rindex(phrase)]
                if jd == structured:
                    expected.reverse()
                self.assertEqual([row["jd_start"] for row in duplicates], expected)

    def test_substrings_are_not_skills(self):
        for jd,resume,w in (("Excel","Excellent communication","Excel"),
                            ("AWS","Applicable laws","AWS"),
                            ("Reserving","Preserving records","reserving")):
            row=item_for(jd,resume)
            self.assertEqual(row["verdict"],"not_found")
            self.assertEqual(row["missing"],[w])
        self.assertEqual(item_for("Excellent communication","Skills: Excel")["matched"],[])

    def test_unconfirmed_is_not_used(self):
        result=compare("Python",{"text":"Skills: Python","confirmed_text":"Skills: Python"})
        self.assertEqual(result["status"],"needs_resume")
        self.assertFalse(result["items"])

    def test_skill_is_not_production_experience(self):
        familiarity = item_for("Familiarity with Python", "Skills: Python")
        self.assertEqual(familiarity["verdict"], "direct")
        self.assertNotIn("confirmation", familiarity)
        row=item_for("Python experience in production","Skills: Python")
        self.assertEqual(row["verdict"],"confirm")
        self.assertEqual(row["missing"],["production"])
        self.assertEqual(row["evidence"][0]["text"], "Skills: Python")
        guide = row["confirmation"]
        for phrase in ("技能栏", "生产环境", "Python"):
            self.assertIn(phrase, guide["gap"])
        for phrase in ("生产系统", "本人", "Python"):
            self.assertIn(phrase, guide["evidence_to_check"])

    def test_manual_and_unparsed_prompts_explain_what_to_check(self):
        for jd, gap, check in (("3 years of Python", "时长", "起止年月"),
                               ("Python or SQL", "替代", "适用的条件"),
                               ("Calibrate spectrometers", "spectrometers", "JD 上下文"),
                               ("Reconcile Level 3 NAV breaks", "「Reconcile Level 3 NAV breaks」", "JD 上下文")):
            with self.subTest(jd=jd):
                row = item_for(jd, "Skills: Python")
                self.assertEqual(row["verdict"], "confirm")
                self.assertIn(gap, row["confirmation"]["gap"])
                self.assertIn(check, row["confirmation"]["evidence_to_check"])

    def test_experience_policy_uses_jd_wording_not_resume_roles(self):
        resume = "Internship: 2022-2023\nAcademic research: 2023-2024\nTeaching assistant: 2024-2025"
        for extra, statuses in (
            (". Internships and academic research count. Teaching assistantships do not count.", ("可计入","可计入","不计入")),
            (", excluding internships", ("不计入","待核对","待核对")),
            ("", ("待核对","待核对","待核对")),
            (". Internships count only if paid.", ("待核对","待核对","待核对")),
            (". Internships count. Internships do not count.", ("待核对","待核对","待核对")),
            ("\nPreferred qualifications:\nInternships count.", ("待核对","待核对","待核对")),
        ):
            with self.subTest(extra=extra):
                jd = "3 years of Python experience" + extra
                row = item_for(jd, resume)
                self.assertEqual(row["verdict"], "confirm")
                policy = row["confirmation"]["experience_policy"]
                self.assertEqual(policy["summary"], "；".join(
                    f"{label}：{status}" for label, status in zip(("实习","科研","助教（TA）"), statuses)))
                self.assertTrue(all(quote in jd for quote in policy["quotes"]))

    def test_internship_exclusion_in_the_next_paragraph(self):
        requirement = "3 years of Python experience."
        exclusion = "Internships do not count"
        jd = f"Required qualifications:\n{requirement}\n\n{exclusion}."
        resume = ("Experience\n- Used Python during a fictional internship.\n"
                  "- Used Python for academic research.\n- Taught a fictional Python lab as a TA.")
        row = item_for(jd, resume)
        self.assertEqual(row["jd_text"], requirement)
        self.assertEqual(row["verdict"], "confirm")
        policy = row["confirmation"]["experience_policy"]
        self.assertEqual(policy["summary"], "实习：不计入；科研：待核对；助教（TA）：待核对")
        self.assertEqual([quote.removesuffix(".") for quote in policy["quotes"]], [exclusion])

    def test_internship_policy_scope_and_source(self):
        python = "3 years of Python experience."
        sql = "2 years of SQL experience."
        excel = "1 year of Excel experience."
        either = "Internships do not count toward either requirement."
        named = "Internships do not count toward the Python experience requirement."
        bare = "Internships do not count."
        resume = {"confirmed": True, "confirmed_text":
                  "Experience\n- Used Python, SQL and Excel during a fictional internship."}
        cases = (
            ([python, sql], "Our office is in Fiction City.", named, [python], []),
            ([python, sql], "", either, [python, sql], []),
            ([python, sql], "", bare, [], [python, sql]),
            ([python, sql, excel], "", either, [], [python, sql, excel]),
        )
        for years, intervening, clause, excluded, candidates in cases:
            with self.subTest(clause=clause, years=years):
                # Repeat the citation in a different section to catch first-text-match links.
                jd = "\r\n".join(["🔎 Example role", "Preferred qualifications:", clause,
                                 "Required qualifications:", *years, intervening, clause])
                rows = {r["jd_text"]: r for r in compare(jd, resume)["items"]}
                for requirement in years:
                    row = rows[requirement]
                    policy = row["confirmation"]["experience_policy"]
                    status = "不计入" if requirement in excluded else "待核对"
                    self.assertEqual(row["verdict"], "confirm")
                    self.assertEqual(policy["summary"], f"实习：{status}；科研：待核对；助教（TA）：待核对")
                    if requirement in excluded or requirement in candidates:
                        self.assertEqual(policy["quotes"], [clause])
                        citation, = policy["citations"]
                        self.assertEqual(citation["candidates"], candidates)
                        self.assertEqual(citation["jd_start"], jd.rindex(clause))
                        self.assertEqual(jd[citation["jd_start"]:citation["jd_end"]], clause)
                        self.assertEqual(citation["jd_text"], clause)
                    else:
                        self.assertEqual(policy["quotes"], [])
                        self.assertEqual(policy["citations"], [])

    def test_transfer_not_industry_claim(self):
        resume="Projects\n- Forecasted customer support tickets using Python and time series."
        self.assertEqual(item_for("Python",resume)["verdict"],"direct")
        self.assertEqual(item_for("Time series forecasting",resume)["verdict"],"direct")
        row=item_for("Supply chain demand forecasting with Python",resume)
        self.assertEqual(row["verdict"],"transferable")
        self.assertEqual(row["missing"],["demand","supply chain"])
        self.assertEqual(item_for("Supply chain",resume)["verdict"],"not_found")

    def test_negation_and_no_cross_bullet_stitching(self):
        row=item_for("Python experience in production",
            "Projects\n- Built tools using Python, not in production.\n- Deployed tools in production.")
        self.assertNotEqual(row["verdict"],"direct")
        row=item_for("Python experience in production",
            "- Built tests using Python.\n- Deployed dashboards in production.")
        self.assertEqual(row["verdict"],"confirm")

    def test_failed_deployment_does_not_prove_production_experience(self):
        for text in (
            "Used Python locally; production deployment failed.",
            "- Used Python locally; production deployment has failed.",
            "- Used Python locally; failed production deployment.",
            "- Failed to deploy Python to production.",
        ):
            with self.subTest(text=text):
                row=item_for("Python experience in production",text)
                self.assertEqual(row["verdict"],"confirm")
                self.assertEqual(row["evidence"][0]["text"],text)

    def test_failed_deployment_preserves_independent_positive_evidence(self):
        text="- Used Python locally; production deployment failed."
        self.assertEqual(item_for("Python",text)["verdict"],"direct")
        positive="- Deployed Python monitoring in production to detect failed jobs."
        self.assertEqual(item_for("Python experience in production",positive)["verdict"],"direct")
        result=item_for("Python experience in production",
            text+"\n- Deployed Python services in production.")
        self.assertEqual(result["verdict"],"direct")
        self.assertEqual(result["evidence"][0]["line_id"],2)

    def test_quote_and_priority(self):
        text="Experience\n- Developed reports using Python\n  and deployed them in production.\nEducation\nCoursework"
        jd="Required qualifications:\n- Python experience in production\nPreferred qualifications:\n- Excel"
        result=compare(jd,{"confirmed":True,"confirmed_text":text})
        self.assertEqual(result["jd_format"],"structured")
        direct,preferred=result["items"]
        self.assertEqual((direct["verdict"],direct["priority"],preferred["priority"]),("direct","required","preferred"))
        source=direct["evidence"][0]
        self.assertIn(source["text"],text)
        self.assertEqual((source["line_id"],source["end_line"]),(2,3))

    def test_unknown_requirement_visible_and_hard_gate_separate(self):
        text="Skills: Python, AWS"
        self.assertEqual(item_for("Underwrite senior CMBS tranches",text)["verdict"],"confirm")
        self.assertEqual(item_for("3 years of Python",text)["rule"],"manual_requirement")
        self.assertEqual(item_for("Python or R",text)["rule"],"manual_requirement")
        d=compare("Required qualifications:\n- Python\nEqual employment opportunity\nApplicable laws.",{"confirmed":True,"confirmed_text":text})
        self.assertEqual([r["jd_text"] for r in d["items"]],["Python"])

    def test_generic_method_does_not_prove_specific(self):
        self.assertEqual(item_for("XGBoost","- Developed machine learning models.")["verdict"],"not_found")

    def test_local_route_and_sample(self):
        server=demo.ThreadingHTTPServer(("127.0.0.1",0),demo.Handler)
        t=threading.Thread(target=server.serve_forever,daemon=True)
        t.start()
        port=server.server_port
        c=HTTPConnection("127.0.0.1",port,timeout=5)
        req=json.dumps({"company":"Example Ops","id":"sample-evidence","sample":True})
        try:
            with patch.object(demo.resume_library,"stored",side_effect=AssertionError("Sample must not read personal resume")):
                with observe_post_body_reads(server.RequestHandlerClass) as observations:
                    try:
                        c.request("POST","/api/job-evidence",req,{"Content-Type":"application/json","Origin":"https://example.net","X-Career-Token":demo.TOKEN})
                        response = c.getresponse()
                        self.assertEqual(response.status, 403)
                        raw = response.read()
                    except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError):
                        # Early rejection may close the socket before the client reads the 403.
                        pass
                    else:
                        self.assertEqual(len(raw), int(response.getheader("Content-Length")))
                        self.assertEqual(json.loads(raw), {"error": "请从本地看板操作。"})
                    finally:
                        c.close()
                    self.assertEqual(observations.get(timeout=5), (403, ()))
                c.request("POST","/api/job-evidence",req,{"Content-Type":"application/json","Origin":f"http://127.0.0.1:{port}","X-Career-Token":demo.TOKEN})
                response=c.getresponse()
                result=json.loads(response.read())
                self.assertEqual(response.status,200)
                self.assertEqual({row["verdict"] for row in result["items"]},{"direct","transferable","not_found","confirm"})
        finally:
            c.close()
            server.shutdown()
            server.server_close()

    def test_wrong_origin_response_timeout_propagates(self):
        timeout = TimeoutError("injected wrong-Origin response timeout")
        with patch(__name__ + ".HTTPConnection", autospec=True) as connection:
            client = connection.return_value
            client.getresponse.side_effect = [timeout]
            with self.assertRaises(TimeoutError) as reported:
                self.test_local_route_and_sample()

        self.assertIs(reported.exception, timeout)
        client.getresponse.assert_called_once_with()
        client.request.assert_called_once()
        method, path, body, headers = client.request.call_args.args
        self.assertEqual((method, path, headers["Origin"]), ("POST", "/api/job-evidence", "https://example.net"))
        self.assertIs(json.loads(body)["sample"], True)

    def test_wrong_origin_403_body_timeout_propagates(self):
        timeout = TimeoutError("injected wrong-Origin 403 body timeout")
        with patch(__name__ + ".HTTPConnection", autospec=True) as connection:
            client = connection.return_value
            response = client.getresponse.return_value
            response.status = 403
            response.read.side_effect = [timeout]
            with self.assertRaises(TimeoutError) as reported:
                self.test_local_route_and_sample()

        self.assertIs(reported.exception, timeout)
        client.request.assert_called_once()
        method, path, body, headers = client.request.call_args.args
        self.assertEqual((method, path, headers["Origin"]), ("POST", "/api/job-evidence", "https://example.net"))
        self.assertEqual(json.loads(body), {"company": "Example Ops", "id": "sample-evidence", "sample": True})
        client.getresponse.assert_called_once_with()
        response.read.assert_called_once_with()

    def test_wrong_origin_403_body_abort_is_accepted(self):
        body_read = threading.Event()
        original_finish = demo.Handler.finish

        class AbortOnForbiddenBody(HTTPResponse):
            def read(self, *args, **kwargs):
                if self.status == 403:
                    body_read.set()
                    raise ConnectionAbortedError(10053, "injected response body abort", None, 10053)
                return super().read(*args, **kwargs)

        def finish_after_body_read(handler):
            # Keep the connection open so an earlier socket close cannot mask the injected abort.
            body_read.wait(timeout=5)
            original_finish(handler)

        with patch.object(HTTPConnection, "response_class", AbortOnForbiddenBody), \
             patch.object(demo.Handler, "finish", finish_after_body_read):
            self.test_local_route_and_sample()

        self.assertTrue(body_read.is_set(), "Client never attempted to read the 403 body")

    def test_evidence_demo_always_serves_fictional_jobs(self):
        with demo.ThreadingHTTPServer(("127.0.0.1", 0), demo.Handler) as server:
            server.evidence_demo = True
            threading.Thread(target=server.serve_forever, daemon=True).start()
            conn = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
            try:
                with patch.object(demo, "listing", side_effect=AssertionError("Read local queue")), \
                     patch.object(demo.resume_library, "stored", side_effect=AssertionError("Read local resume")):
                    conn.request("GET", "/api/jobs")
                    listing = json.load(conn.getresponse())
                    self.assertTrue(listing["sample"] and listing["evidenceDemo"])
                    jobs = {row["title"]: row for row in listing["jobs"]}
                    headers = {"Origin": f"http://127.0.0.1:{server.server_port}",
                               "Content-Type": "application/json", "X-Career-Token": listing["token"]}
                    for title in ("Named Python", "Paired either", "Unspecified pair", "Three with either"):
                        job = jobs[title]
                        body = {"sample": True, "company": job["company"], "id": job["id"]}
                        conn.request("POST", "/api/job-evidence", json.dumps(body), headers)
                        self.assertEqual(json.load(conn.getresponse())["status"], "ready")
                    for path in ("/api/my-resume", "/api/job-evidence"):
                        conn.request("POST", path, '{"sample":false}', headers)
                        response = conn.getresponse()
                        self.assertEqual(response.status, 403)
                        response.read()
            finally:
                conn.close()
                server.shutdown()
