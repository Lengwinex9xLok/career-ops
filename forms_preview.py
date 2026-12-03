"""Read-only Greenhouse question previews. No employer POST or uploads."""
import json
import re
from urllib.request import Request,urlopen
import career

KNOWN={"first_name":"first_name","last_name":"last_name","email":"email","phone":"phone"}

def import_questions(raw, profile):
    if not isinstance(raw.get("questions"),list) or not raw["questions"]:
        raise ValueError("官网接口没有提供表单字段，请到官网确认。")
    rows=[]
    for q in raw["questions"]:
        if not isinstance(q,dict): continue
        label=career.clean(q.get("label") or "")[:400]
        fields=[x for x in q.get("fields",[]) if isinstance(x,dict)]
        if not label or not fields: continue
        names={x.get("name") for x in fields}
        required=bool(q.get("required"))
        value=""
        if len(fields)==1 and len(names)==1 and fields[0].get("type")=="input_text":
            key=KNOWN.get(fields[0].get("name"))
            if key and label.strip().lower()=={
                "first_name":"first name","last_name":"last name","email":"email","phone":"phone"
            }[key]:
                value=profile.get(key,"") if isinstance(profile.get(key),str) else ""
        state="已确认资料 · 仅本地预填" if value else "待确认"
        if "resume" in names or "resume_text" in names:
            state="简历待选 · 不上传"
        if any(re.search(r"sponsor|authoriz|immigration|visa|citizen|certif|consent|gender|race|ethnic|signature|veteran|disab",label,re.I) for _ in [0]):
            value="";state="需本人核对"
        rows.append(dict(label=label,required=required,value=value,state=state))
    if not rows:
        raise ValueError("未读到可展示的字段，请到官网确认。")
    return dict(fields=rows,has_extra=any(raw.get(k) for k in ("location_questions","data_compliance","demographic_questions","compliance")))

def board_for(job):
    pk=str(job.get("id",""))
    if not re.fullmatch(r"[0-9]{1,20}",pk): return None
    matches=[b for b in career.read_json(career.ROOT/"boards.json",[]) if b.get("ats")=="greenhouse" and
          career.norm(b.get("company",""))==career.norm(job["company"]) and re.fullmatch(r"[A-Za-z0-9_-]+",b.get("token",""))]
    if len(matches)!=1 or job.get("source")=="curated": return None
    return matches[0]["token"],pk

def preview(job, profile):
    found=board_for(job)
    if not found:
        raise ValueError("这版只支持已配置的 Greenhouse 公开岗位。")
    board,pk=found
    url=f"https://boards-api.greenhouse.io/v1/boards/{board}/jobs/{pk}?questions=true"
    with urlopen(Request(url,headers={"User-Agent":"CareerOps read-only form preview"}),timeout=10) as r:
        raw=json.loads(r.read(2000000))
    if not isinstance(raw,dict) or str(raw.get("id"))!=pk:
        raise ValueError("返回的岗位号不匹配，请到官网确认。")
    return import_questions(raw,profile)
