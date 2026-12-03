import unittest
import fitz
import resume_export as r
class ExportTests(unittest.TestCase):
    def test_preserve_sections_and_source(self):
        x="Example Applicant\nExperience\nExample Corp\n- Prepared training\n- Audited Python workflows\nEducation\nExample University"
        j=dict(title="Python auditor",description="Audit Python workflows")
        a=r.order(x,j)
        self.assertEqual(a[3], "- Audited Python workflows")
        self.assertEqual(sorted(a), sorted(x.splitlines()))
        with fitz.open(stream=r.pdf(j, {"confirmed_text":x}),filetype="pdf") as d:
            self.assertIn("Example University",d[0].get_text())
        with self.assertRaises(ValueError):r.pdf(j,{})
