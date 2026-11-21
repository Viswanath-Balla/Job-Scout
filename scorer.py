import os
import re
from pathlib import Path
from typing import Dict, Any, Optional
import pymupdf  # PyMuPDF
from pydantic import BaseModel, Field

from config import (
    RESUME_PATH,
    GEMINI_API_KEY,
    GEMINI_MODEL,
    CANDIDATE_PROFILE,
)

class JobScoreOutput(BaseModel):
    score: int = Field(
        ...,
        ge=1,
        le=10,
        description="Fit score from 1 (poor fit) to 10 (ideal match) based on skills and 2027 graduation timeline.",
    )
    role_category: str = Field(
        ...,
        description="One of: 'AI / ML / GenAI', 'Data Science & Analytics', 'Backend / Python / SWE', 'Data & Cloud', or 'Other'",
    )
    experience_required: str = Field(
        ...,
        description="Experience level required by the job (e.g., 'Fresher / 0 yrs', '0-1 yrs', '0-2 yrs', 'Internship')",
    )
    match_reason: str = Field(
        ...,
        description="A single concise sentence explaining why this job matches the candidate's skills and 2027 fresher/intern timeline.",
    )

def extract_resume_text(resume_path: Path = RESUME_PATH) -> str:
    """
    Extract resume text from a PDF file using PyMuPDF (fitz).
    If resume.pdf is not present, checks the RESUME_TEXT environment variable (or GitHub secret).
    If neither is present, falls back to the default candidate profile.
    """
    # 1. Check if resume.pdf exists in the project root
    if resume_path.exists():
        try:
            doc = pymupdf.open(str(resume_path))
            pages_text = []
            for page in doc:
                text = page.get_text()
                if text:
                    pages_text.append(text)
            doc.close()
            combined_text = "\n".join(pages_text).strip()
            if combined_text:
                print(f"[Scorer] Successfully parsed resume from {resume_path} ({len(combined_text)} chars).")
                return combined_text
        except Exception as e:
            print(f"[Scorer] Warning: Failed to extract text from {resume_path}: {e}")

    # 2. Check if RESUME_TEXT was supplied via environment variable / secret
    from config import RESUME_TEXT
    if RESUME_TEXT and RESUME_TEXT.strip():
        print(f"[Scorer] Using candidate resume text from RESUME_TEXT environment variable ({len(RESUME_TEXT.strip())} chars).")
        return RESUME_TEXT.strip()

    # 3. Fallback to default candidate profile configuration
    print(f"[Scorer] Notice: Neither '{resume_path.name}' nor RESUME_TEXT found. Using default candidate profile configuration.")
    return (
        f"Education: {CANDIDATE_PROFILE['education']}\n"
        f"Skills: {', '.join(CANDIDATE_PROFILE['skills'])}\n"
        f"Target Roles: {CANDIDATE_PROFILE['target_roles']}"
    )

def heuristic_score_job(job: Dict[str, Any]) -> JobScoreOutput:
    """
    Fast offline heuristic scoring function used when GEMINI_API_KEY is not configured
    or when testing locally without external API quota.
    """
    title = job.get("title", "").lower()
    desc = job.get("description", "").lower()
    full_text = f"{title} {desc}"

    # Target skills check
    skills = [
        "python", "fastapi", "gemini", "llm", "langchain", "scikit-learn",
        "sql", "postgresql", "mysql", "tidb", "aws", "duckdb", "websocket",
        "machine learning", "ai"
    ]
    matched_skills = [s for s in skills if s in full_text]

    # Seniority estimation
    experience = "0-2 yrs / Entry-level"
    if "intern" in full_text or "internship" in full_text:
        experience = "Internship"
    elif "fresher" in full_text or "trainee" in full_text or "get" in full_text:
        experience = "Fresher (0 yrs)"

    # Base score
    score = 5
    if "intern" in full_text:
        score += 2  # High priority for 2027 grad
    if "fresher" in full_text or "graduate" in full_text:
        score += 2
    if any(k in full_text for k in ["python", "fastapi"]):
        score += 1
    if any(k in full_text for k in ["llm", "genai", "machine learning", "ai"]):
        score += 1

    # Cap score
    score = min(max(score, 1), 10)

    # Determine category
    category = "Backend / Python / SWE"
    if any(k in full_text for k in ["ai", "machine learning", "genai", "llm"]):
        category = "AI / ML / GenAI"
    elif any(k in full_text for k in ["data scientist", "data analyst", "bi analyst"]):
        category = "Data Science & Analytics"
    elif any(k in full_text for k in ["data engineer", "etl", "cloud", "aws"]):
        category = "Data & Cloud"

    reason = (
        f"Matches candidate's background in {', '.join(matched_skills[:3]) or 'software development'} "
        f"and aligns with 2027 graduation entry-level timeline."
    )

    return JobScoreOutput(
        score=score,
        role_category=category,
        experience_required=experience,
        match_reason=reason,
    )

def score_job_with_gemini(
    job: Dict[str, Any],
    resume_text: str,
    api_key: Optional[str] = None,
    model_name: str = GEMINI_MODEL,
) -> JobScoreOutput:
    """
    Score a job posting against resume text using the google-genai SDK (gemini-3.8-flash)
    with structured output and Pydantic schema validation.
    """
    key = api_key or GEMINI_API_KEY
    if not key:
        return heuristic_score_job(job)

    try:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=key)

        prompt = f"""
You are an expert technical recruiter evaluating job matches for an undergraduate student:
- Profile: {CANDIDATE_PROFILE['education']}
- Core Skills: {', '.join(CANDIDATE_PROFILE['skills'])}
- Timeline / Priority: Graduating in 2027. Strictly prioritizes internships, off-campus fresher drives, and entry-level positions (0-2 years of experience).

Resume Content:
\"\"\"
{resume_text[:2500]}
\"\"\"

Job Posting to Evaluate:
- Title: {job.get('title', 'N/A')}
- Company: {job.get('company', 'N/A')}
- Location: {job.get('location', 'N/A')}
- Source: {job.get('source', 'N/A')}
- Description:
\"\"\"
{job.get('description', 'N/A')[:2000]}
\"\"\"

Evaluation Instructions:
1. Score from 1 to 10:
   - 9-10: Perfect fit (Internship or Fresher role focusing on Python, FastAPI, AI/ML/GenAI, SQL, or Data).
   - 7-8: Strong fit (Entry-level SWE, GET, or Data Analyst role with overlapping stack).
   - 4-6: Moderate fit (General tech role, lacks strong GenAI/Python emphasis or unclear experience).
   - 1-3: Poor fit (requires 3+ years experience, senior tech stack, or irrelevant domain).
2. Categorize the role into one of: 'AI / ML / GenAI', 'Data Science & Analytics', 'Backend / Python / SWE', or 'Data & Cloud'.
3. State the identified experience requirement (e.g., 'Internship', 'Fresher / 0 yrs', '0-2 yrs').
4. Write exactly one clear sentence stating why this job fits or does not fit the candidate's skills and 2027 timeline.
"""

        response = client.models.generate_content(
            model=model_name,
            contents=prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=JobScoreOutput,
                temperature=0.2,
            ),
        )

        if response.parsed:
            return response.parsed
        elif response.text:
            return JobScoreOutput.model_validate_json(response.text)
        else:
            return heuristic_score_job(job)

    except Exception as e:
        print(f"[Scorer] Gemini API call error: {e}. Falling back to heuristic scoring.")
        return heuristic_score_job(job)
