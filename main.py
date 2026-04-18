import io
import json
import os
from datetime import datetime, timezone

import anthropic
import pdfplumber
from fastapi import FastAPI, File, UploadFile, HTTPException, Depends
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from auth import (
    RegisterRequest, LoginRequest, TokenResponse,
    register_user, login_user, get_current_user,
)
from database import get_db
from models import User, Resume, Analysis

app = FastAPI(title="Resume Analyser", version="1.0.0")

ALLOWED_TYPES = {"application/pdf"}
MAX_SIZE_BYTES = 5 * 1024 * 1024  # 5 MB
MODEL = "claude-sonnet-4-6"
PROMPT_VERSION = "v1"

SYSTEM_PROMPT = """You are an expert HR analyst. Analyse the resume and return ONLY a valid JSON object — no markdown, no explanation.

Schema:
{
  "name": "string",
  "contact": {
    "email": "string | null",
    "phone": "string | null",
    "location": "string | null",
    "linkedin": "string | null",
    "github": "string | null"
  },
  "summary": "string (2-3 sentences)",
  "total_experience_years": "number | null",
  "skills": {
    "technical": ["string"],
    "soft": ["string"]
  },
  "experience": [
    {
      "company": "string",
      "title": "string",
      "start_date": "string",
      "end_date": "string",
      "highlights": ["string"]
    }
  ],
  "education": [
    {
      "institution": "string",
      "degree": "string",
      "field": "string",
      "graduation_year": "string | null"
    }
  ],
  "certifications": ["string"],
  "languages": ["string"],
  "strengths": ["string (top 3-5)"],
  "improvements": ["string (top 2-3 suggestions)"],
  "overall_score": "integer 1-10"
}"""


# ── PDF helpers ───────────────────────────────────────────────────────────────

def extract_text_from_pdf(file_bytes: bytes) -> str:
    text_parts = []
    with pdfplumber.open(io.BytesIO(file_bytes)) as pdf:
        for page in pdf.pages:
            page_text = page.extract_text()
            if page_text:
                text_parts.append(page_text)
    return "\n\n".join(text_parts).strip()


def _get_page_count(file_bytes: bytes) -> int:
    try:
        with pdfplumber.open(io.BytesIO(file_bytes)) as pdf:
            return len(pdf.pages)
    except Exception:
        return 0


# ── Claude helper ─────────────────────────────────────────────────────────────

def analyse_with_claude(resume_text: str) -> str:
    """Returns raw JSON string from Claude."""
    api_key = os.getenv("ANTHROPIC_API_KEY")
    if not api_key:
        raise HTTPException(status_code=500, detail="ANTHROPIC_API_KEY is not set.")

    client = anthropic.Anthropic(api_key=api_key)
    message = client.messages.create(
        model=MODEL,
        max_tokens=2048,
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": f"Analyse this resume:\n\n{resume_text}"}],
    )
    return message.content[0].text.strip()


def _validate_file(file: UploadFile):
    if file.content_type not in ALLOWED_TYPES:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported type: {file.content_type}. Only PDF accepted.",
        )


# ── Routes ────────────────────────────────────────────────────────────────────

@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/auth/register", status_code=201)
def register(body: RegisterRequest, db: Session = Depends(get_db)):
    return register_user(body.email, body.password, db)


@app.post("/auth/login", response_model=TokenResponse)
def login(body: LoginRequest, db: Session = Depends(get_db)):
    return login_user(body.email, body.password, db)


