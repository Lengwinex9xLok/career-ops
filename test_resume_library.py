import base64, io, json, tempfile, threading, unittest, urllib.error, urllib.request, zipfile
from pathlib import Path
from unittest.mock import patch
import fitz
import demo, career, resume_library

def docx():
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,"w") as z:
        z.writestr("[Content_Types].xml","<Types/>")
        z.writestr("word/document.xml",f'<w:document xmlns:w="{resume_library.WORD.strip("{}")}"><w:body><w:p><w:r><w:t>Credit risk and cash flow modeling</w:t></w:r></w:p></w:body></w:document>')
    return buf.getvalue()

class ResumeLibraryTests(unittest.TestCase):
    def test_local_http_import_confirm_original_and_replacement(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(career,"DATA",Path(tmp)):
            s=demo.ThreadingHTTPServer(("127.0.0.1",0),demo.Handler)
            th=threading.Thread(target=s.serve_forever,daemon=True)
            th.start()
            endpoint=f"http://127.0.0.1:{s.server_port}"
            def call(path, body=None, method="POST", token=demo.TOKEN, origin=endpoint):
                return urllib.request.urlopen(urllib.request.Request(endpoint+path,
                    data=json.dumps(body or {}).encode() if method=="POST" else None,
                    method=method,headers={"Content-Type":"application/json","Origin":origin,"X-Career-Token":token}),timeout=5)
            def read(path,body=None,**kw):
                with call(path,body,**kw) as res:return json.load(res)
            def put(name,raw):
                return read("/api/my-resume/import",{"name":name,"content":base64.b64encode(raw).decode()})
            try:
                with self.assertRaises(urllib.error.HTTPError) as e:
                    call("/api/my-resume",origin="https://example.com")
                self.assertEqual(e.exception.code,403)
                self.assertEqual(read("/api/my-resume"),{})
                raw=docx()
                r=put("test.docx",raw)
                self.assertIn("Credit risk",r["text"])
                self.assertNotIn("content",r)
                with call("/api/my-resume/original") as res:
                    self.assertEqual(res.read(),raw)
                with self.assertRaises(urllib.error.HTTPError) as e:
                    call("/api/my-resume/original",method="GET")
                self.assertEqual(e.exception.code,404)
                self.assertTrue(read("/api/my-resume/confirm",{"revision":r["imported"],"text":"Credit risk and Python"})["confirmed"])
                verified=read("/api/my-resume")
                self.assertEqual(verified["confirmed_text"],"Credit risk and Python")
                self.assertIn("credit risk analyst",verified["search_directions"])
                with self.assertRaises(urllib.error.HTTPError) as e:put("broken.pdf",b"not pdf")
                self.assertEqual(e.exception.code,400)
                self.assertEqual(read("/api/my-resume")["name"],"test.docx")
                with fitz.open() as doc:
                    doc.new_page().insert_text((70,70),"Catastrophe risk and actuarial reserving")
                    p=put("test.pdf",doc.tobytes())
                self.assertIn("actuarial reserving",p["text"])
                self.assertFalse(p["confirmed"])
                with self.assertRaises(urllib.error.HTTPError) as e:
                    call("/api/my-resume/confirm",{"revision":r["imported"],"text":"stale"})
                self.assertEqual(e.exception.code,400)
                self.assertFalse((Path(tmp)/"submitted.json").exists())
            finally:
                s.shutdown();s.server_close();th.join()
