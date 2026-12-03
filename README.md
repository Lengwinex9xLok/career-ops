# Career Ops

A local, read-only job search tool. The starter contains no resumes, applicant
information, application history, private exports, or keys.

1. Install Python 3.11+ and run python -m pip install -r requirements.txt.
2. Configure your own Tavily key as the user environment variable
   TAVILY_API_KEY (do not put it in the source tree). You can skip this
   step to preview resume extraction without live search.
3. Run python -B demo.py --port 8766 --open.
4. Upload a text-readable English PDF or DOCX. Inspect the extracted evidence
   and click the resume search button to retry. The original stays local.
5. Click a position to see shared JD keywords and unmatched terms. This is
   not a hiring probability. Different resumes produce different role searches
   from a shared vocabulary. Eligibility and relevance are separate checks.

Default discovery searches U.S. roles across supported public Workday,
Greenhouse, Ashby and Lever surfaces, not named companies. Workday reads public
job metadata from the hit itself; inaccessible or unsupported listings are not
counted as verified. No employer portal login or form submission is performed.
A fixed list is optional; to use that separate button, add authorized public
Greenhouse or Ashby boards to boards.json. Resume export is a first-pass English PDF for review. Confirm the extracted text
first. It keeps all entries, reorders only consecutive marked bullets towards the
JD, and never invents or rewrites facts. Review the layout before sending.
“Search on LinkedIn” opens that site's normal search with the public role name.
Career Ops never crawls or signs into LinkedIn.

## Scope and roadmap

- Working now: local PDF/DOCX upload, evidence-led queries, public job checks,
  separate unverified Workday links, keyword comparison, and local PDF draft.
- Setup: your own Tavily key is required for live discovery; there is no hosted
  backend in this starter. Reads may be rate-limited. Results are a shortlist,
  not an exhaustive census nor a guarantee of eligibility.
- Application workflow: official link, user-confirmed answers and local receipt
  tracking. No automated submission. Future prefill/submit integrations should
  use supported employer flows, present the exact information for review,
  and record a submission only after an official receipt.

Do not commit resumes, generated PDFs, local user data or keys.

Run python -B -m unittest discover for the isolated tests.
