"""Reorder explicit, consecutive bullets inside one block. Copy facts verbatim."""
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass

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

# US Letter, with dimensions in PDF points.
LEFT, RIGHT, TOP, BOTTOM = 52, 560, 48, 744
INK = (0.10, 0.14, 0.17)
ACCENT = (0.10, 0.28, 0.30)
MUTED = (0.28, 0.33, 0.36)
ENTRY_SECTIONS = {"education", "experience", "work experience", "professional experience",
                  "internship experience", "projects", "research experience", "leadership experience"}
HEADINGS = SECTIONS | ENTRY_SECTIONS | {"summary", "professional summary", "profile", "publications",
                                       "awards", "honors", "languages", "volunteer experience"}
PUNCTUATION = str.maketrans({"•":"-", "●":"-", "▪":"-", "◦":"-", "–":"-", "—":"-",
                            "’":"'", "“":'"', "”":'"'})

@dataclass
class Row:
    # Text runs share a baseline. The vertical gap applies only inside a page.
    runs: list
    height: float
    gap: float = 0
    keep_next: bool = False
    rule_from: float = 0


def pdf(job, identity):
    import fitz

    text = identity.get("confirmed_text", "").strip()
    if not text:
        raise ValueError("请先在「我的简历」确认文字和段落，再导出。")
    fonts = {face: fitz.Font(face) for face in ("helv", "hebo", "tiro")}
    rows = []

    def paragraph(value, face="helv", size=11, color=INK, gap=0, x=LEFT, right=RIGHT,
                  keep=False, marker=False):
        font = fonts[face]
        width = right - x
        lines = []
        current = ""
        for word in value.split():
            trial = (current + " " + word).strip()
            if current and font.text_length(trial, fontsize=size) > width:
                lines.append(current)
                current = ""
            if font.text_length(word, fontsize=size) > width:
                for char in word:
                    if font.text_length(current + char, fontsize=size) > width:
                        lines.append(current)
                        current = ""
                    current += char
            else:
                current = (current + " " + word).strip()
        if current:
            lines.append(current)
        for i, line in enumerate(lines):
            runs = [(x, line, face, size, color)]
            if marker and i == 0:
                runs.insert(0, (LEFT + 2, "·", "hebo", size, ACCENT))
            rows.append(Row(runs, size * 1.38, gap if i == 0 else 0,
                            keep or (i == 0 and len(lines) > 1)))

    section = ""
    section_start = False
    space = 0
    entry_starts = []
    boundaries = []
    for raw in order(text, job):
        if not raw.strip():
            space = 7
            continue
        value = unicodedata.normalize("NFKC", raw.strip()).translate(PUNCTUATION)
        if any(ord(c) > 255 for c in value):
            raise ValueError("当前 PDF 模板只支持英文，请确认本地简历文字。")
        heading = value.rstrip(":").lower()
        bullet = BULLET.match(raw)
        if heading in HEADINGS:
            boundaries.append(len(rows))
            if rows:
                rows[-1].keep_next = False
            section = heading
            section_start = True
            paragraph(value, "tiro", 18, ACCENT, gap=19, keep=True)
            rows[-1].rule_from = LEFT + fonts["tiro"].text_length(value, fontsize=18) + 13
        elif bullet:
            # The source marker may be a non-ASCII bullet with no following space.
            content = unicodedata.normalize("NFKC", bullet[1]).translate(PUNCTUATION)
            paragraph(content, gap=max(4, space), x=LEFT + 16, marker=True)
            section_start = False
        elif not rows and len(value) <= 55 and len(value.split()) <= 6 and "@" not in value:
            paragraph(value, "tiro", 34, INK, keep=True)
        elif not section and len(rows) == 1 and rows[0].runs[0][3] == 34:
            paragraph(value, size=12, color=ACCENT, gap=3)
        elif section in ENTRY_SECTIONS and (section_start or " | " in value):
            entry_starts.append(len(rows))
            boundaries.append(len(rows))
            if rows and not section_start:
                rows[-1].keep_next = False
            fields = value.split(" | ")
            paragraph(fields[0], "hebo", 12, gap=max(space, 3 if section_start else 10), keep=True)
            if len(fields) > 1:
                # Keep an ending date on the right when there is room for both fields.
                meta = " | ".join(fields[1:-1])
                tail = fields[-1]
                tail_x = RIGHT - fonts["helv"].text_length(tail, fontsize=10.5)
                if meta and re.search(r"\b(?:19|20)\d{2}\b|\bpresent\b", tail, re.I) and (
                        LEFT + fonts["helv"].text_length(meta, fontsize=10.5) + 18 <= tail_x):
                    paragraph(meta, size=10.5, color=MUTED, gap=1)
                    rows[-1].runs.append((tail_x, tail, "helv", 10.5, MUTED))
                else:
                    paragraph(" | ".join(fields[1:]), size=10.5, color=MUTED, gap=1)
                rows[-1].keep_next = True
            section_start = False
        else:
            paragraph(value, gap=max(3, space), color=INK if section else MUTED)
            section_start = False
        space = 0

    # Move a short role and its bullets together when they fall across a page break.
    entries = set(entry_starts)
    for start, end in zip(boundaries, boundaries[1:] + [len(rows)]):
        if start in entries and sum(row.height + row.gap for row in rows[start:end]) <= 132:
            for row in rows[start:end - 1]:
                row.keep_next = True

    heights = [row.height for row in rows]
    for i in range(len(rows) - 2, -1, -1):
        if rows[i].keep_next:
            heights[i] += rows[i + 1].gap + heights[i + 1]

    with fitz.open() as doc:
        page = doc.new_page(width=612, height=792)
        y = TOP
        for i, row in enumerate(rows):
            required = heights[i] if heights[i] <= BOTTOM - TOP else row.height
            if y > TOP and y + row.gap + required > BOTTOM:
                page = doc.new_page(width=612, height=792)
                y = TOP
            if y > TOP:
                y += row.gap
            baseline = y + max(run[3] for run in row.runs)
            for x, value, face, size, color in row.runs:
                page.insert_text((x, baseline), value, fontname=face, fontsize=size, color=color)
            if row.rule_from and row.rule_from < RIGHT:
                page.draw_line((row.rule_from, baseline - 5), (RIGHT, baseline - 5),
                               color=(0.72, 0.77, 0.77), width=0.55)
            y += row.height
        return doc.tobytes(garbage=4, deflate=True)
