"""ClauseGuard AI — Contract & Terms-of-Service Risk, Lock-In & Hidden-Fee Analyzer."""
from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import List

from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

DB_PATH = Path(__file__).parent / "clauseguard.db"
STATIC_DIR = Path(__file__).parent / "static"

app = FastAPI(title="ClauseGuard AI", version="1.0.0")
if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


def init_db() -> None:
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS analyses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                title TEXT NOT NULL,
                risk_score INTEGER NOT NULL,
                risk_level TEXT NOT NULL,
                findings TEXT NOT NULL,
                summary TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.commit()


init_db()

RISK_PATTERNS = [
    ("Auto-Renewal & Lock-In", "HIGH", 25,
     [r"auto-?renew", r"automatically renew", r"irrevocable", r"non-?cancellable", r"lock-?in"],
     "Contract automatically renews or restricts cancellation; set a 30-day calendar reminder or negotiate opt-in renewal."),
    ("Unilateral Terms Modification", "HIGH", 22,
     [r"modify these terms at any time", r"sole discretion", r"without prior notice", r"change pricing at any time"],
     "Provider can alter pricing or terms unilaterally without consent; request 30-day written notice & termination right."),
    ("Broad Data & IP Licensing", "MEDIUM", 18,
     [r"worldwide,\s*royalty-?free", r"perpetual license", r"sell your data", r"train.*models on your"],
     "Broad license over user content/data; request explicit opt-out from model training and data-sale clauses."),
    ("Hidden Fees & Penalties", "HIGH", 20,
     [r"early termination fee", r"late fee", r"non-?refundable", r"administrative fee", r"restocking fee"],
     "Non-refundable payments or early termination penalties detected; verify exact fee schedule before signing."),
    ("Forced Arbitration & Liability Cap", "MEDIUM", 15,
     [r"binding arbitration", r"waive.*class action", r"indemnify", r"limitation of liability"],
     "Mandatory arbitration or broad indemnification shifts legal risk to the signer."),
]


class AnalyzeRequest(BaseModel):
    title: str = Field(..., min_length=2, max_length=160)
    text: str = Field(..., min_length=20, max_length=20000)


class Finding(BaseModel):
    category: str
    severity: str
    matched_phrase: str
    excerpt: str
    recommendation: str


class AnalyzeOut(BaseModel):
    id: int
    title: str
    risk_score: int
    risk_level: str
    findings: List[Finding]
    summary: str
    created_at: str


def analyze_contract(text: str) -> dict:
    findings: List[dict] = []
    score = 0
    sentences = re.split(r"(?<=[.!?])\s+|\n+", text.strip())

    for cat, sev, weight, patterns, rec in RISK_PATTERNS:
        matched = False
        for sent in sentences:
            for pat in patterns:
                m = re.search(pat, sent, re.IGNORECASE)
                if m:
                    findings.append({
                        "category": cat,
                        "severity": sev,
                        "matched_phrase": m.group(0),
                        "excerpt": sent.strip()[:260],
                        "recommendation": rec,
                    })
                    score += weight
                    matched = True
                    break
            if matched:
                break

    score = min(100, score)
    level = "HIGH" if score >= 50 else ("MEDIUM" if score >= 20 else "LOW")
    summary = (
        f"Detected {len(findings)} risky clause(s) with an overall risk score of {score}/100 ({level})."
        if findings
        else "No high-risk lock-in, hidden-fee, or unilateral-change clauses detected."
    )
    return {"risk_score": score, "risk_level": level, "findings": findings, "summary": summary}


@app.get("/", response_class=HTMLResponse)
def index():
    html_file = STATIC_DIR / "index.html"
    if html_file.exists():
        return html_file.read_text(encoding="utf-8")
    return "<h1>ClauseGuard AI</h1>"


@app.get("/api/health")
def health():
    return {"status": "ok", "service": "clauseguard-ai"}


@app.post("/api/analyze", response_model=AnalyzeOut, status_code=201)
def create_analysis(req: AnalyzeRequest):
    res = analyze_contract(req.text)
    created_at = datetime.now(timezone.utc).isoformat()
    with sqlite3.connect(DB_PATH) as conn:
        cur = conn.execute(
            "INSERT INTO analyses (title, risk_score, risk_level, findings, summary, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (req.title, res["risk_score"], res["risk_level"], json.dumps(res["findings"]), res["summary"], created_at),
        )
        aid = cur.lastrowid
        conn.commit()
    return AnalyzeOut(
        id=aid, title=req.title, risk_score=res["risk_score"], risk_level=res["risk_level"],
        findings=[Finding(**f) for f in res["findings"]], summary=res["summary"], created_at=created_at
    )


@app.get("/api/analyses", response_model=List[AnalyzeOut])
def list_analyses():
    with sqlite3.connect(DB_PATH) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute("SELECT * FROM analyses ORDER BY id DESC LIMIT 20").fetchall()
    return [
        AnalyzeOut(
            id=r["id"], title=r["title"], risk_score=r["risk_score"], risk_level=r["risk_level"],
            findings=[Finding(**f) for f in json.loads(r["findings"])],
            summary=r["summary"], created_at=r["created_at"],
        )
        for r in rows
    ]
