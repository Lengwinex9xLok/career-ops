"""Reorder explicit, consecutive bullets inside one block. Copy facts verbatim."""
import re
import unicodedata
from collections import Counter

BULLET=re.compile(r"^\s*(?:[•●▪◦]|[-*]\s+)\s*(.+)")
WORD=re.compile(r"[a-z0-9][a-z0-9+#]{2,}")
SECTIONS={"education","experience","work experience","professional experience","internship experience","projects","skills","technical skills","certifications"}

def order(text, job):
    jd=Counter(WORD.findall((job.get("title","")+" "+job.get("description","")).lower()))
    out=[]
    group=[]
    def flush():
        group.sort(key=lambda line:-sum(min(3,jd[w]) for w in set(WORD.findall(line.lower()))))
        out.extend(group)
        group.clear()
    for line in text.splitlines():
        if BULLET.match(line): group.append(line)
        else: flush();out.append(line)
    flush()
    return out

def pdf(job, identity):
    import fitz
    text=identity.get("confirmed_text","").strip()
    if not text:
        raise ValueError("请先在「我的简历」确认文字和段落，再导出。")
    doc=fitz.open()
    font=fitz.Font("helv")
    page=None
    y=741
    for raw in order(text,job):
        if not raw.strip():
            y+=5
            continue
        # This first template is English; reject characters the template cannot render.
        line=unicodedata.normalize("NFKC",raw).translate(str.maketrans({"•":"-","●":"-","▪":"-","◦":"-","–":"-","—":"-","’":"'","“":'"',"”":'"'}))
        if any(ord(c)>255 for c in line):
            raise ValueError("当前 PDF 模板只支持英文，请确认本地简历文字。")
        section=raw.strip().lower().rstrip(":") in SECTIONS
        size=12 if section else 10.5
        current=""
        for word in line.split():
            for start in range(0,len(word),45):
                fragment=word[start:start+45]
                trial=(current+" "+fragment).strip()
                if current and font.text_length(trial,fontsize=size)>500:
                    if y>740: page=doc.new_page(width=612,height=792);y=54
                    page.insert_text((55,y),current,fontsize=size,fontname="hebo" if section else "helv")
                    y+=15;current=fragment
                else: current=trial
        if current:
            if y>740: page=doc.new_page(width=612,height=792);y=54
            page.insert_text((55,y),current,fontsize=size,fontname="hebo" if section else "helv")
            y+=19 if section else 15
    try: return doc.tobytes(garbage=4,deflate=True)
    finally:doc.close()
