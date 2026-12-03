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
            def execute(row): return original(row,finder=find,loader=load)
            original=rs.run
            try:
                row=post("/api/my-resume/import",{"name":"source.docx","content":docx(["SecretName, me@example.test","Actuarial reserving, IBNR, and loss ratio using Python and SQL"])})
                self.assertFalse(row["confirmed"])
                with self.assertRaises(HTTPError) as ctx: post("/api/discover",{},False)
                self.assertEqual(ctx.exception.code,403)
                with patch.object(rs,"run",side_effect=execute):
                    result=post("/api/discover",{})
                    new=[j for j in result["jobs"] if j.get("source")=="resume-discovery"]
                    self.assertEqual([(x["company"],x["id"]) for x in new],[("New Insurer","10")])
                    self.assertEqual(result["discovery"]["new_companies"],1)
                    self.assertEqual(result["discovery"]["added"],1)
                    result=post("/api/discover",{})
                    self.assertEqual(result["discovery"]["added"],0)
                with patch.dict(rs.os.environ,{"TAVILY_API_KEY":""}):
                    result=post("/api/discover",{})
                    self.assertEqual(result["discovery"]["status"],"missing_key")
                    self.assertEqual(result["jobs"][0]["id"],"10")
                post("/api/my-resume/import",{"name":"replacement.docx","content":docx(["React and TypeScript frontend"])})
                with urlopen(root+"/api/jobs") as r: result=json.load(r)
                self.assertFalse(any(x.get("source")=="resume-discovery" for x in result["jobs"]))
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
