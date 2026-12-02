import os
import re
import time
from pathlib import Path
from typing import Dict, Any, Optional, List, Tuple
import pymupdf  # PyMuPDF
from pydantic import BaseModel, Field

from config import (
    RESUME_PATH,
    GEMINI_API_KEY,
    GEMINI_MODEL,
    GEMINI_FALLBACK_MODELS,
    CANDIDATE_PROFILE,
)
from fetcher import clean_html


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


class JobScoreItem(JobScoreOutput):
    job_id: str = Field(
        ...,
        description="Exact job_id string provided in the prompt for this job posting.",
    )


class BatchScoreResponse(BaseModel):
    results: List[JobScoreItem] = Field(
        ...,
        description="List of scored job evaluations matching the provided job_ids.",
    )


def trim_job_description(description: str, max_chars: int = 1600) -> str:
    """
    Clean HTML tags/whitespace and trim a job description to ~max_chars,
    prioritizing responsibilities, requirements, qualifications, and location/work-mode details.
    """
    cleaned = clean_html(description or "")
    if len(cleaned) <= max_chars:
        return cleaned

    priority_patterns = [
        r"\b(?:responsibilities|what you(?:'| a)?ll do|role overview|key duties)\b",
        r"\b(?:requirements|qualifications|skills|who you are|eligibility|must have|tech stack)\b",
        r"\b(?:location|work[- ]mode|remote|hybrid|on[- ]site|relocation|stipend|batch|2027|2026)\b",
    ]

    # Split into sentences/clauses while keeping order
    sentences = re.split(r"(?<=[.!?])\s+|\s*[•\-\*]\s+", cleaned)
    intro_budget = min(350, max_chars // 4)
    selected_chunks: List[str] = []
    used_indices = set()
    current_len = 0

    # 1. Keep brief intro context from the beginning
    for idx, sent in enumerate(sentences):
        s = sent.strip()
        if not s:
            continue
        if current_len + len(s) + 1 <= intro_budget:
            selected_chunks.append(s)
            used_indices.add(idx)
            current_len += len(s) + 1
        else:
            break

    # 2. Prioritize sentences containing high-signal sections/keywords
    for idx, sent in enumerate(sentences):
        if idx in used_indices:
            continue
        s = sent.strip()
        if not s:
            continue
        if any(re.search(pat, s, flags=re.IGNORECASE) for pat in priority_patterns):
            if current_len + len(s) + 1 <= max_chars:
                selected_chunks.append(s)
                used_indices.add(idx)
                current_len += len(s) + 1

    # 3. Fill remaining budget with sequential sentences
    for idx, sent in enumerate(sentences):
        if idx in used_indices:
            continue
        s = sent.strip()
        if not s:
            continue
        if current_len + len(s) + 1 <= max_chars:
            selected_chunks.append(s)
            used_indices.add(idx)
            current_len += len(s) + 1
        elif current_len == 0:
            return s[:max_chars].rstrip()

    result = " ".join(selected_chunks).strip()
    if len(result) > max_chars:
        return result[:max_chars].rstrip() + "..."
    return result or cleaned[:max_chars].rstrip()


def extract_resume_text(resume_path: Path = RESUME_PATH) -> str:
    """
    Extract resume text from a PDF file using PyMuPDF.
    If resume.pdf is not present, checks the RESUME_TEXT environment variable (or GitHub secret).
    If neither is present, falls back to the default candidate profile.
    """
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

    from config import RESUME_TEXT
    if RESUME_TEXT and RESUME_TEXT.strip():
        print(f"[Scorer] Using candidate resume text from RESUME_TEXT environment variable ({len(RESUME_TEXT.strip())} chars).")
        return RESUME_TEXT.strip()

    print(f"[Scorer] Notice: Neither '{resume_path.name}' nor RESUME_TEXT found. Using default candidate profile configuration.")
    return (
        f"Education: {CANDIDATE_PROFILE['education']}\n"
        f"Skills: {', '.join(CANDIDATE_PROFILE['skills'])}\n"
        f"Target Roles: {CANDIDATE_PROFILE['target_roles']}"
    )


def heuristic_score_job(job: Dict[str, Any]) -> JobScoreOutput:
    """
    Fast offline heuristic scoring function used when GEMINI_API_KEY is not configured
    or when all Gemini models are unavailable.
    """
    title = job.get("title", "").lower()
    desc = job.get("description", "").lower()
    full_text = f"{title} {desc}"

    skills = [
        "python", "fastapi", "gemini", "llm", "langchain", "scikit-learn",
        "sql", "postgresql", "mysql", "tidb", "aws", "duckdb", "websocket",
        "machine learning", "ai", "data science", "data analyst", "data engineer",
    ]
    matched_skills = [s for s in skills if re.search(rf"\b{re.escape(s)}\b", full_text)]

    tech_role_keywords = [
        "engineer", "developer", "scientist", "analyst", "software",
        "backend", "data", "ml", "genai", "cloud", "etl", "sde",
    ]
    has_tech_keyword = bool(matched_skills) or any(
        re.search(rf"\b{re.escape(kw)}\b", full_text) for kw in tech_role_keywords
    )

    experience = "0-2 yrs / Entry-level"
    if re.search(r"\b(?:intern|internship)\b", title):
        experience = "Internship"
    elif re.search(r"\b(?:fresher|freshers|trainee|graduate engineer trainee|get)\b", full_text):
        experience = "Fresher (0 yrs)"
    elif re.search(r"\b(?:intern|internship)\b", desc):
        experience = "Internship"

    if not has_tech_keyword:
        return JobScoreOutput(
            score=2,
            role_category="Other",
            experience_required=experience,
            match_reason="No engineering, AI/ML, data, or software keywords matched candidate profile.",
        )

    score = 4 + min(len(matched_skills), 3)
    entry_title_pat = r"\b(?:intern|internship|fresher|freshers|graduate|junior|jr\.?|associate|trainee|get|sde[-\s]?1|sde\s+i|entry[-\s]?level)\b"
    entry_desc_pat = r"\b(?:intern|internship|fresher|freshers|graduate|junior|associate|trainee|entry[-\s]?level|0\s*(?:-|to)\s*[1-3]\s*(?:years?|yrs?)|up\s+to\s+[1-3]\s*(?:years?|yrs?)|2026|2027)\b"
    if re.search(entry_title_pat, title) or re.search(entry_desc_pat, desc):
        score += 2
    if any(k in matched_skills for k in ["python", "fastapi"]):
        score += 1
    if any(k in matched_skills for k in ["llm", "machine learning", "ai", "gemini", "langchain"]):
        score += 1

    score = min(max(score, 1), 10)

    category = "Backend / Python / SWE"
    if any(k in matched_skills for k in ["ai", "machine learning", "llm", "gemini", "langchain"]):
        category = "AI / ML / GenAI"
    elif any(k in matched_skills for k in ["data science", "data analyst"]) or re.search(r"\bdata scientist\b", full_text):
        category = "Data Science & Analytics"
    elif any(k in matched_skills for k in ["data engineer", "aws", "duckdb"]) or re.search(r"\b(?:etl|cloud)\b", full_text):
        category = "Data & Cloud"

    reason = (
        f"Matches candidate's background in {', '.join(matched_skills[:3]) or 'software/engineering role'} "
        f"and aligns with 2027 graduation entry-level timeline."
    )

    return JobScoreOutput(
        score=score,
        role_category=category,
        experience_required=experience,
        match_reason=reason,
    )


GEMINI_REQUEST_TIMEOUT_MS = 60_000  # 60 seconds per Gemini HTTP request


def _create_gemini_client(api_key: str) -> Any:
    """Instantiate google-genai Client with an explicit HTTP request timeout."""
    from google import genai
    from google.genai import types

    return genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(timeout=GEMINI_REQUEST_TIMEOUT_MS),
    )


