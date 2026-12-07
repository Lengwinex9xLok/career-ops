import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import career
import job_preferences as prefs
import resume_search as search


class PreferenceTests(unittest.TestCase):
    def test_written_minimum_is_a_lower_bound_only(self):
        for text, years in (
            ("Minimum four years", 4), ("A minimum of four years of relevant experience.", 4),
            ("Four years of experience preferred.", 0), ("Minimum four years of warranty coverage.", 0),
            ("Our clients have at least four years of experience.", 0),
            ("Candidates must have at least four years of Python experience.", 4),
            ("Nice to have:\nMinimum four years of experience.\nRequired skills:\nMinimum two years of experience.", 2),
            ("A minimum of four years of experience is not required.", 0),
        ):
            with self.subTest(text=text):
                self.assertEqual(prefs.minimum_years(text),years)

    def test_required_and_preferred_years_are_distinct(self):
        jd="Required qualifications:\n2-4 years of Python experience.\nPreferred qualifications:\n5 years of experience."
        self.assertEqual(prefs.minimum_years(jd),2)
        self.assertFalse(prefs.reason(dict(description=jd),dict(prefs.DEFAULT,years=2)))
        self.assertEqual(prefs.reason(dict(description=jd),dict(prefs.DEFAULT,years=1)),"experience")

    def test_visa_unknown_and_explicit_statements(self):
        for text, status in (
            ("We offer visa sponsorship.", "yes"),
            ("We do not currently offer visa sponsorship.", "no"),
            ("Applicants must work without visa sponsorship.", "no"),
            ("Will you need visa sponsorship?", "unknown"),
            ("Visa sponsorship may be available.", "unknown"),
            ("No event sponsorship.", "unknown"),
            ("Visa sponsorship is available. We cannot offer visa sponsorship.", "unknown"),
            ("SQL experience preferred.", "unknown"),
        ):
            with self.subTest(text=text):
                self.assertEqual(prefs.visa_status(text), status)
                for policy,allowed in (("any",True),("yes_only",status=="yes"),("exclude_no",status!="no")):
                    self.assertEqual(not prefs.reason({"description":text},dict(prefs.DEFAULT,sponsorship=policy)),allowed)

    def test_saved_preferences_drive_both_sources_and_preview(self):
        fixture=dict(id=12,title="Senior Actuarial Analyst",location={"name":"Toronto, Canada · Hybrid"},
            absolute_url="https://job-boards.greenhouse.io/example/jobs/12",
            content="Review actuarial reserving. Visa sponsorship is available. Minimum 5 years of experience. Job type: Part-time")
        row=dict(confirmed=True,confirmed_text="Analyzed actuarial reserving estimates.")
        with tempfile.TemporaryDirectory() as folder, patch.multiple(career,ROOT=Path(folder),
                DATA=Path(folder)/"data",OUT=Path(folder)/"out"), patch.object(search.resume_library,"stored",return_value=row):
            original_revision=search.revision(row)
            setting=dict(prefs.DEFAULT,market="Canada",locations=["Toronto"],level="senior",work_mode="hybrid",
                         employment="part",sponsorship="yes_only",years=5)
            career.save(career.DATA/"search_preferences.json",setting)
            self.assertNotEqual(original_revision,search.revision(row))
            with patch.object(career,"urlopen",return_value=io.BytesIO(json.dumps({"jobs":[fixture]}).encode())):
                board=career.read_board(dict(company="Example",ats="greenhouse",token="example"))
            self.assertEqual(len(board),1)
            preview=next(o["queries"] for o in search.resume_library.public(row)["role_options"] if o["id"]=="actuarial")
            queries=[]
            def finder(query,key):
                queries.append(query)
                return [("greenhouse","example","12")]
            search.run(row,key="test",finder=finder,loader=lambda *_:("Example",[fixture]),direction="actuarial")
            self.assertCountEqual(preview,queries)
            self.assertTrue(all("senior Canada" in q and "Toronto" not in q and "sponsor" not in q for q in queries))
            self.assertEqual(search.dashboard()[0][0]["sponsorship_status"],"yes")
            for changes,reason in ((dict(years=2),"experience"),(dict(market="Germany"),"location"),
                    (dict(work_mode="remote"),"work_mode"),(dict(level="intern"),"title_or_scope"),
                    (dict(employment="full"),"employment"),(dict(exclude_titles=["senior"]),"title_or_scope")):
                with self.subTest(changes=changes):
                    self.assertEqual(prefs.reason(board[0],dict(setting,**changes)),reason)
            career.save(career.DATA/"search_preferences.json",dict(setting,years=2))
            self.assertFalse(search.dashboard()[0])
            self.assertFalse(prefs.reason(board[0],prefs.DEFAULT))
