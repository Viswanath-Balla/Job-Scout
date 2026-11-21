import argparse
import sys
from typing import List, Dict, Any

from config import DB_PATH, RESUME_PATH, GEMINI_MODEL
from db import (
    init_db,
    is_job_seen,
    mark_job_seen,
    save_scored_job,
    get_top_scored_jobs,
    get_stats,
)
from fetcher import fetch_and_filter_all_jobs
from scorer import (
    extract_resume_text,
    score_job_with_gemini,
    heuristic_score_job,
)

def create_sample_jobs() -> List[Dict[str, Any]]:
    """Sample jobs covering the 4 clusters for offline testing and verification."""
    return [
        {
            "title": "Junior GenAI & Python Engineer",
            "company": "NextGen AI Labs",
            "location": "Bengaluru",
            "url": "https://example.com/jobs/genai-fresher-101",
            "description": "Seeking an enthusiastic Junior GenAI Engineer or 2026/2027 graduate. Key skills: Python, FastAPI, LangChain, Gemini API, RAG, and PostgreSQL/TiDB. 0-1 years of experience or internships welcome.",
            "source": "Sample Feed",
        },
        {
            "title": "Associate Data Scientist",
            "company": "FinTech Analytics India",
            "location": "Hyderabad",
            "url": "https://example.com/jobs/ds-assoc-202",
            "description": "Looking for an Associate Data Scientist with proficiency in Python, Scikit-learn, SQL, and exploratory data analysis. Freshers with strong project portfolio encouraged to apply.",
            "source": "Sample Feed",
        },
        {
            "title": "Backend Developer Trainee (Python / FastAPI)",
            "company": "CloudScale Systems",
            "location": "Pune",
            "url": "https://example.com/jobs/python-fastapi-trainee",
            "description": "Exciting opportunity for Graduate Engineer Trainee (GET) or Junior Python Developer. Experience with FastAPI, REST APIs, WebSockets, and AWS S3 is preferred. 0-2 years exp.",
            "source": "Sample Feed",
        },
        {
            "title": "Junior Data Engineer",
            "company": "DataStream Solutions",
            "location": "Chennai",
            "url": "https://example.com/jobs/data-eng-junior",
            "description": "Hiring Junior Data Engineer. Requirements: Python, SQL, DuckDB, ETL pipeline design, database indexing. Fresh graduates and interns eligible.",
            "source": "Sample Feed",
        },
        {
            "title": "Senior AI Architect",
            "company": "Enterprise Tech Corp",
            "location": "Bengaluru",
            "url": "https://example.com/jobs/sr-ai-architect-303",
            "description": "Requires 8+ years experience leading enterprise cloud and AI architecture.",
            "source": "Sample Feed",
        },
    ]

def print_banner():
    print("=" * 70)
    print(" JobScout-AI: Daily Job Discovery & Resume-Matching Pipeline")
    print(f" LLM Model: {GEMINI_MODEL} | Database: {DB_PATH.name}")
    print("=" * 70)

