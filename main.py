import argparse
import sys
from typing import List, Dict, Any

from config import DB_PATH, RESUME_PATH, GEMINI_MODEL, EMAIL_ENABLED
from db import (
    init_db,
    is_job_seen,
    mark_job_seen,
    save_scored_job,
    get_top_scored_jobs,
    get_stats,
)
from fetcher import (
    fetch_and_filter_all_jobs,
    is_internship_role,
    is_priority_company,
    select_balanced_candidates,
)
from scorer import (
    extract_resume_text,
    score_jobs_in_batches,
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
    limit: int = 30,
    min_score: int = 7,
    dry_run: bool = False,
    sample_test: bool = False,
    send_email: bool = False,
):
    print_banner()

    if not dry_run and not EMAIL_ENABLED:
        print(
            "[Pipeline] Service is paused (EMAIL_ENABLED=false). "
            "Skipping job fetching, Gemini scoring, DB updates, and email dispatch."
        )
        return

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
            _, cluster_name = matches_target_cluster(job["title"], job["description"])
            if v_loc and v_sen:
                job["inferred_cluster"] = cluster_name or "General / Unclassified"
                job["is_priority"] = is_priority_company(job["company"])
                candidates.append(job)
            else:
                print(f"[Filter] Discarded '{job['title']}': {reason}")
    else:
        candidates = fetch_and_filter_all_jobs()

    print(f"\n[Pipeline] Found {len(candidates)} candidate jobs matching location and seniority filters.")

    # 4. Deduplication & Batched Scoring
    # Filter seen jobs first before applying --limit so seen postings don't waste limit capacity
    unseen_candidates = []
    skipped_count = 0

    for job in candidates:
        url = job.get("url", "")
        title = job.get("title", "")
        company = job.get("company", "")

        if is_job_seen(conn, url, title, company):
            skipped_count += 1
            continue
        unseen_candidates.append(job)

    print(f"\n[Pipeline] Candidates after DB deduplication: {len(unseen_candidates)} unseen | {skipped_count} already seen in DB (skipped)")

    if limit > 0 and len(unseen_candidates) > limit:
        print(f"[Pipeline] Applying --limit {limit}: selecting balanced FTE/Intern slice from {len(unseen_candidates)} unseen candidates.")
        unseen_candidates = select_balanced_candidates(unseen_candidates, limit)

    scored_pairs, batch_stats = score_jobs_in_batches(
        unseen_candidates,
        resume_text=resume_text,
        batch_size=5,
    )

    scored_count = len(scored_pairs)
    top_matches = []

    for i, (job, score_res) in enumerate(scored_pairs, start=1):
        url = job.get("url", "")
        title = job.get("title", "")
        company = job.get("company", "")
        location = job.get("location", "")
        source = job.get("source", "")

        print(f"\n[{i}/{scored_count}] Evaluated: {title} @ {company} ({location})")
        print(f"  -> Score: {score_res.score}/10 | Cluster: {score_res.role_category} | Exp: {score_res.experience_required}")
        print(f"  -> Reason: {score_res.match_reason}")

        if not dry_run:
            mark_job_seen(conn, url, title, company, location, source)
            save_scored_job(conn, job, score_res.model_dump())

        if score_res.score >= min_score:
            top_matches.append({
                "title": title,
                "company": company,
                "location": location,
                "score": score_res.score,
                "role_category": score_res.role_category,
                "experience_required": score_res.experience_required,
                "employment_type": job.get("employment_type", ""),
                "is_priority": bool(job.get("is_priority", False)),
                "match_reason": score_res.match_reason,
                "url": url,
            })

    # 5. Summary & Batching Diagnostics Report
    eval_interns = sum(
        1
        for j in unseen_candidates
        if is_internship_role(j.get("title", ""), j.get("description", ""), j.get("employment_type"))
    )
    eval_ftes = len(unseen_candidates) - eval_interns
    match_interns = sum(
        1
        for m in top_matches
        if is_internship_role(m.get("title", ""), "", m.get("employment_type"))
    )
    match_ftes = len(top_matches) - match_interns
    match_priority = sum(1 for m in top_matches if m.get("is_priority"))

    print("\n" + "=" * 70)
    print(" Pipeline Run Summary")
    print(f" Total Unseen Candidates: {batch_stats['total_candidates']} (FTE: {eval_ftes} | Intern: {eval_interns}) | Already Seen (Skipped): {skipped_count}")
    print(f" Batches Sent (size=5):   {batch_stats['batches_sent']} | Total Gemini API Calls Used: {batch_stats['api_calls_used']}")
    print(f" Single-Job Fallbacks:    {len(batch_stats['single_fallback_jobs'])} | Heuristic Fallbacks: {len(batch_stats['heuristic_fallback_jobs'])}")
    if batch_stats["single_fallback_jobs"]:
        print(f"   -> Single Fallback Jobs:    {', '.join(batch_stats['single_fallback_jobs'])}")
    if batch_stats["heuristic_fallback_jobs"]:
        print(f"   -> Heuristic Fallback Jobs: {', '.join(batch_stats['heuristic_fallback_jobs'])}")
    print(f" Matches (Score >= {min_score}):   {len(top_matches)} (FTE: {match_ftes} | Intern: {match_interns} | Priority: {match_priority})")
    print("=" * 70)

    if top_matches:
        print("\nTOP RANKED MATCHES:")
        for idx, match in enumerate(top_matches, start=1):
            print(f"\n#{idx} [{match['score']}/10] {match['title']} - {match['company']}")
            print(f"    Location: {match['location']} | Cluster: {match['role_category']} | Exp: {match['experience_required']}")
            print(f"    Match Rationale: {match['match_reason']}")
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
            fte_evaluated_count=eval_ftes,
        )

def main():
    parser = argparse.ArgumentParser(description="JobScout-AI Job Fetcher & Resume Matcher")
    parser.add_argument("--limit", type=int, default=30, help="Max candidate jobs to process (default: 30)")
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
