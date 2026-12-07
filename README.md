# Career Ops

A local, read-only job search tool. The starter contains no resumes, applicant
information, application history, private exports, or keys.

1. On Windows, extract or clone the repository to a writable folder and
   double-click `Start-Career-Demo.cmd`. On first launch it finds Python 3.11+
   (or installs Python 3.13 for your user through WinGet), creates
   `.career-venv` in this folder, and installs the PDF dependency. Allow internet
   access for setup. If WinGet is unavailable, install Python 3.11+ and double-click again.
   Later launches reuse that environment and open the workbench in your browser.
2. Configure your own Tavily key as the user environment variable
   TAVILY_API_KEY (do not put it in the source tree). You can skip this
   step to preview resume extraction without live search.
3. Use the workbench tab opened by the launcher. The launcher
   checks the workbench version and workspace. If port 8766 is occupied by a
   different service, it opens an available workbench port starting at 8769.
   On the home page, 编辑求职目标 saves an optional career stage locally and a
   target job title that can be selected for search. After confirming a resume,
   用于推荐的经历 lets you choose which lines inform the direction suggestions.
4. Import a text-readable English PDF or DOCX locally. Confirm the extracted
   evidence, choose a recommended or catalog role, review that role's exact
   queries, then click 联网搜索 to send them to Tavily.
   删除本地简历 removes the app's local copy, extracted text and search cache.
5. Open a position to inspect each requirement against the confirmed resume.
   Select a requirement to highlight its original wording in the posting.
   Evidence rows show the supporting resume lines or what still needs checking.
   The chart counts these outcomes. Eligibility is checked separately.

The 求职偏好 button controls location, sponsorship, role level, experience,
employment, workplace and clearance filters. Preferences are stored locally and
apply to resume searches and watched boards. Country and role level appear in
the query preview. City filters and sponsorship preferences stay local.
Discovery derives role searches from the resume and covers public
Workday, Greenhouse, Ashby, Lever, SmartRecruiters, Workable and Personio postings.
No employer list is required. Workday reads public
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
  separate unverified Workday links, per-requirement evidence, and local PDF draft.
- Setup: your own Tavily key is required for live discovery; there is no hosted
  backend in this starter. Reads may be rate-limited. Results are a shortlist,
  not an exhaustive census nor a guarantee of eligibility.
- Application workflow: official link, user-confirmed answers and local receipt
  tracking. No automated submission. Future prefill/submit integrations should
  use supported employer flows, present the exact information for review,
  and record a submission only after an official receipt.

Do not commit resumes, generated PDFs, local user data or keys.

Run python -B -m unittest discover for the isolated tests.

### 按简历跨公司找岗

常规工作台首页的「根据简历推荐职位方向」根据确认的简历在本机列出方向、关键词和对应行号。选择推荐方向，或从完整方向列表补选，预览搜索词后点「联网搜索」。每次只搜索所选方向，候选优先展示有直接或可迁移简历证据的岗位。公司随搜索命中而变，`boards.json` 可以为空。联网发现使用 `TAVILY_API_KEY`。

| 新增发现来源 | 岗位核验方式 |
|---|---|
| SmartRecruiters | 从命中链接取公司标识与岗位号，读取公开详情，核对 active、PUBLIC、岗位号和官网链接。[Posting API](https://developers.smartrecruiters.com/docs/endpoints) |
| Workable | 从带雇主标识的链接取 shortcode，在该雇主的公开职位列表核对，并读取正文。仅含 shortcode 的短链接尚不解析。[公开职位接口](https://help.workable.com/hc/en-us/articles/115012771647-Using-the-Workable-API-to-create-a-careers-page) |
| Personio | 从 .de 或 .com 职位地址取租户和岗位号，在其公开英文 XML feed 核对职位、办公室和 JD。[公开职位 XML](https://developer.personio.de/docs/retrieving-open-job-positions) |

每轮最多发起 10 个基于简历的查询，综合搜索与分平台搜索共享预算。只有搜索实际命中、在官网核验到并通过原有筛选的岗位才能进入本轮最多 20 条候选。页面按招聘来源列出本轮候选数。

### 逐条简历证据（本地）

双击 Start-Evidence-Demo.cmd 打开内置虚构案例。默认使用本机端口 8767，已占用时使用 8768。选 Forecasting Analyst 查看四种证据判定。年限案例依次是 Named Python（隔句点名）、Paired either（指向两项）、Unspecified pair（两项未点名）、Three with either（三项指代不清）。展开年限要求的补证说明，点击引文即可在 JD 中高亮对应原句。演示使用内置简历，可随时关闭后重开。

常规工作台仍由 Start-Career-Demo.cmd 打开。真实岗位只使用已确认的简历正文。未解析的要求保留供核对，技能清单仅支持熟悉程度。逐条证据判定在本地运行。