@app.post("/upload", status_code=201)
async def upload_resume(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Upload a PDF resume — extracts and persists text, returns resume record."""
    _validate_file(file)
    file_bytes = await file.read()

    if len(file_bytes) > MAX_SIZE_BYTES:
        raise HTTPException(status_code=413, detail="File too large. Max 5 MB.")

    try:
        text = extract_text_from_pdf(file_bytes)
    except Exception as e:
        raise HTTPException(status_code=422, detail=f"Could not parse PDF: {e}")

    if not text:
        raise HTTPException(status_code=422, detail="No text extracted. PDF may be image-based.")

    page_count = _get_page_count(file_bytes)

    resume = Resume(
        user_id=current_user.id,
        filename=file.filename,
        size_bytes=len(file_bytes),
        page_count=page_count,
        extracted_text=text,
    )
    db.add(resume)
    db.commit()
    db.refresh(resume)

    return JSONResponse({
        "id": resume.id,
        "filename": resume.filename,
        "size_bytes": resume.size_bytes,
        "page_count": resume.page_count,
        "char_count": len(text),
        "created_at": resume.created_at.isoformat(),
    }, status_code=201)


@app.post("/analyse", status_code=201)
async def analyse_resume(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Upload a PDF resume — runs Claude analysis and persists result."""
    _validate_file(file)
    file_bytes = await file.read()

    if len(file_bytes) > MAX_SIZE_BYTES:
        raise HTTPException(status_code=413, detail="File too large. Max 5 MB.")

    try:
        text = extract_text_from_pdf(file_bytes)
    except Exception as e:
        raise HTTPException(status_code=422, detail=f"Could not parse PDF: {e}")

    if not text:
        raise HTTPException(status_code=422, detail="No text extracted. PDF may be image-based.")

    # Persist resume first
    resume = Resume(
        user_id=current_user.id,
        filename=file.filename,
        size_bytes=len(file_bytes),
        page_count=_get_page_count(file_bytes),
        extracted_text=text,
    )
    db.add(resume)
    db.flush()  # get resume.id without committing yet

    # Create analysis record — start as pending
    analysis = Analysis(
        resume_id=resume.id,
        model=MODEL,
        prompt_version=PROMPT_VERSION,
        status="pending",
    )
    db.add(analysis)
    db.commit()

    # Call Claude
    try:
        raw_json = analyse_with_claude(text)
        json.loads(raw_json)  # validate it's real JSON before saving
        analysis.status = "done"
        analysis.result = raw_json
    except HTTPException:
        analysis.status = "failed"
        analysis.error = "Claude API unavailable."
        db.commit()
        raise
    except (json.JSONDecodeError, Exception) as e:
        analysis.status = "failed"
        analysis.error = str(e)
        db.commit()
        raise HTTPException(status_code=502, detail=f"Analysis failed: {e}")
    finally:
        analysis.completed_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(analysis)

    return JSONResponse({
        "analysis_id": analysis.id,
        "resume_id": resume.id,
        "filename": resume.filename,
        "status": analysis.status,
        "model": analysis.model,
        "prompt_version": analysis.prompt_version,
        "completed_at": analysis.completed_at.isoformat(),
        "result": json.loads(analysis.result),
    }, status_code=201)


@app.get("/resumes")
def list_resumes(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """List all resumes for the current user."""
    resumes = db.query(Resume).filter(Resume.user_id == current_user.id).all()
    return [
        {
            "id": r.id,
            "filename": r.filename,
            "size_bytes": r.size_bytes,
            "page_count": r.page_count,
            "created_at": r.created_at.isoformat(),
        }
        for r in resumes
    ]


@app.get("/resumes/{resume_id}/analyses")
def get_analyses(
    resume_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Get all analysis runs for a specific resume."""
    resume = db.query(Resume).filter(
        Resume.id == resume_id, Resume.user_id == current_user.id
    ).first()
    if not resume:
        raise HTTPException(status_code=404, detail="Resume not found.")

    return [
        {
            "id": a.id,
            "status": a.status,
            "model": a.model,
            "prompt_version": a.prompt_version,
            "created_at": a.created_at.isoformat(),
            "completed_at": a.completed_at.isoformat() if a.completed_at else None,
            "result": json.loads(a.result) if a.result else None,
            "error": a.error,
        }
        for a in resume.analyses
    ]
