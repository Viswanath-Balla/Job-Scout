import os
from pathlib import Path
from typing import Optional
from dotenv import load_dotenv

# Load environment variables from .env file if present
load_dotenv()

# Base directories
BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / os.getenv("DB_PATH", "seen_jobs.db")
RESUME_PATH = BASE_DIR / os.getenv("RESUME_PATH", "resume.pdf")
RESUME_TEXT = os.getenv("RESUME_TEXT", "")

# Gemini Configuration
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")
GEMINI_FALLBACK_MODELS = [
    m.strip()
    for m in os.getenv("GEMINI_FALLBACK_MODELS", "gemini-3.5-flash").split(",")
    if m.strip()
]

# RapidAPI / JSearch Configuration
# Free tier: 200 requests/month (https://rapidapi.com/letscrape-6bRBa3qguO5/api/jsearch)
RAPIDAPI_KEY = os.getenv("RAPIDAPI_KEY", "")
JSEARCH_DATE_POSTED = os.getenv("JSEARCH_DATE_POSTED", "week")

# SerpApi Google Jobs Configuration (Optional secondary source)
# Free tier: 100 searches/month (https://serpapi.com/)
SERPAPI_KEY = os.getenv("SERPAPI_KEY", "")

# Direct ATS Tracking (Configurable company slugs)
GREENHOUSE_COMPANY_SLUGS = [
    s.strip()
    for s in os.getenv(
        "GREENHOUSE_COMPANY_SLUGS",
        "postman,razorpay,cred,swiggy,groww,atlan",
    ).split(",")
    if s.strip()
]

LEVER_COMPANY_SLUGS = [
    s.strip()
    for s in os.getenv(
        "LEVER_COMPANY_SLUGS",
        "browserstack,hotstar,atlan",
    ).split(",")
    if s.strip()
]

# Priority Companies Tracking (Comma-separated in .env / GitHub Secrets)
DEFAULT_PRIORITY_COMPANIES = [
    "Microsoft",
    "Amazon",
    "AWS",
    "Netflix",
    "NVIDIA",
    "Accenture",
    "Deloitte",
    "TCS",
    "Infosys",
    "Google",
    "Visa",
    "Qualcomm",
    "Sanofi",
]


def parse_priority_companies(raw: str = "") -> list[str]:
    """Parse comma-separated priority companies, stripping whitespace and deduplicating case-insensitively."""
    source = [c.strip() for c in raw.split(",") if c.strip()] if raw and raw.strip() else list(DEFAULT_PRIORITY_COMPANIES)
    seen = set()
    result = []
    for name in source:
        key = name.lower()
        if key not in seen:
            seen.add(key)
            result.append(name)
    return result


PRIORITY_COMPANIES = parse_priority_companies(os.getenv("PRIORITY_COMPANIES", ""))

# Email & SMTP Configuration
def parse_bool_env(raw: Optional[str], default: bool = True) -> bool:
    """Parse boolean environment variable supporting true/1/yes/on and false/0/no/off."""
    if raw is None or not raw.strip():
        return default
    val = raw.strip().lower()
    if val in {"true", "1", "yes", "on"}:
        return True
    if val in {"false", "0", "no", "off"}:
        return False
    return default


EMAIL_ENABLED = parse_bool_env(os.getenv("EMAIL_ENABLED"), default=True)
SENDER_EMAIL = os.getenv("SENDER_EMAIL", "")
GMAIL_APP_PASSWORD = os.getenv("GMAIL_APP_PASSWORD", "")
RECIPIENT_EMAIL = os.getenv("RECIPIENT_EMAIL", "viswanathballa1420@gmail.com")
SMTP_HOST = os.getenv("SMTP_HOST", "smtp.gmail.com")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))

# Target Locations
TARGET_CITIES = [
    "hyderabad",
    "bengaluru",
    "bangalore",
    "mumbai",
    "pune",
    "chennai",
]

REMOTE_LOCATIONS = [
    "remote",
    "work from home",
    "wfh",
    "anywhere",
    "worldwide",
    "global",
    "india",
    "telecommute",
]

# Seniority Filtering Rules
EXCLUDE_TITLE_KEYWORDS = [
    "senior",
    "sr.",
    "sr ",
    "sr-",
    "lead",
    "principal",
    "staff",
    "architect",
    "manager",
    "director",
    "head of",
    "head",
    "vp",
    "vice president",
    "chief",
    "specialist iii",
    "level 3",
    "level iii",
    "tier 3",
    "expert",
]

# Experience thresholds: reject any mention of 3+ years experience
EXCLUDE_EXP_PATTERNS = [
    r"\b(?:[3-9]|\d{2,})\s*(?:\+|plus|\s*to\s*\d+)?\s*(?:years?|yrs?)\b",
    r"\b(?:minimum|min|at least)\s*(?:[3-9]|\d{2,})\s*(?:years?|yrs?)\b",
    r"\b(?:[3-9]|\d{2,})\s*-\s*\d+\s*(?:years?|yrs?)\b",
]