def _classify_gemini_error(err: Exception) -> str:
    """
    Classify error as:
    - 'daily_quota': 429/RESOURCE_EXHAUSTED with PerDay / RequestsPerDay / retryDelay > 120s
    - 'rate_limit': transient 429/RESOURCE_EXHAUSTED
    - 'transient': 503/500/504/UNAVAILABLE/HIGH DEMAND/TIMEOUT
    - 'fatal': non-retryable error (e.g. 404/400/auth)
    """
    if isinstance(err, TimeoutError):
        return "transient"
    msg = str(err).upper()
    if "429" in msg or "RESOURCE_EXHAUSTED" in msg:
        if "PERDAY" in msg or "REQUESTS PER DAY" in msg:
            return "daily_quota"
        delay_match = re.search(r"RETRYDELAY['\"]?\s*[:=]\s*['\"]?(\d+(?:\.\d+)?)S", msg)
        if delay_match and float(delay_match.group(1)) > 120:
            return "daily_quota"
        if re.search(r"RETRY IN \d+H", msg):
            return "daily_quota"
        return "rate_limit"
    if any(t in msg for t in ["503", "500", "504", "UNAVAILABLE", "HIGH DEMAND", "TIMEOUT", "TIMED OUT", "READTIMEOUT", "CONNECTTIMEOUT"]):
        return "transient"
    return "fatal"


