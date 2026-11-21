import re
import sqlite3
from pathlib import Path
from typing import Optional, Dict, Any, List
from config import DB_PATH

def normalize_text(text: Optional[str]) -> str:
    """Normalize string by lowercasing and stripping non-alphanumeric chars."""
    if not text:
        return ""
    text = text.lower().strip()
    return re.sub(r"[^a-z0-9]", "", text)

def compute_job_key(title: str, company: str) -> str:
    """Generate a consistent deduplication key based on normalized title and company."""
    norm_title = normalize_text(title)
    norm_company = normalize_text(company)
    return f"{norm_title}::{norm_company}"

def init_db(db_path: Path = DB_PATH) -> sqlite3.Connection:
    """Initialize SQLite database with required tables and indexes."""
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    with conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS seen_jobs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                job_key TEXT UNIQUE,
                url TEXT UNIQUE,
                title TEXT,
                company TEXT,
                location TEXT,
                source TEXT,
                seen_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_seen_jobs_key ON seen_jobs(job_key);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_seen_jobs_url ON seen_jobs(url);")

        conn.execute("""
            CREATE TABLE IF NOT EXISTS scored_jobs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                job_key TEXT,
                url TEXT UNIQUE,
                title TEXT,
                company TEXT,
                location TEXT,
                source TEXT,
                role_category TEXT,
                experience_required TEXT,
                score INTEGER,
                match_reason TEXT,
                description_snippet TEXT,
                scored_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_scored_jobs_score ON scored_jobs(score);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_scored_jobs_key ON scored_jobs(job_key);")
    return conn

def is_job_seen(conn: sqlite3.Connection, url: str, title: str, company: str) -> bool:
    """
    Check if a job has already been seen either by exact URL
    or by normalized (title, company) combination.
    """
    cur = conn.cursor()
    # Check by URL
    if url:
        cur.execute("SELECT 1 FROM seen_jobs WHERE url = ? LIMIT 1;", (url.strip(),))
        if cur.fetchone():
            return True

    # Check by normalized title & company
    key = compute_job_key(title, company)
    if key and key != "::":
        cur.execute("SELECT 1 FROM seen_jobs WHERE job_key = ? LIMIT 1;", (key,))
        if cur.fetchone():
            return True

    return False

def mark_job_seen(
    conn: sqlite3.Connection,
    url: str,
    title: str,
    company: str,
    location: str = "",
    source: str = "",
) -> bool:
    """Record a job in seen_jobs. Returns True if inserted, False if already exists."""
    key = compute_job_key(title, company)
    cleaned_url = url.strip() if url else f"urn:job:{key}"
    try:
        with conn:
            conn.execute(
                """
                INSERT INTO seen_jobs (job_key, url, title, company, location, source)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(url) DO NOTHING;
                """,
                (key, cleaned_url, title, company, location, source),
            )
        return True
    except sqlite3.IntegrityError:
        return False

def save_scored_job(
    conn: sqlite3.Connection,
    job: Dict[str, Any],
    score_data: Dict[str, Any],
) -> bool:
    """Save scored job results into scored_jobs table."""
    key = compute_job_key(job.get("title", ""), job.get("company", ""))
    url = job.get("url", "").strip() or f"urn:job:{key}"
    description = job.get("description", "")
    snippet = description[:400] if description else ""

    try:
        with conn:
            conn.execute(
                """
                INSERT INTO scored_jobs (
                    job_key, url, title, company, location, source,
                    role_category, experience_required, score, match_reason,
                    description_snippet
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(url) DO UPDATE SET
                    score = excluded.score,
                    match_reason = excluded.match_reason,
                    role_category = excluded.role_category,
                    experience_required = excluded.experience_required,
                    scored_at = CURRENT_TIMESTAMP;
                """,
                (
                    key,
                    url,
                    job.get("title", ""),
                    job.get("company", ""),
                    job.get("location", ""),
                    job.get("source", ""),
                    score_data.get("role_category", "Unknown"),
                    score_data.get("experience_required", "Unknown"),
                    score_data.get("score", 0),
                    score_data.get("match_reason", ""),
                    snippet,
                ),
            )
        return True
    except sqlite3.Error as e:
        print(f"[DB Error] Failed to save scored job: {e}")
        return False

def get_top_scored_jobs(
    conn: sqlite3.Connection,
    min_score: int = 7,
    limit: int = 50,
) -> List[Dict[str, Any]]:
    """Fetch top scored jobs from the database."""
    cur = conn.cursor()
    cur.execute(
        """
        SELECT title, company, location, source, role_category,
               experience_required, score, match_reason, url, scored_at
        FROM scored_jobs
        WHERE score >= ?
        ORDER BY score DESC, scored_at DESC
        LIMIT ?;
        """,
        (min_score, limit),
    )
    return [dict(row) for row in cur.fetchall()]

def get_db_stats(conn: sqlite3.Connection) -> Dict[str, int]:
    """Return counts of total seen and scored jobs."""
    cur = conn.cursor()
    cur.execute("SELECT COUNT(*) FROM seen_jobs;")
    total_seen = cur.fetchone()[0]
    cur.execute("SELECT COUNT(*) FROM scored_jobs;")
    total_scored = cur.fetchone()[0]
    cur.execute("SELECT COUNT(*) FROM scored_jobs WHERE score >= 7;")
    high_match = cur.fetchone()[0]
    return {
        "total_seen": total_seen,
        "total_scored": total_scored,
        "high_match": high_match,
    }

get_stats = get_db_stats

