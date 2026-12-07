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

    def test_short_roles_stay_with_their_wrapped_bullets(self):
        source = ["Robin Vale", "Experience"]
        for n in range(16):
            source.extend([f"Role {n:02} | Example Lab | May 2025",
                           f"- Finding {n:02}: " + "analyzed weekly customer requests " * 4])
        with fitz.open(stream=r.pdf({}, {"confirmed_text": "\n".join(source)}), filetype="pdf") as doc:
            self.assertGreater(len(doc), 1)
            pages = [page.get_text() for page in doc]
            for n in range(16):
                page_index = next(i for i, text in enumerate(pages) if f"Role {n:02}" in text)
                self.assertIn(f"Finding {n:02}:", pages[page_index])
            page = doc[0]
            name, = page.search_for("Robin Vale")
            title, = page.search_for("Role 00")
            self.assertGreater(name.height, title.height * 2)
            meta = page.search_for("Example Lab")[0]
            date = page.search_for("May 2025")[0]
            self.assertAlmostEqual(meta.y0, date.y0)
            self.assertGreater(date.x0, meta.x1)
            first = page.search_for("Finding 00")[0]
            lines = [line for block in page.get_text("dict")["blocks"] for line in block.get("lines", [])]
            continuation = next(line for line in lines if line["bbox"][1] > first.y0 + 1)
            self.assertAlmostEqual(continuation["bbox"][0], first.x0, places=1)
