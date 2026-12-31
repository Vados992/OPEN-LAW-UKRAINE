"""Read the parliamentary comparison-table layout. Outputs are candidates, never votes."""

import re
import subprocess
import hashlib
from lxml import etree


def parse_table(data, number):
    if not data.startswith(b"%PDF-") or len(data) > 20_000_000:
        raise ValueError("PDF required")
    xml = subprocess.run(
        ["pdftotext", "-bbox-layout", "-", "-"],
        input=data,
        capture_output=True,
        check=True,
        timeout=50,
    ).stdout
    tree = etree.fromstring(
        xml, etree.XMLParser(resolve_entities=False, no_network=True)
    )
    pages = tree.findall(".//{*}page")
    if not pages or len(pages) > 500:
        raise ValueError("table pages")
    header = " ".join(w.text or "" for w in pages[0].iterfind(".//{*}word"))
    if "Порівняльна" not in header or not re.search(
        r"№\s*" + re.escape(number) + r"\b", header
    ):
        raise ValueError("bill mismatch")
    rows = []
    for page, p in enumerate(pages, 1):
        words = sorted(
            (round(float(w.get("yMin")), 1), float(w.get("xMin")), w.text or "")
            for w in p.iterfind(".//{*}word")
        )
        if not 835 < float(p.get("width")) < 850:
            raise ValueError("unsupported layout")
        for y, x, s in words:
            m = re.fullmatch(r"-(\d+)-", s)
            if not m or not 265 < x < 315:
                continue
            # Keep disjoint columns. Include only the opening of the proposal to avoid joining rows.
            nearby = [(a, b, w) for a, b, w in words if y - 1 <= a < y + 43]
            rec = " ".join(w for a, b, w in nearby if 483 <= b < 601 and abs(a - y) < 2)
            if not rec.startswith(
                ("Враховано", "Відхилено", "Відкликано", "Не враховано")
            ):
                rec = ""
            lines = []
            for a, b, w in nearby:
                if not x - 4 < b < 483:
                    continue
                if a > y + 1 and re.fullmatch(r"-\d+-", w):
                    break
                lines.append(w)
            rows.append(
                dict(
                    amendment=int(m[1]),
                    page=page,
                    proposal=" ".join(lines),
                    recommendation=rec,
                )
            )
    if not rows or len(set(r["amendment"] for r in rows)) != len(rows):
        raise ValueError("unknown table format")
    return dict(
        number=number,
        sha256=hashlib.sha256(data).hexdigest(),
        pages=len(pages),
        rows=rows,
    )


def download_pdf(identifier):
    """Public ITD file reader. Never accept caller-supplied hosts or execute embedded content."""
    import httpx, time

    if not re.fullmatch(r"[1-9]\d{0,8}", str(identifier)):
        raise ValueError("bad file id")
    body = bytearray()
    for i in range(32):
        with httpx.stream(
            "GET",
            "https://itd.rada.gov.ua/billinfo/api/file/download/",
            headers={
                "User-Agent": "OpenData",
                "X-File-Id": str(identifier),
                "X-Current-Chunk": str(i),
            },
            timeout=40,
        ) as response:
            response.raise_for_status()
            if i == 0:
                total = int(response.headers["Size"])
                chunk = int(response.headers["ChunkSize"])
                if (
                    not 0 < total <= 20_000_000
                    or chunk <= 0
                    or response.headers["Type"] != "application/pdf"
                ):
                    raise ValueError("PDF size/type")
            for part in response.iter_bytes(65536):
                body.extend(part)
                if len(body) > total:
                    raise ValueError("oversized")
        if len(body) != min(total, (i + 1) * chunk):
            raise ValueError("chunk gap")
        if len(body) == total and body.startswith(b"%PDF-"):
            return bytes(body)
        time.sleep(2)
    raise ValueError("incomplete PDF")
