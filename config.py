import os
from pathlib import Path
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

# Adzuna API Configuration
ADZUNA_APP_ID = os.getenv("ADZUNA_APP_ID", "")
ADZUNA_APP_KEY = os.getenv("ADZUNA_APP_KEY", "")
ADZUNA_COUNTRY = "in"

# Email & SMTP Configuration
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

# Grouped search queries for search APIs
SEARCH_QUERIES = [
    "Python Developer",
    "FastAPI",
    "Machine Learning",
    "AI Engineer",
    "GenAI",
    "Data Scientist",
    "Data Analyst",
    "Graduate Engineer Trainee",
    "Junior Backend Engineer",
    "Associate Data Engineer",
    "MLOps",
]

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
