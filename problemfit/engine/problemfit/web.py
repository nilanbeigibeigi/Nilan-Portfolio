"""JSON bridge used by the in-browser demo (Pyodide). Same engine, no server.

Every function takes and returns JSON strings so JavaScript can call it directly.
"""
from __future__ import annotations

import base64
import io
import json
import re
import zipfile

from .cli import load_demo
from .models import CompanyBrief
from .pipeline import ResumeInput, run
from .providers import OfflineProvider


def demo_json() -> str:
    brief, resumes = load_demo()
    return json.dumps({"brief": brief.model_dump(mode="json"),
                       "resumes": [{"text": r.text, "filename": r.filename} for r in resumes]})


def run_json(body: str) -> str:
    b = json.loads(body)
    brief = CompanyBrief.model_validate(b["brief"])
    if not brief.problems:
        raise ValueError("Add at least one problem.")
    if not b.get("resumes"):
        raise ValueError("Add at least one resume.")
    res = run(brief, [ResumeInput(text=r["text"], filename=r.get("filename", "")) for r in b["resumes"]],
              OfflineProvider(), reveal_names=not b.get("blind", False))
    return res.model_dump_json()


def structure_json(body: str) -> str:
    b = json.loads(body)
    return OfflineProvider().structure_brief(b.get("company", ""), b.get("role", ""), b["raw"]).model_dump_json()


def extract_json(name: str, b64: str) -> str:
    data = base64.b64decode(b64)
    low = name.lower()
    if low.endswith(".docx"):
        xml = zipfile.ZipFile(io.BytesIO(data)).read("word/document.xml").decode("utf8", "ignore")
        text = re.sub(r"<[^>]+>", "", xml.replace("</w:p>", "\n"))
    elif low.endswith(".pdf"):
        from pypdf import PdfReader  # installed on demand with micropip
        text = "\n".join(p.extract_text() or "" for p in PdfReader(io.BytesIO(data)).pages)
    else:
        text = data.decode("utf8", "ignore")
    return json.dumps({"filename": name, "text": text})
