import unittest
from io import BytesIO

import httpx
from docx import Document

from api.extract import extract
from api.jobs import make, qualifies, rank, validate
from api.schemas import Filters, Role, Targets


class JobTests(unittest.IsolatedAsyncioTestCase):
    async def test_only_direct_live_robots_compliant_links_survive(self):
        def respond(request):
            if request.url.path == "/robots.txt":
                return httpx.Response(200, text="User-agent: *\nDisallow: /demo/jobs/2")
            if request.url.path.endswith("/1"):
                return httpx.Response(200, headers={"content-type": "text/html"}, text="<h1>Graduate Analyst</h1>")
            if request.url.path.endswith("/3"):
                return httpx.Response(200, headers={"content-type": "text/html"}, text="<h1>This posting is closed</h1>")
            if request.url.path.endswith("/4"):
                return httpx.Response(302, headers={"location": "https://unapproved.example/post"})
            return httpx.Response(404)
        items = [make("Greenhouse", "Graduate Analyst", "demo", "India", f"https://job-boards.greenhouse.io/demo/jobs/{i}") for i in range(1, 6)]
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            result = await validate(client, items)
        self.assertEqual([j.url for j in result.jobs], [items[0].url])
        self.assertEqual(result.rejected, 4)

    def test_rank_and_filter(self):
        job = make("Greenhouse", "Graduate Data Analyst", "demo", "Remote – India", "https://job-boards.greenhouse.io/demo/jobs/1", "SQL and Python")
        targets = Targets(roles=[Role(title="Data Analyst", seniority="entry", keywords=["SQL", "Python"], locations=[])])
        self.assertEqual(rank(job, targets), 100)
        self.assertTrue(qualifies(job, Filters(location="India", remote="remote")))
        self.assertFalse(qualifies(job, Filters(min_salary=100_000)))
        self.assertFalse(qualifies(job, Filters(location="London")))

    def test_docx_text_extraction(self):
        doc = Document()
        doc.add_paragraph("Example Graduate with a bachelor's degree and SQL skills.")
        stream = BytesIO()
        doc.save(stream)
        self.assertIn("SQL skills", extract(stream.getvalue(), "docx"))
