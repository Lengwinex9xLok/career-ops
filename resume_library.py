"""Local resume import, inspection and explicitly confirmed search evidence."""
import base64, binascii, io, re, zipfile
import datetime as dt
from pathlib import PurePosixPath
from xml.etree import ElementTree as ET
import career

MAX_BYTES = 5 * 1024 * 1024
MAX_TEXT = 24000
TYPES = {"pdf":"application/pdf",
         "docx":"application/vnd.openxmlformats-officedocument.wordprocessingml.document"}
WORD = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"

def path():
    return career.DATA / "my_resume.json"

def stored():
    return career.read_json(path(), {})

def public(row):
    result = {k:row[k] for k in ("name","kind","size","imported","text","confirmed","confirmed_text") if k in row}
    if row.get("confirmed_text") or row.get("text"):
        import resume_search
        result["direction_evidence"] = [
            dict(role=t["aliases"][0],keywords=t["public_terms"],adjacent=bool(t.get("adjacent")))
            for t in resume_search.tracks(resume_search.evidence(row))[:8]
        ]
        result["search_directions"] = [d["role"] for d in result["direction_evidence"]]
    return result

def extract(kind, raw):
    if kind == "pdf":
        if not raw.startswith(b"%PDF-"):
            raise ValueError("这不是有效的 PDF 文件。")
        import fitz
        with fitz.open(stream=raw,filetype="pdf") as doc:
            if doc.needs_pass or doc.page_count > 12:
                raise ValueError("请使用不加密、最多 12 页的 PDF。")
            text = "\n".join(p.get_text(sort=True) for p in doc)
    else:
        with zipfile.ZipFile(io.BytesIO(raw)) as doc:
            item = doc.getinfo("word/document.xml")
            if item.file_size > 2 * 1024 * 1024 or "[Content_Types].xml" not in doc.namelist():
                raise ValueError("无法读取这个 Word 文档。")
            xml = doc.read(item)
        if b"<!DOCTYPE" in xml.upper() or b"<!ENTITY" in xml.upper():
            raise ValueError("不支持此 Word 文档格式。")
        root = ET.fromstring(xml)
        if root.tag != WORD + "document":
            raise ValueError("无法读取这个 Word 文档。")
        text = "\n".join("".join(n.text or "" for n in p.iter(WORD+"t")) for p in root.iter(WORD+"p"))
    lines = [" ".join(line.split()) for line in text.splitlines()]
    return "\n".join(line for line in lines if line)[:MAX_TEXT]

def import_doc(body):
    name = body.get("name")
    data = body.get("content")
    if not isinstance(name,str) or not isinstance(data,str):
        raise ValueError("请先选择一份简历。")
    name = PurePosixPath(name.replace("\\","/")).name[:180]
    kind = name.lower().rsplit(".",1)[-1]
    if kind not in TYPES:
        raise ValueError("请选择 PDF 或 DOCX 文件。")
    try:
        raw = base64.b64decode(data,validate=True)
    except (ValueError,binascii.Error) as exc:
        raise ValueError("文件没读完整，请重试。") from exc
    if not 0 < len(raw) <= MAX_BYTES:
        raise ValueError("文件大小必须在 5 MB 以内。")
    try:
        text = extract(kind,raw)
    except ImportError as exc:
        raise ValueError("本机缺少 PDF 读取组件 PyMuPDF。") from exc
    except ValueError:
        raise
    except (RuntimeError, zipfile.BadZipFile, KeyError, ET.ParseError, OSError) as exc:
        raise ValueError("这份文件无法读取，请换一份 PDF 或 DOCX。") from exc
    row = dict(name=name,kind=kind,size=len(raw),imported=dt.datetime.now().astimezone().isoformat(),
               text=text,content=data,confirmed=False,confirmed_text="")
    career.save(path(),row)
    return public(row)

def confirm(body):
    row = stored()
    selected = body.get("text")
    if not row or row.get("imported") != body.get("revision"):
        raise ValueError("简历已更新，请刷新后核对。")
    if not isinstance(selected,str) or not selected.strip() or len(selected)>MAX_TEXT:
        raise ValueError("请填写要保留的经历，最多 24,000 字符。")
    row.update(confirmed=True,confirmed_text=selected.strip())
    career.save(path(),row)
    return public(row)

def original():
    row = stored()
    if not row:
        raise ValueError("还没有导入原简历。")
    kind = row["kind"]
    safe = re.sub(r"[^A-Za-z0-9_.-]","-",row["name"]).strip(".-")
    if not safe or not safe.lower().endswith("."+kind):
        safe = "original-resume." + kind
    return base64.b64decode(row["content"],validate=True),TYPES[kind],safe
