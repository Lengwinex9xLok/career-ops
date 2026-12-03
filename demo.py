"""Loopback-only Career Ops dashboard (Python 3.11+, optional PDF export)."""
import argparse
import json
import re
import secrets
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit
import career
import forms_preview
import review_packet
import resume_export

ROOT = career.ROOT
EXAMPLES = [
    dict(id="sample-risk", company="Example Re", title="Catastrophe Risk Analyst",
         location="Example role · not an opening", lane="Insurance risk", url="",
         description="Analyze geographic risk exposure and validate statistical models. Document assumptions and present model limitations. Python and SQL preferred.", flags=[]),
    dict(id="sample-ai", company="Example Labs", title="Applied AI Evaluation Analyst",
         location="Example role · not an opening", lane="Applied AI", url="",
         description="Evaluate retrieval and reranking, analyze false positives and false negatives, and document tradeoffs in quality, latency, and cost.", flags=[]),
]
LOCK = threading.RLock()
TOKEN = secrets.token_urlsafe(24)
PROFILE = career.DATA/"profile.json"
REVIEW = career.DATA/"review.json"
ANSWER_FIELDS = {
    "first_name":"名（英文）",
    "last_name":"姓（英文）",
    "email":"申请邮箱",
    "phone":"联系电话",
    "target_graduation":"预计毕业",
    "start_date":"可入职日期",
    "work_authorization":"工作授权",
    "sponsorship":"现在或将来是否需要 sponsorship",
    "resume_label":"准备使用的简历版本",
}

def profile():
    if not PROFILE.exists():
        return {"evidence":{"S01":"Example only: cleaned and validated a public sample dataset."},
                "lane_evidence":{j["lane"]:["S01"] for j in EXAMPLES}}
    return career.read_json(PROFILE,{})

def batch():
    current={career.job_key(j):j for j in listing()["jobs"]}
    return {"items":[j | {"bullets":draft(current.get(career.job_key(j),j))["bullets"]}
                     for j in career.read_json(REVIEW,[])],
            "answers":{k:profile().get(k,"") for k in ANSWER_FIELDS},
            "fields":ANSWER_FIELDS}

def settings():
    rules=career.load_rules()
    return {"boards":career.read_json(ROOT/"boards.json",[]),"rules":rules}

def review_item(job):
    return {k:job.get(k,"") for k in ("id","company","title","location","lane","url","matched","flags") if k in job}

def update_batch(body):
    op=body.get("op")
    items=career.read_json(REVIEW,[])
    if op=="save_answers":
        values=body.get("answers")
        if not isinstance(values,dict) or any(k not in ANSWER_FIELDS or not isinstance(v,str) or len(v)>300 for k,v in values.items()):
            raise ValueError("请检查答案长度。")
        p=profile();p.update({k:v.strip() for k,v in values.items()});career.save(PROFILE,p)
    elif op=="remove":
        career.save(REVIEW,[j for j in items if (j["company"],j["id"])!=(body.get("company"),body.get("id"))])
    elif op in {"start_apply","finish_apply"}:
        if body.get("sample") is not False:
            raise ValueError("示例岗位不能进入投递流程。")
        j=next((j for j in items if (j["company"],j["id"])==(body.get("company"),body.get("id"))),None)
        if j is None:
            raise ValueError("先将岗位加入待投批次。")
        if op=="start_apply":
            select(body)
        elif j.get("apply_stage") not in {"in_progress","awaiting_receipt"}:
            raise ValueError("请先标记正在填写。")
        j["apply_stage"]="in_progress" if op=="start_apply" else "awaiting_receipt"
        career.save(REVIEW,items)
    elif op=="record_receipt":
        receipt=body.get("receipt")
        if body.get("confirmed") is not True or not isinstance(receipt,str) or not 5<=len(receipt.strip())<=300:
            raise ValueError("先确认已收到雇主回执，再填回执号或邮件主题。")
        j=next((j for j in items if (j["company"],j["id"])==(body.get("company"),body.get("id"))),None)
        if j is None: raise ValueError("这个岗位不在当前待投批次。")
        log=career.DATA/"submitted.json"
        history=career.read_json(log,[])
        prior=next((row for row in history if row.get("id") and career.job_key(row)==career.job_key(j)),None)
        if prior is None:
            if career.duplicate(j,history):
                raise ValueError("可能已经投过。请先核对公司、岗位和编号。")
            history.append({k:j[k] for k in ("company","title","id","url","location")} |
                           {"receipt":receipt.strip(),"date":str(career.dt.date.today()),"status":"submitted"})
            career.save(log,history)
        career.save(REVIEW,[row for row in items if career.job_key(row)!=career.job_key(j)])
    elif op=="suggest":
        current=listing()
        if current["sample"] or len(items)>=3:
            return batch()
        existing={career.job_key(j) for j in items}
        p=profile()
        candidates=[]
        for j in current["jobs"]:
            if (career.job_key(j) in existing or
                any(f!="graduate/program title" for f in career.flags(j))):
                continue
            score=review_packet.ranking(j,p)
            if score:
                candidates.append((score,j))
        candidates.sort(key=lambda item: -item[0])
        additions=[review_item(j) for _,j in candidates[:3-len(items)]]
        if additions:
            career.save(REVIEW,items+additions)
    elif op=="add":
        if body.get("sample") is True:
            raise ValueError("示例岗位不能加入真实待投批次。")
        j=select(body)
        if any((x["company"],x["id"])==(j["company"],j["id"]) for x in items):
            return batch()
        if len(items)>=3:
            raise ValueError("每批上限 3 个岗位。先移除一个再加。")
        items.append(review_item(j));career.save(REVIEW,items)
    else:
        raise ValueError("未知的队列操作。")
    return batch()

