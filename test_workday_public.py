import unittest,json,datetime as dt
import workday_public as w
import resume_search as s

URL="https://example.wd5.myworkdayjobs.com/en-US/Careers/job/Boston-MA/UX-Designer_R-1234"
PAYLOAD={"@type":"JobPosting","title":"UX Designer","description":"Usability testing and Figma design systems.",
         "identifier":{"value":"R-1234"},"hiringOrganization":{"name":"Example Inc"},
         "jobLocation":{"address":{"addressLocality":"Boston","addressRegion":"MA","addressCountry":"US"}}}

class WorkdayTests(unittest.TestCase):
    def test_url_and_json_ld(self):
        p=w.parse_url(URL+"?source=ignored")
        self.assertTrue(p)
        self.assertEqual(w.canonical(p),URL)
        self.assertEqual(s.identity(URL),("workday",p[0],URL))
        for bad in (URL.replace("example.wd5.myworkdayjobs.com","example.wd5.myworkdayjobs.com.invalid"),URL.replace("/Boston-MA/","/%2e%2e/"),URL.replace("https:","http:")):
            self.assertIsNone(w.parse_url(bad))
        code=lambda data: "<script type='application/ld+json'>"+json.dumps(data)+"</script>"
        row=w.from_html(p,code({"@graph":[PAYLOAD]}))
        self.assertEqual((row["id"],row["company"],row["location"]),("R-1234","Example Inc","Boston, MA, US"))
        self.assertIsNone(w.from_html(p,code(dict(PAYLOAD,validThrough="2020-01-01")),dt.date(2026,12,3)))
        self.assertIsNone(w.from_html(p,code(dict(PAYLOAD,identifier={"value":"R-9876"}))))
        self.assertIsNone(w.from_html(p,"<h1>Not Found</h1>"))
    def test_two_backgrounds_and_private_query(self):
        design="Private Name email@example.invalid\nDesigned usability testing in Figma; delivered wireframe and design system."
        fin="Private Name email@example.invalid\nActuarial reserving, IBNR and earned premiums in Python, SQL.\nWeather basis risk."
        a=s.tracks(design);b=s.tracks(fin)
        self.assertEqual([x["key"] for x in a],["design"])
        self.assertIn("actuarial",[x["key"] for x in b])
        self.assertNotIn("credit-risk",[x["key"] for x in b])
        self.assertIn("structured-finance",[x["key"] for x in b])
        self.assertNotIn("design",[x["key"] for x in b])
        self.assertNotIn("Private Name",repr(s.make_queries(a,design)))
        self.assertNotIn("example.invalid",repr(s.make_queries(a,design)))
        self.assertIn("ux designer",repr(s.make_queries(a,design)))
