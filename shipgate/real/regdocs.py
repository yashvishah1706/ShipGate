"""Parse real regulatory documents into paragraph-addressed chunks.

  FCC 23-95   Report and Order on SIM swap and port-out fraud (Nov 2023, 98 pp).
              Chunked by its own numbered paragraphs, cited as "FCC 23-95 ¶N".
  47 CFR 64.2010, 52.37   the rules that order wrote, from the eCFR, by paragraph,
              in two real versions: 2025-06-01, when the notification, lock and
              recordkeeping paragraphs were still "[Reserved]" pending approval,
              and 2026-11-18, which has them and sets compliance by Dec 17, 2026.
  NIST SP 800-63B-4 (2025) and SP 800-63B (2017, superseded by -4)
              chunked by numbered section, cited as "NIST SP 800-63B-4 §3.1.2".
              The pair is a real current/superseded version split, the same
              situation the synthetic corpus planted on purpose.
Footnotes are separated from body text so a citation points at what the
Commission said, not at a case it cited.
"""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

RAW = Path("/home/claude/realdata/raw")


def _pdftext(pdf: Path) -> str:
    return subprocess.run(["pdftotext", str(pdf), "-"], capture_output=True, text=True, check=True).stdout


def _clean(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def parse_fcc_order(pdf: Path, doc_id: str = "FCC 23-95") -> list[dict]:
    text = _pdftext(pdf)
    starts = [m.start() for m in re.finditer(r"I\.\s*\n\s*\n?\s*INTRODUCTION", text)]
    body = text[starts[-1]:] if starts else text
    pages = body.split("\f")
    paras, cur, expect, fn_expect = [], None, 1, 1
    heading, section = "Introduction", "I"
    stop = False
    for page in pages:
        if stop:
            break
        in_fn = False
        for ln in page.split("\n"):
            s = ln.strip()
            if not s or s in ("Federal Communications Commission", doc_id) or re.fullmatch(r"\d{1,3}", s):
                continue
            m_fn = re.match(r"^(\d{1,4}) (\S.*)$", s)
            if m_fn and int(m_fn.group(1)) == fn_expect:
                in_fn = True
                fn_expect += 1
                continue
            if in_fn:
                continue
            m_sec = re.fullmatch(r"([IVX]+|[A-H])\.", s)
            if m_sec:
                section = m_sec.group(1)
                continue
            if s.isupper() and len(s) > 6 and not s.endswith("."):
                if s.startswith("APPENDIX"):
                    # Final rules (taken from the eCFR instead), the regulatory
                    # flexibility analysis and separate statements follow.
                    stop = True
                    break
                heading = s.title()
                continue
            m = re.fullmatch(r"(\d{1,3})\.", s)
            if m and int(m.group(1)) == expect:
                if cur:
                    paras.append(cur)
                cur = {"n": expect, "heading": heading, "lines": []}
                expect += 1
                continue
            if cur:
                cur["lines"].append(s)
        # footnote numbering in the body text continues; nothing else to do per page
    if cur:
        paras.append(cur)
    out = []
    for p in paras:
        body_txt = _clean(" ".join(p["lines"]))
        # footnote reference numbers glued to the end of a sentence: "changes.160 We"
        body_txt = re.sub(r"(?<=[.,;:”\"’)])\d{1,3}(?=\s|$)", "", body_txt)
        # strip trailing appendix material that follows the last paragraph
        body_txt = re.split(r"APPENDIX A|FEDERAL COMMUNICATIONS COMMISSION Marlene", body_txt)[0]
        out.append({"chunk_id": f"{doc_id} ¶{p['n']}", "doc_id": doc_id, "family": "FCC_ORDER",
                    "status": "current", "citation": f"{doc_id} ¶{p['n']}", "heading": p["heading"],
                    "text": body_txt, "source": "https://docs.fcc.gov/public/attachments/FCC-23-95A1.pdf"})
    return out


def parse_ecfr(xml: Path, section: str, version: str, status: str) -> list[dict]:
    """One chunk per rule paragraph, labelled hierarchically: 64.2010(h)(4)."""
    raw = xml.read_text()
    title = _clean(re.sub(r"<[^>]+>", " ", re.search(r"<HEAD>(.*?)</HEAD>", raw, re.S).group(1)))
    out, letter, number = [], "", ""
    for i, m in enumerate(re.finditer(r"<P>(.*?)</P>", raw, re.S)):
        t = _clean(re.sub(r"<[^>]+>", "", m.group(1)))
        lab = re.match(r"\(([a-z]+|\d+)\)", t)
        if lab:
            l = lab.group(1)
            if l.isdigit():
                number = l
                path = f"({letter})({l})"
            elif l in ("i", "ii", "iii", "iv", "v") and number:
                path = f"({letter})({number})({l})"
            else:
                letter, number = l, ""
                path = f"({l})"
        else:
            path = f" para {i + 1}"
        cite = f"47 CFR {section}{path}"
        out.append({"chunk_id": f"{cite} [{version}]", "doc_id": f"47 CFR {section}", "family": "CFR",
                    "status": status, "version": version, "citation": cite, "heading": title, "text": t,
                    "source": f"https://www.ecfr.gov/on/{version}/title-47/section-{section}"})
    return out


def _plausible_next(prev: list[int], nxt: list[int]) -> bool:
    """Is `nxt` a section number that can follow `prev`? (child .1, next sibling,
    or the next sibling of an ancestor). Rejects numbered list items that look
    like headings, e.g. "8 Verifiers and CSPs SHALL NOT ..."."""
    if not prev:
        return nxt == [1] or nxt == [1, 1]
    if nxt == prev + [1]:
        return True
    for d in range(len(prev), 0, -1):
        if nxt == prev[:d - 1] + [prev[d - 1] + 1]:
            return True
    return False


def parse_nist(pdf: Path, doc_id: str, status: str, start_after: str | None = None) -> list[dict]:
    text = _pdftext(pdf)
    if start_after and start_after in text:
        # skip the front matter's "document structure" list, whose numbered
        # entries would otherwise be read as section headings
        text = "\f\f\f\f" + text.split(start_after, 1)[1]
    pages = text.split("\f")
    out, cur, prev = [], None, []
    for page in pages[4:]:
        for ln in page.split("\n"):
            s = ln.strip()
            if not s or re.fullmatch(r"\d{1,3}", s) or s.startswith(("NIST SP 800-63B", "This publication is available")):
                continue
            if re.fullmatch(r"References", s) and prev and prev[0] >= 5:
                if cur and cur["lines"]:
                    out.append(cur)
                return _finish(out, doc_id, status)
            m_app = re.fullmatch(r"Appendix ([A-Z])\.?\s+(.{3,80})", s)
            if m_app and prev and prev[0] >= 8 and not re.search(r"\.\s?\.|\d+$", s):
                if cur and cur["lines"]:
                    out.append(cur)
                cur = {"sec": f"App {m_app.group(1)}", "heading": m_app.group(2), "lines": []}
                continue
            m = re.fullmatch(r"(\d{1,2}(?:\.\d{1,2}){0,4})\.?\s+([A-Z][A-Za-z0-9 ,/()\-–’']{2,80})", s)
            if m and not s.endswith(".") and len(s) < 90:
                num = [int(x) for x in m.group(1).split(".")]
                title = m.group(2)
                # Numbered list items ("4. The agency SHALL publish ...") look like
                # headings; real headings are short titles without normative verbs.
                listy = re.search(r"\b(SHALL|SHOULD|MAY|MUST)\b", title) or len(title) > 60
                if not listy and (_plausible_next(prev, num) or (len(num) >= 2 and num > prev)):
                    if cur and cur["lines"]:
                        out.append(cur)
                    cur = {"sec": m.group(1), "heading": m.group(2), "lines": []}
                    prev = num
                    continue
            if cur:
                cur["lines"].append(s)
    if cur:
        out.append(cur)
    return _finish(out, doc_id, status)


def _finish(out, doc_id, status):
    chunks = []
    for c in out:
        body = _clean(" ".join(c["lines"]))
        if len(body) < 80:
            continue
        # long sections split into ~1,200-character windows on sentence boundaries
        parts, buf = [], ""
        for sent in re.split(r"(?<=[.;:])\s+", body):
            if len(buf) + len(sent) > 1200 and buf:
                parts.append(buf); buf = ""
            buf += (" " if buf else "") + sent
        if buf:
            parts.append(buf)
        for j, ptxt in enumerate(parts):
            cite = f"{doc_id} §{c['sec']}"
            chunks.append({"chunk_id": f"{cite}" + (f" part {j + 1}" if len(parts) > 1 else ""),
                           "doc_id": doc_id, "family": "NIST", "status": status, "citation": cite,
                           "heading": c["heading"], "text": ptxt,
                           "source": "https://nvlpubs.nist.gov/nistpubs/SpecialPublications/"
                                     + ("NIST.SP.800-63B-4.pdf" if status == "current" else "NIST.SP.800-63b.pdf")})
    seen, uniq = set(), []
    for c in chunks:
        k = c["chunk_id"]
        n = 2
        while k in seen:
            k = f"{c['chunk_id']} ({n})"; n += 1
        c["chunk_id"] = k
        seen.add(k)
        uniq.append(c)
    return uniq


def build(out: Path) -> dict:
    chunks = parse_fcc_order(RAW / "FCC-23-95A1.pdf")
    for sec in ("64.2010", "52.37"):
        f = sec.replace(".", "_")
        chunks += parse_ecfr(RAW / f"ecfr_{f}_2026-11-18.xml", sec, "2026-11-18", "current")
        chunks += parse_ecfr(RAW / f"ecfr_{f}_2025-06-01.xml", sec, "2025-06-01", "superseded")
    chunks += parse_nist(RAW / "NIST.SP.800-63B-4.pdf", "NIST SP 800-63B-4", "current")
    chunks += parse_nist(RAW / "NIST.SP.800-63-3.pdf", "NIST SP 800-63B (2017)", "superseded",
                         start_after="See SP 800-63, Appendix A for a complete set")
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w") as f:
        for c in chunks:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")
    from collections import Counter
    return {"chunks": len(chunks), "by_doc": dict(Counter(c["doc_id"] for c in chunks)),
            "characters": sum(len(c["text"]) for c in chunks)}


if __name__ == "__main__":
    import sys
    print(build(Path(sys.argv[1] if len(sys.argv) > 1 else "/home/claude/shipgate/data/real/reg_chunks.jsonl")))