def listing():
    jobs,held=career.dashboard_jobs()
    discovered, discovery=resume_search.dashboard()
    history=career.read_json(career.DATA/"submitted.json",[])
    by_id={career.job_key(j):j for j in jobs}
    canon=lambda u: urlsplit(u)._replace(query="",fragment="").geturl().rstrip("/")
    by_url={canon(j["url"]):j for j in jobs}
    fresh=[]
    for job in discovered:
        if career.duplicate(job,history): continue
        item=by_id.get(career.job_key(job)) or by_url.get(canon(job["url"]))
        if item is not None:
            item["also_discovered"]=True
        else:
            fresh.append(job)
    value=resume_search.evidence(resume_library.stored())
    jobs=[dict(j,resume_match=resume_search.match_details(j,value)) for j in fresh+jobs]
    scan=career.read_json(career.OUT/"last_scan.json",{})
    has_data=bool(jobs or (career.OUT/"queue.json").is_file())
    return dict(jobs=jobs if has_data else EXAMPLES,sample=not has_data,scan=scan,discovery=discovery,curatedHeld=held,
                history=len(career.read_json(career.DATA/"submitted.json",[])))

def select(body):
    rows=listing()
    for j in rows["jobs"]:
        if j["id"]==body.get("id") and j["company"]==body.get("company") and rows["sample"] is body.get("sample"):
            return j
    raise ValueError("岗位列表已更新，请刷新后再选。")

def draft(j):
    p=profile()
    return review_packet.draft(j,p)

import resume_library
import resume_search