def _call_gemini_with_retries(
    client: Any,
    contents: str,
    response_schema: Any,
    model_name: str = GEMINI_MODEL,
    exhausted_models: Optional[set] = None,
    context_label: str = "Scoring",
) -> Tuple[Optional[Any], int]:
    """
    Execute synchronous client.models.generate_content with quota-safe retries:
    - daily_quota (429 PerDay / retryDelay > 120s): fail fast, skip retries, move to next model
    - rate_limit (429): at most 1 retry after 10s
    - transient (503/500/504/timeout): at most 2 retries (3s, 8s) before falling back to secondary model
    Returns (parsed_response_or_None, api_calls_used).
    """
    from google.genai import types

    models_to_try = [model_name] + [m for m in GEMINI_FALLBACK_MODELS if m != model_name]
    api_calls_used = 0

    for current_model in models_to_try:
        if exhausted_models and current_model in exhausted_models:
            continue

        rate_retries = 0
        transient_retries = 0

        while True:
            api_calls_used += 1
            print(f"[Scorer] {context_label}: calling {current_model}...", flush=True)
            try:
                response = client.models.generate_content(
                    model=current_model,
                    contents=contents,
                    config=types.GenerateContentConfig(
                        response_mime_type="application/json",
                        response_schema=response_schema,
                        temperature=0.2,
                    ),
                )
                if response.parsed:
                    print(f"[Scorer] {context_label}: completed on {current_model}.", flush=True)
                    return response.parsed, api_calls_used
                if response.text:
                    print(f"[Scorer] {context_label}: completed on {current_model} (text JSON).", flush=True)
                    return response_schema.model_validate_json(response.text), api_calls_used
                print(f"[Scorer] {context_label}: empty response from {current_model}.", flush=True)
                return None, api_calls_used

            except Exception as e:
                err_kind = _classify_gemini_error(e)
                if err_kind == "daily_quota":
                    if exhausted_models is not None:
                        exhausted_models.add(current_model)
                    print(
                        f"[Scorer] Daily quota exhausted on {current_model}; "
                        f"skipping retries and moving to fallback.",
                        flush=True,
                    )
                    break
                if err_kind == "rate_limit" and rate_retries < 1:
                    rate_retries += 1
                    print(f"[Scorer] 429 RESOURCE_EXHAUSTED on {current_model}; retrying once in 10s...", flush=True)
                    time.sleep(10)
                    continue
                if err_kind == "transient" and transient_retries < 2:
                    delay = 3 if transient_retries == 0 else 8
                    transient_retries += 1
                    print(
                        f"[Scorer] Transient/timeout error on {current_model}; "
                        f"retrying in {delay}s (attempt {transient_retries}/2)...",
                        flush=True,
                    )
                    time.sleep(delay)
                    continue

                print(f"[Scorer] Gemini call failed on {current_model} ({err_kind}): {e}", flush=True)
                break  # Fall back to secondary model

    return None, api_calls_used