# Preferred Entry-Level & Fresher Indicators
ENTRY_LEVEL_MARKERS = [
    "intern",
    "internship",
    "fresher",
    "freshers",
    "entry level",
    "entry-level",
    "graduate engineer trainee",
    "get",
    "associate",
    "junior",
    "jr.",
    "jr ",
    "trainee",
    "0-1",
    "0-2",
    "0 to 1",
    "0 to 2",
    "0 - 2",
    "0 - 1",
    "sde-1",
    "sde 1",
    "sde i",
    "software engineer 1",
    "software engineer i",
    "college",
    "campus",
    "batch of 202",
    "2026",
    "2027",
]

# Target Role Clusters
ROLE_CLUSTERS = {
    "AI / ML / GenAI": [
        "ai engineer",
        "machine learning engineer",
        "ml engineer",
        "junior ml engineer",
        "associate ml engineer",
        "applied ai engineer",
        "ai developer",
        "ai application developer",
        "generative ai engineer",
        "genai engineer",
        "junior llm engineer",
        "llm engineer",
        "rag engineer",
        "ai integration engineer",
        "ai solutions engineer",
        "conversational ai engineer",
        "ai automation engineer",
        "document ai engineer",
        "idp engineer",
        "nlp engineer",
        "computer vision engineer",
        "mlops engineer",
        "ml platform engineer",
        "ml infrastructure engineer",
    ],
    "Data Science & Analytics": [
        "data scientist",
        "junior data scientist",
        "associate data scientist",
        "graduate data scientist",
        "applied data scientist",
        "data science associate",
        "predictive science associate",
        "decision science associate",
        "data analyst",
        "junior data analyst",
        "associate data analyst",
        "graduate data analyst",
        "business analyst",
        "bi analyst",
        "technology analyst",
        "analytics analyst",
        "reporting analyst",
        "product analyst",
        "operations analyst",
        "sql analyst",
    ],
    "Backend / Python / SWE": [
        "python developer",
        "python backend developer",
        "fastapi developer",
        "junior backend engineer",
        "associate software engineer",
        "sde-1",
        "sde 1",
        "graduate software engineer",
        "software engineer fresher",
        "software engineer trainee",
        "graduate engineer trainee",
        "get",
        "systems engineer",
        "technology analyst",
        "junior application engineer",
        "junior product engineer",
        "programmer analyst trainee",
    ],
    "Data & Cloud": [
        "junior data engineer",
        "associate data engineer",
        "data engineer fresher",
        "etl developer",
        "etl engineer",
        "sql developer",
        "database engineer",
        "data integration engineer",
        "data platform engineer",
        "associate cloud developer",
        "junior aws developer",
        "integration analyst",
        "engineering analyst",
    ],
}

# Non-target function filtering (rejected unless title also contains an engineering/data/AI override)
NON_TARGET_TITLE_KEYWORDS = [
    "sales",
    "account executive",
    "recruiter",
    "human resources",
    "marketing",
    "content",
    "copywriter",
    "freelance writer",
    "procurement",
    "accounting",
    "bookkeeper",
    "payroll",
    "customer support",
    "office assistant",
    "telecaller",
]

TARGET_OVERRIDE_KEYWORDS = [
    "engineer",
    "developer",
    "scientist",
    "analyst",
    "data",
    "machine learning",
    "ai",
    "python",
    "sql",
    "backend",
    "software",
]

# Focused JSearch queries covering both entry-level FTEs and internships across the 4 clusters
# 5 daily queries * 30 days = 150 calls/month (safely inside 200 calls/month free quota)
# Dedicated FULLTIME queries pass employment_types="FULLTIME" + under_3_years_experience,no_experience
JSEARCH_QUERY_SPECS = [
    {
        "query": "AI ML GenAI engineer junior associate fresher India",
        "employment_types": "FULLTIME",
        "job_requirements": "under_3_years_experience,no_experience",
    },
    {
        "query": "Python FastAPI backend software engineer trainee GET India",
        "employment_types": "FULLTIME",
        "job_requirements": "under_3_years_experience,no_experience",
    },
    {
        "query": "Data scientist data analyst data engineer junior fresher India",
        "employment_types": "FULLTIME",
        "job_requirements": "under_3_years_experience,no_experience",
    },
    {
        "query": "AI ML data science software engineer intern India",
        "employment_types": "INTERN",
        "job_requirements": None,
    },
    {
        "query": "Python backend AI developer intern remote India",
        "employment_types": "INTERN",
        "job_requirements": None,
    },
]

JSEARCH_QUERIES = [spec["query"] for spec in JSEARCH_QUERY_SPECS]

# Candidate Profile Defaults
CANDIDATE_PROFILE = {
    "education": "B.Tech in Computer Science and Engineering (AI & ML), Class of 2027",
    "skills": [
        "Python",
        "FastAPI",
        "Gemini API / LLM APIs",
        "LangChain",
        "Scikit-learn",
        "SQL",
        "TiDB / PostgreSQL / MySQL",
        "AWS S3",
        "DuckDB",
        "WebSockets",
    ],
    "target_roles": "Internships, off-campus fresher drives, and entry-level positions (0-2 years of experience)",
}