class Handler(BaseHTTPRequestHandler):
    def respond(self,status,data,mime="application/json",download=None):
        raw=(json.dumps(data,ensure_ascii=False).encode() if mime=="application/json" else data)
        self.send_response(status)
        self.send_header("Content-Type",mime if download else mime+"; charset=utf-8")
        if download:
            self.send_header("Content-Disposition",f'attachment; filename="{download}"')
        self.send_header("Content-Length",str(len(raw)))
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Content-Security-Policy","default-src 'self'; style-src 'self'; script-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(raw)
    def local_host(self):
        return self.headers.get("Host") in {f"127.0.0.1:{self.server.server_port}",f"localhost:{self.server.server_port}"}
    def do_GET(self):
        if not self.local_host():
            return self.respond(403,{"error":"Local only"})
        path=urlsplit(self.path).path
        routes={"/":("index.html","text/html"),"/style.css":("style.css","text/css"),"/app.js":("app.js","text/javascript")}
        if path in routes:
            name,mime=routes[path]
            return self.respond(200,(ROOT/"web"/name).read_bytes(),mime)
        if path=="/api/jobs":
            try:
                with LOCK:
                    data=listing()
                data["token"]=TOKEN
                return self.respond(200,data)
            except (ValueError, OSError, TypeError, re.error):
                return self.respond(400,{"error":"无法载入岗位，请检查本地配置文件。"})
        if path in {"/api/settings","/api/batch"}:
            try:
                with LOCK:
                    data=settings() if path=="/api/settings" else batch()
                return self.respond(200,data)
            except (ValueError, OSError, TypeError, re.error):
                return self.respond(400,{"error":"无法读取配置，请检查 JSON 或正则格式。"})
        return self.respond(404,{"error":"Not found"})
    def do_POST(self):
        expected=f"http://{self.headers.get('Host')}"
        if (not self.local_host() or self.headers.get("Origin")!=expected or not
            secrets.compare_digest(self.headers.get("X-Career-Token",""),TOKEN)):
            return self.respond(403,{"error":"请从本地看板操作。"})
        try:
            size=int(self.headers.get("Content-Length","0"))
            max_size = (7*1024*1024 if self.path=="/api/my-resume/import" else (150000 if self.path=="/api/my-resume/confirm" else 8192))
            if not 2<=size<=max_size or self.headers.get_content_type()!="application/json":
                raise ValueError("Invalid request")
            body=json.loads(self.rfile.read(size))
            if not isinstance(body,dict):
                raise ValueError("Invalid request")
            if self.path.startswith("/api/my-resume"):
                with LOCK:
                    if self.path=="/api/my-resume":
                        return self.respond(200,resume_library.public(resume_library.stored()))
                    if self.path=="/api/my-resume/import":
                        return self.respond(200,resume_library.import_doc(body))
                    if self.path=="/api/my-resume/confirm":
                        return self.respond(200,resume_library.confirm(body))
                    if self.path=="/api/my-resume/original":
                        raw,mime,name=resume_library.original()
                        return self.respond(200,raw,mime,name)
            if self.path=="/api/discover":
                if not LOCK.acquire(blocking=False):
                    return self.respond(409,{"error":"已有扫描或简历操作在运行，请稍后重试。"})
                try:
                    resume_search.run(resume_library.stored())
                    return self.respond(200,listing())
                finally:
                    LOCK.release()
            if self.path=="/api/scan":
                if not LOCK.acquire(blocking=False):
                    return self.respond(409,{"error":"已有一次扫描在运行。"})
                try:
                    # Preserve last known queue on all-board failure.
                    previous={n:(career.OUT/n).read_bytes() for n in ("queue.json","latest.md") if (career.OUT/n).is_file()}
                    failed=career.scan()
                    if failed:
                        for n in ("queue.json","latest.md"):
                            p=career.OUT/n
                            if n in previous:
                                p.write_bytes(previous[n])
                            else:
                                p.unlink(missing_ok=True)
                    result=listing()
                    result["scan"]=career.read_json(career.OUT/"last_scan.json",{})
                    result["scan"]["allFailed"]=bool(failed)
                    career.save(career.OUT/"last_scan.json",result["scan"])
                finally:
                    LOCK.release()
                return self.respond(200,result)
            if self.path=="/api/form-preview":
                with LOCK:
                    j=select(body)
                    if body.get("sample"):
                        raise ValueError("示例岗位不连接官网。")
                    answers=profile()
                return self.respond(200,forms_preview.preview(j,answers))
            if self.path=="/api/resume-pdf":
                with LOCK:
                    if body.get("sample") is not False:
                        raise ValueError("Sample jobs cannot export a personal resume.")
                    j=select(body)
                    saved=resume_library.stored()
                    identity={"name":profile().get("first_name","")+" "+profile().get("last_name",""),
                              "confirmed_text":saved.get("confirmed_text","")}
                try:
                    raw=resume_export.pdf(j,identity)
                except ImportError:
                    return self.respond(503,{"error":"无法导出英文简历：本机缺少 PyMuPDF。"})
                except ValueError as exc:
                    return self.respond(422,{"error":str(exc)})
                safe="-".join(re.findall(r"[A-Za-z0-9_]+",f"{identity['name']}-{j['company']}-{j['id']}"))[:100]
                return self.respond(200,raw,"application/pdf",f"{safe or 'resume'}-Resume.pdf")
            if self.path=="/api/review-packet":
                with LOCK:
                    if body.get("sample") is not False:
                        raise ValueError("\u793a\u4f8b\u5c97\u4f4d\u4e0d\u5bfc\u51fa\u771f\u5b9e\u7533\u8bf7\u5305\u3002")
                    j=select(body)
                    answers=profile()
                try:
                    raw=review_packet.pdf(j,answers)
                except ValueError as exc:
                    if str(exc).startswith("PDF export needs"):
                        return self.respond(503,{"error":str(exc)})
                    raise
                safe="-".join(re.findall(r"[A-Za-z0-9_]+", f"{j['company']}-{j['id']}"))[:90] or "role"
                return self.respond(200,raw,"application/pdf",f"review-{safe}.pdf")
            if self.path=="/api/draft":
                with LOCK:
                    return self.respond(200,draft(select(body)))
            if self.path=="/api/batch":
                with LOCK:
                    return self.respond(200,update_batch(body))
            return self.respond(404,{"error":"Not found"})
        except (ValueError, KeyError, TypeError, re.error) as e:
            detail=str(e)
            return self.respond(400,{"error":detail if re.search(r"[\u4e00-\u9fff]",detail) else "无法读取请求或配置，请检查 JSON 和规则。"})
        except OSError:
            return self.respond(502,{"error":"无法读取本地文件或刷新队列，请重试。"})

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--port",type=int,default=8765)
    p.add_argument("--open",action="store_true")
    args=p.parse_args()
    try:
        server=ThreadingHTTPServer(("127.0.0.1",args.port),Handler)
    except OSError:
        p.exit(1,"Port unavailable. Try: python demo.py --port 8766 --open\n")
    url=f"http://127.0.0.1:{server.server_port}"
    print(f"Career Ops: {url}  (Ctrl+C to stop)",flush=True)
    if args.open: webbrowser.open(url)
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally: server.server_close()

if __name__=="__main__":
    main()