def _build_candidate_header(resume_text: str) -> str:
    return (
        f"You are an expert technical recruiter evaluating job matches for an early-career candidate:\n"
        f"- Profile: {CANDIDATE_PROFILE['education']}\n"
        f"- Core Skills: {', '.join(CANDIDATE_PROFILE['skills'])}\n"
        f"- Target Roles: BOTH internships AND full-time (FTE) fresher/entry-level positions "
        f"(0-2 years experience: Junior, Associate, Graduate Engineer Trainee / GET, SDE-1, Trainee, Analyst).\n"
        f"- Scoring Parity: Treat fresher/entry-level FTE roles and internships on EQUAL footing. "
        f"Do NOT penalize full-time fresher/entry-level roles.\n\n"
        f"Resume Content:\n\"\"\"\n{resume_text[:2500]}\n\"\"\"\n"
    )


def score_job_with_gemini(
    job: Dict[str, Any],
    resume_text: str,
    api_key: Optional[str] = None,
    model_name: str = GEMINI_MODEL,
) -> JobScoreOutput:
    """
    Score a single job posting against resume text using synchronous google-genai.
    """
    result, _, _ = score_job_with_gemini_tracked(job, resume_text, api_key=api_key, model_name=model_name)
    return result


def score_job_with_gemini_tracked(
    job: Dict[str, Any],
    resume_text: str,
    api_key: Optional[str] = None,
    model_name: str = GEMINI_MODEL,
    client: Optional[Any] = None,
    exhausted_models: Optional[set] = None,
) -> Tuple[JobScoreOutput, int, bool]:
    """
    Score a single job posting and return (JobScoreOutput, api_calls_used, used_heuristic).
    """
    key = GEMINI_API_KEY if api_key is None else api_key
    if not key and client is None:
        return heuristic_score_job(job), 0, True

    if client is None:
        client = _create_gemini_client(key)

    trimmed_desc = trim_job_description(job.get("description", "N/A"), max_chars=1600)

    prompt = (
        f"{_build_candidate_header(resume_text)}\n"
        f"Job Posting to Evaluate:\n"
        f"- Title: {job.get('title', 'N/A')}\n"
        f"- Company: {job.get('company', 'N/A')}\n"
        f"- Location: {job.get('location', 'N/A')}\n"
        f"- Employment Type: {job.get('employment_type') or 'N/A'}\n"
        f"- Source: {job.get('source', 'N/A')}\n"
        f"- Description:\n\"\"\"\n{trimmed_desc}\n\"\"\"\n\n"
        f"Evaluation Instructions:\n"
        f"1. Score from 1 to 10 (9-10: Strong fit Internship OR Fresher/Entry-Level FTE in Python/FastAPI/AI/ML/Data/Cloud; "
        f"7-8: Good entry-level SWE/GET/SDE-1/Associate/Data Analyst/Intern; 4-6: Moderate; 1-3: Poor fit / 3+ yrs / non-tech).\n"
        f"2. Categorize into: 'AI / ML / GenAI', 'Data Science & Analytics', 'Backend / Python / SWE', 'Data & Cloud', or 'Other'.\n"
        f"3. State identified experience_required (e.g., 'Internship', 'Fresher / 0 yrs', '0-2 yrs').\n"
        f"4. Write exactly one concise sentence in match_reason explaining fit or mismatch."
    )

    parsed, calls = _call_gemini_with_retries(
        client,
        prompt,
        JobScoreOutput,
        model_name=model_name,
        exhausted_models=exhausted_models,
        context_label=f"Single-job ({job.get('title', 'N/A')})",
    )
    if parsed is not None:
        return parsed, calls, False

    print(
        f"[Scorer] Falling back to heuristic scoring for single job '{job.get('title', 'N/A')}'.",
        flush=True,
    )
    return heuristic_score_job(job), calls, True