def run_pipeline(
    limit: int = 50,
    min_score: int = 7,
    dry_run: bool = False,
    sample_test: bool = False,
    send_email: bool = False,
):
    print_banner()

    # 1. Initialize SQLite Database
    conn = init_db(DB_PATH)
    print(f"[DB] Initialized database at {DB_PATH}")

    # 2. Extract Resume Text
    resume_text = extract_resume_text(RESUME_PATH)

    # 3. Fetch Jobs
    if sample_test:
        print("[Pipeline] Running in --sample-test mode with multi-cluster sample jobs.")
        raw_candidates = create_sample_jobs()
        # Filter samples to verify filtering logic
        from fetcher import is_valid_seniority, is_valid_location, matches_target_cluster
        candidates = []
        for job in raw_candidates:
            v_loc = is_valid_location(job["location"])
            v_sen, reason = is_valid_seniority(job["title"], job["description"])
            v_clu, cluster_name = matches_target_cluster(job["title"], job["description"])
            if v_loc and v_sen and v_clu:
                job["inferred_cluster"] = cluster_name
                candidates.append(job)
            else:
                print(f"[Filter] Discarded '{job['title']}': {reason}")
    else:
        candidates = fetch_and_filter_all_jobs()

    if limit > 0:
        candidates = candidates[:limit]

    print(f"\n[Pipeline] Found {len(candidates)} candidate jobs matching location and seniority filters.")

    # 4. Deduplication & Scoring
    scored_count = 0
    skipped_count = 0
    top_matches = []

    for i, job in enumerate(candidates, start=1):
        url = job.get("url", "")
        title = job.get("title", "")
        company = job.get("company", "")
        location = job.get("location", "")
        source = job.get("source", "")

        # Check deduplication database
        if is_job_seen(conn, url, title, company):
            skipped_count += 1
            continue

        print(f"\n[{i}/{len(candidates)}] Evaluating: {title} @ {company} ({location})")
        
        # Score the job
        score_res = score_job_with_gemini(job, resume_text)
        print(f"  -> Score: {score_res.score}/10 | Cluster: {score_res.role_category} | Exp: {score_res.experience_required}")
        print(f"  -> Reason: {score_res.match_reason}")

        scored_count += 1

        if not dry_run:
            # Mark seen & save scored job
            mark_job_seen(conn, url, title, company, location, source)
            save_scored_job(conn, job, score_res.model_dump())

        if score_res.score >= min_score:
            top_matches.append({
                "title": title,
                "company": company,
                "location": location,
                "score": score_res.score,
                "category": score_res.role_category,
                "experience": score_res.experience_required,
                "reason": score_res.match_reason,
                "url": url,
            })

    # 5. Summary Report
    print("\n" + "=" * 70)
    print(f" Pipeline Run Summary")
    print(f" Evaluated & Scored: {scored_count} | Already Seen (Skipped): {skipped_count}")
    print(f" Matches (Score >= {min_score}): {len(top_matches)}")
    print("=" * 70)

    if top_matches:
        print("\nTOP RANKED MATCHES:")
        for idx, match in enumerate(top_matches, start=1):
            print(f"\n#{idx} [{match['score']}/10] {match['title']} - {match['company']}")
            print(f"    Location: {match['location']} | Cluster: {match['category']} | Exp: {match['experience']}")
            print(f"    Match Rationale: {match['reason']}")
            print(f"    Apply: {match['url']}")

    # 6. Database Stats
    stats = get_stats(conn)
    print("\n[DB Stats] Total Tracked Jobs in DB:", stats["total_seen"], "| High Matches (>=7):", stats["high_match"])
    conn.close()

    # 7. Dispatch Email Digest
    if send_email or (not dry_run and top_matches):
        print("\n[Pipeline] Dispatching daily email digest...")
        from emailer import send_digest_email
        send_digest_email(
            jobs=top_matches,
            min_score=min_score,
            dry_run=dry_run,
        )

def main():
    parser = argparse.ArgumentParser(description="JobScout-AI Job Fetcher & Resume Matcher")
    parser.add_argument("--limit", type=int, default=50, help="Max candidate jobs to process")
    parser.add_argument("--min-score", type=int, default=7, help="Minimum score threshold (1-10) to highlight")
    parser.add_argument("--dry-run", action="store_true", help="Do not save scored jobs or update seen jobs in DB")
    parser.add_argument("--sample-test", action="store_true", help="Run end-to-end test with sample multi-cluster jobs")
    parser.add_argument("--send-email", action="store_true", help="Dispatch email digest of new high-match jobs")
    args = parser.parse_args()

    run_pipeline(
        limit=args.limit,
        min_score=args.min_score,
        dry_run=args.dry_run,
        sample_test=args.sample_test,
        send_email=args.send_email,
    )

if __name__ == "__main__":
    main()
