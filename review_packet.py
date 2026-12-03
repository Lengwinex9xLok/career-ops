"""Deterministic, local-only application review packages. No network or submit code."""
import re
from urllib.parse import urlsplit

# Curated signals describe relevance, not qualifications or exact JD coverage.
SIGNALS = {
    "E03": {"reserving": r"\breserv(?:e|es|ing)\b|\bIBNR\b", "insurance": r"\b(?:insurance|actuarial|premiums?)\b", "SQL": r"\bSQL\b"},
    "E04": {"market analysis": r"\b(?:commodities|futures|basis risk|market risk|trade flows)\b"},
    "E05": {"model QA": r"\b(?:false positives?|false negatives?|thresholds?|image(?:ry)?|validation)\b"},
    "E07": {"hedging / exposure": r"\b(?:hedg\w*|basis risk|catastroph\w*|geographic|exposure)\b", "validation": r"\b(?:validation|out.of.sample)\b"},
    "E08": {"AI evaluation": r"\b(?:retrieval|rerank\w*|agent\w*|evaluat\w*)\b", "performance tradeoffs": r"\b(?:latency|benchmark\w*)\b"},
    "E09": {"market data": r"\b(?:market.data|time.series|Parquet|data quality|out.of.sample)\b", "Python": r"\bPython\b"},
}
CHECKS = (
    "Confirm the posting is still open and verify its requisition number.",
    "Confirm graduation window, start date and location with the official posting.",
    "Review the exact work-authorization and sponsorship wording; no answer is inferred.",
    "Verify employer-specific questions and declarations before submission.",
)

def draft(job, profile):
    evidence = profile.get("evidence", {})
    ids = list(dict.fromkeys(profile.get("lane_evidence", {}).get(job["lane"], [])))
    description = str(job.get("description", ""))[:18000]
    rows = []
    for k in ids:
        if k not in evidence or not isinstance(evidence[k], str) or not evidence[k].strip():
            continue
        matches = [label for label, pattern in SIGNALS.get(k, {}).items()
                   if re.search(pattern, description, re.I)]
        rows.append({"id": k, "text": evidence[k], "matches": matches})
    rows.sort(key=lambda b: -len(b["matches"]))  # original lane order breaks ties
    return {"mode": "rules", "bullets": rows[:6]}

def ranking(job, profile):
    title = job.get("title", "")
    # Keep broad engineering/quant roles available for manual review without
    # letting generic Python or AI keywords dominate an analyst-focused batch.
    if re.search(r"\b(?:software (?:engineer|developer)|quantitative (?:researcher|trader)|quant trader)\b", title, re.I):
        return 0
    return sum(len(b["matches"]) for b in draft(job, profile)["bullets"])

def pdf(job, profile):
    try:
        import fitz
    except ImportError as exc:
        raise ValueError("PDF export needs the optional PyMuPDF package.") from exc
    # Base-14 fonts do not cover arbitrary scripts. Fail over to explicit replacement
    # rather than losing the whole package on an imported Unicode title.
    def printable(s):
        return (str(s).replace("\u2013", "-").replace("\u2014", "-").replace("\u2019", "'")
                .replace("\u2018", "'").replace("\u201c", '"').replace("\u201d", '"')
                .encode("latin-1", "replace").decode("latin-1"))

    with fitz.open() as doc:
        page = None
        y = 0
        def paragraph(s, size=10, bold=False, gap=8):
            nonlocal page, y
            font = "hebo" if bold else "helv"
            line_height = size * 1.45
            words = printable(s).split()
            # Split unusually long URLs or single tokens at a measured boundary.
            lines, line = [], ""
            for word in words:
                while fitz.get_text_length(word, fontname=font, fontsize=size) > 510:
                    if line:
                        lines.append(line)
                        line = ""
                    n = 1
                    while n < len(word) and fitz.get_text_length(word[:n+1], fontname=font, fontsize=size) <= 510:
                        n += 1
                    lines.append(word[:n])
                    word = word[n:]
                candidate = f"{line} {word}".strip()
                if line and fitz.get_text_length(candidate, fontname=font, fontsize=size) > 510:
                    lines.append(line)
                    line = word
                else:
                    line = candidate
            if line:
                lines.append(line)
            for line in lines:
                if page is None or y > 735:
                    page = doc.new_page(width=612, height=792)
                    page.insert_text((50, 38), "CAREER OPS  /  PRIVATE REVIEW  /  NOT SUBMITTED", fontname="hebo",
                                     fontsize=9, color=(0.15, 0.34, 0.46))
                    page.insert_text((50, 755), f"Review only | Page {doc.page_count}", fontsize=9)
                    y = 68
                page.insert_text((50, y), line, fontname=font, fontsize=size)
                y += line_height
            y += gap

        paragraph("Application review packet", 21, True)
        paragraph(f"{job['company']} | {job['title']}", 13, True)
        paragraph(f"Requisition: {job['id']} | Location: {job.get('location') or 'Confirm'}")
        url = str(job.get("url", ""))
        parts = urlsplit(url)
        if parts.scheme == "https" and parts.hostname and not (parts.username or parts.password):
            paragraph("Posting: " + url)
        paragraph("Targeted experience", 14, True)
        bullets = draft(job, profile)["bullets"]
        for b in bullets:
            why = ", ".join(b["matches"]) or "lane fallback; verify relevance"
            paragraph(f"{b['id']} | {why}", 10, True, 1)
            paragraph(b["text"])
        if not bullets:
            paragraph("No verified experience is configured for this lane. Review manually.")
        paragraph("Before applying", 14, True)
        for check in (*CHECKS, *job.get("flags", [])):
            paragraph("- " + check, gap=3)
        paragraph("This is a review packet, not a finished resume or an employer form.", 9, True)
        return doc.tobytes(garbage=4, deflate=True)

