import base64
import io
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

import fitz

import career
import resume_evidence
import resume_library


def numbered_docx(lines):
    word = resume_library.WORD.strip("{}")
    package = "http://schemas.openxmlformats.org/package/2006"
    office = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    mime = "application/vnd.openxmlformats-officedocument.wordprocessingml"
    paragraphs = "".join(
        '<w:p><w:pPr><w:numPr><w:ilvl w:val="0"/><w:numId w:val="1"/>'
        f'</w:numPr></w:pPr><w:r><w:t>{line}</w:t></w:r></w:p>' for line in lines
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as doc:
        doc.writestr("[Content_Types].xml", f'<Types xmlns="{package}/content-types">'
                     '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                     f'<Override PartName="/word/document.xml" ContentType="{mime}.document.main+xml"/>'
                     f'<Override PartName="/word/numbering.xml" ContentType="{mime}.numbering+xml"/></Types>')
        for path, kind, target in (("_rels/.rels", "officeDocument", "word/document.xml"),
                                   ("word/_rels/document.xml.rels", "numbering", "numbering.xml")):
            doc.writestr(path, f'<Relationships xmlns="{package}/relationships">'
                         f'<Relationship Id="rId1" Type="{office}/{kind}" Target="{target}"/></Relationships>')
        doc.writestr("word/numbering.xml", f'<w:numbering xmlns:w="{word}">'
                     '<w:abstractNum w:abstractNumId="0"><w:lvl w:ilvl="0"><w:start w:val="1"/>'
                     '<w:numFmt w:val="bullet"/><w:lvlText w:val="•"/></w:lvl></w:abstractNum>'
                     '<w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num></w:numbering>')
        doc.writestr("word/document.xml", f'<w:document xmlns:w="{word}"><w:body>'
                     f'{paragraphs}</w:body></w:document>')
    return buf.getvalue()


class FileEvidenceTests(unittest.TestCase):
    def compare_file(self, name, raw):
        jd = "Python experience in production"
        with tempfile.TemporaryDirectory() as tmp, patch.object(career, "DATA", Path(tmp)):
            imported = resume_library.import_doc({
                "name": name, "content": base64.b64encode(raw).decode("ascii")
            })
            self.assertEqual(resume_evidence.compare(jd, imported)["status"], "needs_resume")
            text = imported["text"]
            resume_library.confirm({"revision": imported["imported"], "text": text})
            confirmed = resume_library.stored()
            self.assertEqual(confirmed["confirmed_text"], text)
            result = resume_evidence.compare(jd, confirmed)
            self.assertEqual(result["status"], "ready")
            row, = result["items"]
            return text, row

    def test_docx_independent_numbered_items(self):
        lines = ["Used Python locally.", "Deployed Java service to production."]
        text, row = self.compare_file("example.docx", numbered_docx(lines))
        self.assertEqual(text.splitlines(), lines)
        self.assertEqual(row["verdict"], "confirm")
        source, = row["evidence"]
        self.assertEqual(source["line_id"], source["end_line"])
        self.assertIn(source["line_id"], (1, 2))
        self.assertEqual(source["text"], lines[source["line_id"] - 1])

    def test_pdf_wrapped_experience_cites_both_lines(self):
        with fitz.open() as doc:
            page = doc.new_page()
            page.insert_text((72, 72), "Projects")
            page.insert_text((72, 98), "- Deployed Python service")
            page.insert_text((82, 112), "to production.")
            raw = doc.tobytes()
        text, row = self.compare_file("example.pdf", raw)
        quote = "- Deployed Python service\nto production."
        self.assertEqual(text, "Projects\n" + quote)
        self.assertEqual(row["verdict"], "direct")
        source, = row["evidence"]
        self.assertEqual((source["line_id"], source["end_line"]), (2, 3))
        self.assertEqual(source["text"], quote)

    def test_pdf_independent_release_note_is_not_a_deployment_destination(self):
        first = "- Deployed Python service locally"
        release_note = "to production: Java service only"
        with fitz.open() as doc:
            page = doc.new_page()
            page.insert_text((72, 72), "Projects")
            page.insert_text((72, 98), first)
            page.insert_text((72, 115), release_note)
            raw = doc.tobytes()
        text, row = self.compare_file("release-note.pdf", raw)
        self.assertEqual(text.splitlines(), ["Projects", first, release_note])
        self.assertEqual(row["verdict"], "confirm")
        source, = row["evidence"]
        self.assertEqual((source["line_id"], source["end_line"]), (2, 2))
        self.assertEqual(source["text"], first)
