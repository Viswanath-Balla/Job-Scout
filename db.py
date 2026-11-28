import re
import sqlite3
from urllib.parse import urlparse, urlunparse
from pathlib import Path
from typing import Optional, Dict, Any, List, Tuple
from config import DB_PATH

def normalize_url(url: Optional[str]) -> str:
    """
    Normalize URL for reliable deduplication:
    - Strip leading/trailing whitespace
    - Lowercase scheme, domain/host, and path
    - Strip query strings (?...) and fragments (#...)
    - Strip trailing slash from path (unless path is root '/')
    """
    if not url:
        return ""
    u = url.strip()
    if not u:
        return ""

    parsed = urlparse(u)
    if not parsed.scheme and not parsed.netloc:
        # e.g. relative URL or urn:job:...
        clean = u.split("?")[0].split("#")[0].strip().lower()
        return clean.rstrip("/") if clean != "/" else "/"

    clean_scheme = parsed.scheme.lower()
    clean_netloc = parsed.netloc.lower()
    clean_path = parsed.path.rstrip("/") if parsed.path != "/" else "/"
    normalized = urlunparse((clean_scheme, clean_netloc, clean_path, "", "", ""))
    return normalized.lower().strip()

def normalize_title_company(title: Optional[str], company: Optional[str]) -> Tuple[str, str]:
    """Normalize (title, company) keys by lowercasing and stripping extra whitespace."""
    norm_title = re.sub(r"\s+", " ", (title or "").strip().lower())
    norm_company = re.sub(r"\s+", " ", (company or "").strip().lower())
    return norm_title, norm_company

def normalize_text(text: Optional[str]) -> str:
    """Normalize string by lowercasing and stripping non-alphanumeric chars."""
    if not text:
        return ""
    text = text.lower().strip()
    return re.sub(r"[^a-z0-9]", "", text)

def compute_job_key(title: str, company: str) -> str:
    """Generate a consistent deduplication key based on normalized title and company."""
    norm_title, norm_company = normalize_title_company(title, company)
    clean_title = re.sub(r"[^a-z0-9]", "", norm_title)
    clean_company = re.sub(r"[^a-z0-9]", "", norm_company)
    return f"{clean_title}::{clean_company}"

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
    Check if a job has already been seen either by exact/normalized URL
    or by normalized (title, company) combination.
    """
    cur = conn.cursor()

    # Check by normalized URL and raw URL
    norm_url = normalize_url(url)
    raw_url = url.strip() if url else ""

    if norm_url:
        cur.execute("SELECT 1 FROM seen_jobs WHERE url = ? LIMIT 1;", (norm_url,))
        if cur.fetchone():
            return True

    if raw_url and raw_url != norm_url:
        cur.execute("SELECT 1 FROM seen_jobs WHERE url = ? LIMIT 1;", (raw_url,))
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
    norm_url = normalize_url(url)
    cleaned_url = norm_url if norm_url else (url.strip() if url else f"urn:job:{key}")
    try:
        with conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO seen_jobs (job_key, url, title, company, location, source)
                VALUES (?, ?, ?, ?, ?, ?);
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
    norm_url = normalize_url(job.get("url", ""))
    url = norm_url if norm_url else (job.get("url", "").strip() or f"urn:job:{key}")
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