def score_jobs_in_batches(
    jobs: List[Dict[str, Any]],
    resume_text: str,
    batch_size: int = 5,
    api_key: Optional[str] = None,
    model_name: str = GEMINI_MODEL,
) -> Tuple[List[Tuple[Dict[str, Any], JobScoreOutput]], Dict[str, Any]]:
    """
    Score a list of unseen candidate jobs in synchronous prompt batches of `batch_size`.
    Falls back to single-job scoring for any missing/unparsed job_ids, and to heuristic
    scoring if Gemini is unavailable.

    Returns ([(job, JobScoreOutput), ...], diagnostics_dict).
    """
    stats = {
        "total_candidates": len(jobs),
        "batches_sent": 0,
        "api_calls_used": 0,
        "single_fallback_jobs": [],
        "heuristic_fallback_jobs": [],
    }
    if not jobs:
        return [], stats

    key = GEMINI_API_KEY if api_key is None else api_key
    if not key:
        scored_pairs = []
        for job in jobs:
            scored_pairs.append((job, heuristic_score_job(job)))
            stats["heuristic_fallback_jobs"].append(job.get("title", "Unknown"))
        return scored_pairs, stats

    client = _create_gemini_client(key)
    exhausted_models: set = set()
    all_models = [model_name] + [m for m in GEMINI_FALLBACK_MODELS if m != model_name]
    total_batches = (len(jobs) + batch_size - 1) // batch_size

    results_by_idx: Dict[int, JobScoreOutput] = {}

    for batch_num, start in enumerate(range(0, len(jobs), batch_size), start=1):
        chunk = jobs[start : start + batch_size]

        # Skip API calls completely if all configured models are already exhausted
        if all(m in exhausted_models for m in all_models):
            print(
                f"[Scorer] Batch {batch_num}/{total_batches} ({len(chunk)} jobs): "
                f"all Gemini models exhausted; using heuristic fallback.",
                flush=True,
            )
            for offset, job in enumerate(chunk):
                global_idx = start + offset
                title_label = job.get("title", f"job_{global_idx + 1}")
                stats["heuristic_fallback_jobs"].append(title_label)
                results_by_idx[global_idx] = heuristic_score_job(job)
            continue

        print(
            f"[Scorer] Starting batch {batch_num}/{total_batches} ({len(chunk)} jobs)...",
            flush=True,
        )
        stats["batches_sent"] += 1

        job_blocks: List[str] = []
        id_to_global_idx: Dict[str, int] = {}
        for offset, job in enumerate(chunk):
            global_idx = start + offset
            jid = f"job_{global_idx + 1}"
            id_to_global_idx[jid] = global_idx
            trimmed_desc = trim_job_description(job.get("description", "N/A"), max_chars=1600)
            job_blocks.append(
                f"=== JOB_ID: {jid} ===\n"
                f"Title: {job.get('title', 'N/A')}\n"
                f"Company: {job.get('company', 'N/A')}\n"
                f"Location: {job.get('location', 'N/A')}\n"
                f"Employment Type: {job.get('employment_type') or 'N/A'}\n"
                f"Source: {job.get('source', 'N/A')}\n"
                f"Description: {trimmed_desc}\n"
            )

        prompt = (
            f"{_build_candidate_header(resume_text)}\n"
            f"Evaluate EACH of the following {len(chunk)} job postings independently.\n"
            f"Return a JSON object matching BatchScoreResponse with one item per job_id.\n"
            f"Each item MUST copy the exact `job_id` string (e.g., 'job_1').\n\n"
            f"Scoring Rubric (equal footing for Internships and Fresher/Entry-Level FTEs):\n"
            f"- 9-10: Strong fit (Internship OR Fresher/Junior/Associate/GET/SDE-1 FTE role focusing on Python, FastAPI, AI/ML/GenAI, SQL, or Data).\n"
            f"- 7-8: Good fit (Entry-level FTE SWE, GET, SDE-1, Data Analyst, or Intern role with overlapping stack).\n"
            f"- 4-6: Moderate fit (General tech role, lacks strong stack overlap or unclear experience).\n"
            f"- 1-3: Poor fit (requires 3+ years experience, senior stack, or non-tech/irrelevant domain).\n"
            f"- role_category must be one of: 'AI / ML / GenAI', 'Data Science & Analytics', 'Backend / Python / SWE', 'Data & Cloud', or 'Other'.\n"
            f"- match_reason must be 1 concise sentence explaining fit or mismatch.\n\n"
            + "\n".join(job_blocks)
        )

        batch_resp, calls = _call_gemini_with_retries(
            client,
            prompt,
            BatchScoreResponse,
            model_name=model_name,
            exhausted_models=exhausted_models,
            context_label=f"Batch {batch_num}/{total_batches}",
        )
        stats["api_calls_used"] += calls

        batch_matched = 0
        if batch_resp is not None and hasattr(batch_resp, "results"):
            for item in batch_resp.results:
                if item.job_id in id_to_global_idx:
                    g_idx = id_to_global_idx[item.job_id]
                    results_by_idx[g_idx] = JobScoreOutput(
                        score=item.score,
                        role_category=item.role_category,
                        experience_required=item.experience_required,
                        match_reason=item.match_reason,
                    )
                    batch_matched += 1

        print(
            f"[Scorer] Batch {batch_num}/{total_batches} finished: "
            f"{batch_matched}/{len(chunk)} scored via Gemini ({calls} API call(s)).",
            flush=True,
        )

        # If the entire batch call failed across all models, go directly to heuristic fallback
        # instead of wasting batch_size x single-job Gemini calls.
        batch_completely_failed = batch_resp is None
        if batch_completely_failed:
            print(
                f"[Scorer] Batch {batch_num}/{total_batches} failed across all models; "
                f"falling back to heuristic scoring for {len(chunk)} jobs.",
                flush=True,
            )

        # Graceful fallback for any missing/unscored jobs in this batch
        for jid, g_idx in id_to_global_idx.items():
            if g_idx not in results_by_idx:
                missing_job = jobs[g_idx]
                title_label = missing_job.get("title", jid)
                if batch_completely_failed or all(m in exhausted_models for m in all_models):
                    stats["heuristic_fallback_jobs"].append(title_label)
                    results_by_idx[g_idx] = heuristic_score_job(missing_job)
                else:
                    print(
                        f"[Scorer] Missing '{jid}' ({title_label}) in batch {batch_num}/{total_batches}; "
                        f"falling back to single-job scoring.",
                        flush=True,
                    )
                    stats["single_fallback_jobs"].append(title_label)
                    single_res, single_calls, used_heuristic = score_job_with_gemini_tracked(
                        missing_job,
                        resume_text,
                        api_key=key,
                        model_name=model_name,
                        client=client,
                        exhausted_models=exhausted_models,
                    )
                    stats["api_calls_used"] += single_calls
                    if used_heuristic:
                        stats["heuristic_fallback_jobs"].append(title_label)
                    results_by_idx[g_idx] = single_res

    ordered_results = [(jobs[idx], results_by_idx[idx]) for idx in range(len(jobs))]
    return ordered_results, stats
