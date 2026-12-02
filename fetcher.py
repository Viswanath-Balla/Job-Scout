import re
import html
from typing import List, Dict, Any, Optional, Tuple
import httpx
from pydantic import BaseModel, Field

from config import (
    RAPIDAPI_KEY,
    JSEARCH_DATE_POSTED,
    JSEARCH_QUERIES,
    JSEARCH_QUERY_SPECS,
    SERPAPI_KEY,
    GREENHOUSE_COMPANY_SLUGS,
    LEVER_COMPANY_SLUGS,
    TARGET_CITIES,
    REMOTE_LOCATIONS,
    EXCLUDE_TITLE_KEYWORDS,
    EXCLUDE_EXP_PATTERNS,
    ENTRY_LEVEL_MARKERS,
    ROLE_CLUSTERS,
    NON_TARGET_TITLE_KEYWORDS,
    TARGET_OVERRIDE_KEYWORDS,
    PRIORITY_COMPANIES,
)
from db import normalize_url, compute_job_key

class JobPosting(BaseModel):
    """Unified Pydantic model for normalized job postings across all sources."""
    title: str = Field(..., description="Job role title")
    company: str = Field(..., description="Company or hiring organization")
    location: str = Field(..., description="Job location or Remote indicator")
    description: str = Field(..., description="Cleaned job description text")
    apply_url: str = Field(..., description="Direct link or application URL")
    source: str = Field(..., description="Data origin (e.g. JSearch, RemoteOK, Greenhouse, Lever)")
    posted_at: Optional[str] = Field(None, description="Timestamp or date string of job posting")
    employment_type: Optional[str] = Field(None, description="Employment type (e.g. FULLTIME, INTERN)")
    inferred_cluster: Optional[str] = Field(None, description="Matched role cluster")
    is_priority: bool = Field(False, description="Whether the hiring company matches PRIORITY_COMPANIES")

    @property
    def url(self) -> str:
        """Alias for apply_url to ensure backwards compatibility."""
        return self.apply_url

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dict with both 'apply_url' and 'url' populated."""
        d = self.model_dump()
        d["url"] = self.apply_url
        return d

    def get(self, key: str, default: Any = None) -> Any:
        """Dict-like .get() accessor for seamless pipeline interoperability."""
        if key == "url":
            return self.apply_url
        val = getattr(self, key, None)
        return val if val is not None else default

    def __getitem__(self, item: str) -> Any:
        if item == "url":
            return self.apply_url
        if hasattr(self, item):
            return getattr(self, item)
        raise KeyError(item)

    def __contains__(self, item: str) -> bool:
        if item == "url":
            return True
        return hasattr(self, item)

def clean_html(raw_html: str) -> str:
    """Strip HTML markup, multiple whitespace, and unescape entities."""
    if not raw_html:
        return ""
    clean = re.sub(r"<[^>]+>", " ", raw_html)
    clean = html.unescape(clean)
    return re.sub(r"\s+", " ", clean).strip()

def matches_target_cluster(title: str, description: str = "") -> Tuple[bool, Optional[str]]:
    """
    Check if the job matches any of our 4 target role clusters using exact word boundaries.
    Returns (is_match, cluster_name).
    """
    text_to_check = f"{title.lower()} {description[:600].lower()}"

    for cluster_name, keywords in ROLE_CLUSTERS.items():
        for kw in keywords:
            pattern = rf"\b{re.escape(kw)}\b"
            if re.search(pattern, text_to_check):
                return True, cluster_name

    # Check for general tech domain keywords
    generic_matches = [
        ("AI / ML / GenAI", [
            r"\bmachine learning\b", r"\bdeep learning\b", r"\bgenai\b",
            r"\bgenerative ai\b", r"\bllms?\b", r"\brag\b",
            r"\bartificial intelligence\b", r"\bai engineer\b", r"\bai developer\b",
        ]),
        ("Data Science & Analytics", [
            r"\bdata science\b", r"\bdata scientist\b", r"\bdata analytics\b",
            r"\bpredictive analytics\b", r"\bbi analyst\b", r"\bdata analyst\b",
        ]),
        ("Backend / Python / SWE", [
            r"\bpython\b", r"\bfastapi\b", r"\bdjango\b", r"\bflask\b",
            r"\bbackend engineer\b", r"\bsoftware engineer\b", r"\bsde\b",
        ]),
        ("Data & Cloud", [
            r"\bdata engineer\b", r"\betl\b", r"\baws developer\b",
            r"\bcloud engineer\b", r"\bdatabase developer\b",
        ]),
    ]
    for cluster_name, patterns in generic_matches:
        for pat in patterns:
            if re.search(pat, text_to_check):
                return True, cluster_name

    return False, None

def is_valid_location(location_str: str) -> bool:
    """
    Validate if location is empty, Remote, Worldwide, India, or within target Indian tech hubs.
    Target Cities: Hyderabad, Bengaluru/Bangalore, Mumbai, Pune, Chennai.
    """
    if not location_str or not location_str.strip():
        return True
    loc = location_str.lower()

    # Check target cities
    for city in TARGET_CITIES:
        if city in loc:
            return True

    # Check remote / worldwide / India keywords
    for remote_kw in REMOTE_LOCATIONS:
        if remote_kw in loc:
            return True

    return False

def is_valid_seniority(title: str, description: str = "") -> Tuple[bool, str]:
    """
    Hard-filter only obvious senior/non-entry roles:
    1. Reject Senior/Sr./Lead/Staff/Principal/Architect/Head/Director/VP/Manager titles.
    2. Reject roles clearly requiring 3+ years of experience (while allowing 0-3 / up to 3 years).
    All other roles pass through so Gemini evaluates nuanced fit.
    """
    title_lower = title.lower()
    desc_lower = description.lower()

    # Rule 1: Reject excluded title keywords
    for excl in EXCLUDE_TITLE_KEYWORDS:
        pattern = rf"(^|[\s\-_/,\.\(]){re.escape(excl)}([\s\-_/,\.\)]|$)"
        if re.search(pattern, title_lower):
            return False, f"Disallowed seniority in title ('{excl}')"

    # Rule 2: Reject roles explicitly requiring 3+ years experience
    # Preserve explicit entry-level ranges like '0-3 years', '0 to 3 years', 'up to 3 years'
    full_text = f"{title_lower} {desc_lower}"
    masked_text = re.sub(
        r"\b(?:0\s*(?:-|to)\s*[1-3]|up\s+to\s+[1-3])\s*(?:years?|yrs?)\b",
        "entry_range",
        full_text,
    )
    for exp_pat in EXCLUDE_EXP_PATTERNS:
        match = re.search(exp_pat, masked_text)
        if match:
            matched_str = match.group(0)
            return False, f"Disallowed experience requirement ({matched_str})"

    return True, "Passed hard seniority filter"


def is_internship_role(
    title: str,
    description: str = "",
    employment_type: Optional[str] = None,
) -> bool:
    """
    Return True if the posting is primarily an internship role.
    Explicit FULLTIME employment_type overrides incidental description mentions
    such as 'prior internship experience preferred'.
    """
    title_lower = (title or "").lower()
    if re.search(r"\b(?:intern|internship|interns)\b", title_lower):
        return True

    emp_lower = (employment_type or "").strip().lower()
    if emp_lower in {"fulltime", "full_time", "full-time", "full time"}:
        return False
    if "intern" in emp_lower:
        return True

    desc_prefix = (description or "")[:300].lower()
    if re.search(r"\b(?:this is an internship|internship role|summer intern|winter intern)\b", desc_prefix):
        return True
    return False


_PRIORITY_ALIASES: Dict[str, List[str]] = {
    "aws": ["amazon web services"],
    "tcs": ["tata consultancy services"],
}


def is_priority_company(
    company: Optional[str],
    priority_companies: List[str] = PRIORITY_COMPANIES,
) -> bool:
    """
    Match company name against priority_companies using case-insensitive
    alphanumeric token boundaries (e.g. 'AWS' matches 'AWS India' but not 'Claws').
    """
    company_lower = (company or "").strip().lower()
    if not company_lower:
        return False

    for target in priority_companies:
        token = (target or "").strip().lower()
        if not token:
            continue
        candidates = [token] + _PRIORITY_ALIASES.get(token, [])
        for cand in candidates:
            pattern = rf"(?<![a-z0-9]){re.escape(cand)}(?![a-z0-9])"
            if re.search(pattern, company_lower):
                return True
    return False


def _job_is_priority(job: Any) -> bool:
    if hasattr(job, "is_priority"):
        return bool(job.is_priority)
    if isinstance(job, dict):
        if "is_priority" in job:
            return bool(job["is_priority"])
        return is_priority_company(job.get("company"))
    return False


def interleave_candidates_by_track(jobs: List[Any]) -> List[Any]:
    """
    Round-robin interleave FTE and Internship candidates so neither track
    crowds the other out when --limit is applied, prioritizing priority-company
    postings stably within each track.
    """
    fte_jobs: List[Any] = []
    intern_jobs: List[Any] = []
    for job in jobs:
        title = job.title if hasattr(job, "title") else job.get("title", "")
        desc = job.description if hasattr(job, "description") else job.get("description", "")
        emp_type = job.employment_type if hasattr(job, "employment_type") else job.get("employment_type")
        if is_internship_role(title, desc, emp_type):
            intern_jobs.append(job)
        else:
            fte_jobs.append(job)

    fte_jobs.sort(key=lambda j: not _job_is_priority(j))
    intern_jobs.sort(key=lambda j: not _job_is_priority(j))

    balanced: List[Any] = []
    max_len = max(len(fte_jobs), len(intern_jobs))
    for i in range(max_len):
        if i < len(fte_jobs):
            balanced.append(fte_jobs[i])
        if i < len(intern_jobs):
            balanced.append(intern_jobs[i])
    return balanced


def select_balanced_candidates(jobs: List[Any], limit: int) -> List[Any]:
    """
    Select up to `limit` unseen candidates while reserving up to half of the
    slots for unseen FTEs (and half for unseen Internships) when available,
    filling any unused capacity from the other track. Priority-company roles
    are stably placed first within each track.
    """
    if limit <= 0 or len(jobs) <= limit:
        return interleave_candidates_by_track(jobs)

    fte_jobs: List[Any] = []
    intern_jobs: List[Any] = []
    for job in jobs:
        title = job.title if hasattr(job, "title") else job.get("title", "")
        desc = job.description if hasattr(job, "description") else job.get("description", "")
        emp_type = job.employment_type if hasattr(job, "employment_type") else job.get("employment_type")
        if is_internship_role(title, desc, emp_type):
            intern_jobs.append(job)
        else:
            fte_jobs.append(job)

    fte_jobs.sort(key=lambda j: not _job_is_priority(j))
    intern_jobs.sort(key=lambda j: not _job_is_priority(j))

    half = max(limit // 2, 1)
    fte_take = min(len(fte_jobs), half)
    intern_take = min(len(intern_jobs), limit - fte_take)
    # If interns were fewer than remaining capacity, give remaining slots to FTEs
    if fte_take + intern_take < limit:
        fte_take = min(len(fte_jobs), limit - intern_take)

    selected_fte = fte_jobs[:fte_take]
    selected_intern = intern_jobs[:intern_take]
    return interleave_candidates_by_track(selected_fte + selected_intern)

def is_non_target_role(title: str) -> Tuple[bool, str]:
    """
    Reject obvious non-tech/non-analytics roles early if title matches non-target functions
    unless the title also explicitly contains target engineering/data/AI keywords.
    Returns (is_rejected, reason).
    """
    title_lower = title.lower()
    matched_non_target = None
    for kw in NON_TARGET_TITLE_KEYWORDS:
        if re.search(rf"\b{re.escape(kw)}\b", title_lower):
            matched_non_target = kw
            break

    if not matched_non_target:
        return False, ""

    # Allow if title explicitly contains a target engineering/data/AI override keyword
    for override_kw in TARGET_OVERRIDE_KEYWORDS:
        if re.search(rf"\b{re.escape(override_kw)}\b", title_lower):
            return False, ""

    return True, f"Non-target role function ('{matched_non_target}')"

# ==============================================================================
# SOURCE 1: JSearch API (RapidAPI)
# ==============================================================================
def fetch_jsearch_jobs(
    queries: Optional[List[str]] = None,
    date_posted: str = JSEARCH_DATE_POSTED,
    query_specs: Optional[List[Dict[str, Optional[str]]]] = None,
) -> List[JobPosting]:
    """
    Query the JSearch RapidAPI endpoint across the 4 clusters in India.
    Uses employment_types ('FULLTIME' / 'INTERN') and job_requirements on dedicated
    FTE queries so fresher full-time roles are not drowned out by internships.
    Uses 30.0s timeout with 1 retry on timeout/5xx and logs non-200 status/body clearly.
    """
    if not RAPIDAPI_KEY:
        print("[Fetcher] RAPIDAPI_KEY not found in environment. Skipping JSearch live query.")
        return []

    if query_specs is not None:
        specs = query_specs
    elif queries is not None:
        specs = [{"query": q, "employment_types": None, "job_requirements": None} for q in queries]
    else:
        specs = JSEARCH_QUERY_SPECS

    jobs: List[JobPosting] = []
    url = "https://jsearch.p.rapidapi.com/search-v2"
    headers = {
        "X-RapidAPI-Key": RAPIDAPI_KEY,
        "X-RapidAPI-Host": "jsearch.p.rapidapi.com",
    }

    with httpx.Client(timeout=30.0) as client:
        for spec in specs:
            query = spec.get("query", "")
            emp_type_param = spec.get("employment_types")
            job_req_param = spec.get("job_requirements")

            params: Dict[str, str] = {
                "query": query,
                "page": "1",
                "num_pages": "1",
                "country": "in",
                "date_posted": date_posted,
            }
            if emp_type_param:
                params["employment_types"] = emp_type_param
            if job_req_param:
                params["job_requirements"] = job_req_param

            resp = None
            for attempt in range(2):  # Initial attempt + 1 retry on timeout/5xx
                try:
                    resp = client.get(url, headers=headers, params=params)
                    if resp.status_code >= 500 and attempt == 0:
                        print(f"[Fetcher] JSearch 5xx ({resp.status_code}) for '{query}'; retrying once...")
                        continue
                    break
                except httpx.TimeoutException as e:
                    if attempt == 0:
                        print(f"[Fetcher] JSearch timeout for '{query}'; retrying once...")
                        continue
                    print(f"[Fetcher] JSearch timeout after retry for '{query}': {e}")
                    resp = None
                except Exception as e:
                    print(f"[Fetcher] JSearch request error for '{query}': {e}")
                    resp = None
                    break

            if resp is None:
                continue

            if resp.status_code == 200:
                payload = resp.json()
                raw_data = payload.get("data", [])
                results = raw_data.get("jobs", []) if isinstance(raw_data, dict) else raw_data
                for item in results:
                    title = clean_html(item.get("job_title", ""))
                    company = clean_html(item.get("employer_name", "Unknown"))
                    city = item.get("job_city") or ""
                    state = item.get("job_state") or ""
                    country = item.get("job_country") or "India"
                    is_remote = item.get("job_is_remote", False)

                    if is_remote:
                        location = f"Remote ({city}, India)" if city else "Remote (India)"
                    else:
                        loc_parts = [p for p in [city, state, country] if p]
                        location = ", ".join(loc_parts) or "India"

                    apply_url = item.get("job_apply_link") or item.get("job_google_link") or ""
                    desc = clean_html(item.get("job_description", ""))
                    posted_at = item.get("job_posted_at_datetime_utc") or item.get("job_posted_at_timestamp")
                    item_emp_type = item.get("job_employment_type") or emp_type_param

                    if title and apply_url:
                        jobs.append(JobPosting(
                            title=title,
                            company=company,
                            location=location,
                            description=desc,
                            apply_url=apply_url,
                            source="JSearch",
                            posted_at=str(posted_at) if posted_at else None,
                            employment_type=str(item_emp_type) if item_emp_type else None,
                        ))
            else:
                body_preview = resp.text[:300].replace("\n", " ")
                print(
                    f"[Fetcher] JSearch API non-200 response ({resp.status_code}) "
                    f"for query '{query}': {body_preview}"
                )

    print(f"[Fetcher] JSearch retrieved {len(jobs)} jobs.")
    return jobs

# ==============================================================================
# SOURCE 2: SerpApi Google Jobs (Optional Secondary Source)
# ==============================================================================
def fetch_serpapi_jobs() -> List[JobPosting]:
    """
    Query Google Jobs via SerpApi if SERPAPI_KEY is configured in .env.
    """
    if not SERPAPI_KEY:
        return []

    jobs: List[JobPosting] = []
    url = "https://serpapi.com/search.json"
    params = {
        "engine": "google_jobs",
        "q": "fresher junior python OR machine learning OR data engineer OR data scientist",
        "location": "India",
        "gl": "in",
        "hl": "en",
        "api_key": SERPAPI_KEY,
    }
    try:
        with httpx.Client(timeout=12.0) as client:
            resp = client.get(url, params=params)
            if resp.status_code == 200:
                data = resp.json()
                results = data.get("jobs_results", [])
                for item in results:
                    title = clean_html(item.get("title", ""))
                    company = clean_html(item.get("company_name", "Unknown"))
                    location = clean_html(item.get("location", "India"))
                    desc = clean_html(item.get("description", ""))

                    apply_options = item.get("apply_options", [])
                    apply_url = apply_options[0].get("link", "") if apply_options else item.get("share_link", "")
                    posted_at = item.get("detected_extensions", {}).get("posted_at")

                    if title and apply_url:
                        jobs.append(JobPosting(
                            title=title,
                            company=company,
                            location=location,
                            description=desc,
                            apply_url=apply_url,
                            source="SerpApi Google Jobs",
                            posted_at=str(posted_at) if posted_at else None,
                        ))
                print(f"[Fetcher] SerpApi Google Jobs retrieved {len(jobs)} jobs.")
            else:
                print(f"[Fetcher] SerpApi returned status {resp.status_code}")
    except Exception as e:
        print(f"[Fetcher] SerpApi error: {e}")

    return jobs

# ==============================================================================
# SOURCE 3: Keyless Remote JSON Feeds (Remotive & RemoteOK)
# ==============================================================================
def fetch_remotive_jobs() -> List[JobPosting]:
    """Fetch software & data roles from Remotive API for India/Worldwide remote."""
    jobs: List[JobPosting] = []
    endpoints = [
        "https://remotive.com/api/remote-jobs?category=software-dev&limit=40",
        "https://remotive.com/api/remote-jobs?category=data&limit=30",
    ]
    with httpx.Client(timeout=12.0) as client:
        for url in endpoints:
            try:
                resp = client.get(url)
                if resp.status_code == 200:
                    data = resp.json()
                    for item in data.get("jobs", []):
                        location = item.get("candidate_required_location", "")
                        if not any(k in location.lower() for k in ["india", "worldwide", "anywhere", "apac"]):
                            continue

                        title = clean_html(item.get("title", ""))
                        desc = clean_html(item.get("description", ""))
                        company = clean_html(item.get("company_name", "Unknown"))
                        apply_url = item.get("url", "")
                        posted_at = item.get("publication_date", "")

                        if title and apply_url:
                            jobs.append(JobPosting(
                                title=title,
                                company=company,
                                location=f"Remote ({location})" if location else "Remote",
                                description=desc,
                                apply_url=apply_url,
                                source="Remotive",
                                posted_at=str(posted_at) if posted_at else None,
                            ))
            except Exception as e:
                print(f"[Fetcher] Remotive API error: {e}")
    print(f"[Fetcher] Remotive retrieved {len(jobs)} eligible remote jobs.")
    return jobs

def fetch_remoteok_jobs() -> List[JobPosting]:
    """Fetch roles from Remote OK API using custom User-Agent."""
    jobs: List[JobPosting] = []
    url = "https://remoteok.com/api"
    headers = {
        "User-Agent": "JobScout-AI/1.0 (contact: viswanathballa1420@gmail.com)"
    }
    try:
        with httpx.Client(timeout=12.0) as client:
            resp = client.get(url, headers=headers)
            if resp.status_code == 200:
                data = resp.json()
                for item in data:
                    if not isinstance(item, dict) or not item.get("id") or not item.get("position"):
                        continue  # Skip legal header or non-job metadata

                    loc = item.get("location", "")
                    tags = [t.lower() for t in item.get("tags", [])]
                    is_eligible = (
                        not loc
                        or any(k in loc.lower() for k in ["india", "worldwide", "anywhere", "apac", "remote"])
                        or any(k in tags for k in ["python", "ai", "machine learning", "data", "backend"])
                    )
                    if not is_eligible:
                        continue

                    title = clean_html(item.get("position", ""))
                    company = clean_html(item.get("company", "Unknown"))
                    desc = clean_html(item.get("description", ""))
                    apply_url = item.get("url", "") or item.get("apply_url", "")
                    posted_at = item.get("date", "")

                    if title and apply_url:
                        jobs.append(JobPosting(
                            title=title,
                            company=company,
                            location=f"Remote ({loc})" if loc else "Remote",
                            description=desc,
                            apply_url=apply_url,
                            source="Remote OK",
                            posted_at=str(posted_at) if posted_at else None,
                        ))
                print(f"[Fetcher] Remote OK retrieved {len(jobs)} eligible jobs.")
            else:
                print(f"[Fetcher] Remote OK returned status {resp.status_code}")
    except Exception as e:
        print(f"[Fetcher] Remote OK API error: {e}")

    return jobs

# ==============================================================================
# SOURCE 4: Direct ATS Feed Support (Greenhouse & Lever)
# ==============================================================================
def fetch_greenhouse_jobs(slugs: List[str] = GREENHOUSE_COMPANY_SLUGS) -> List[JobPosting]:
    """Directly fetch job postings from Greenhouse public boards for tracked tech companies."""
    jobs: List[JobPosting] = []
    with httpx.Client(timeout=10.0) as client:
        for slug in slugs:
            if not slug:
                continue
            url = f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true"
            try:
                resp = client.get(url)
                if resp.status_code == 200:
                    data = resp.json()
                    company_name = slug.replace("-", " ").title()
                    for item in data.get("jobs", []):
                        title = clean_html(item.get("title", ""))
                        loc_obj = item.get("location", {})
                        location = clean_html(loc_obj.get("name", "India")) if isinstance(loc_obj, dict) else "India"
                        apply_url = item.get("absolute_url", "")
                        desc = clean_html(item.get("content", ""))
                        posted_at = item.get("updated_at", "")

                        if title and apply_url:
                            jobs.append(JobPosting(
                                title=title,
                                company=company_name,
                                location=location,
                                description=desc,
                                apply_url=apply_url,
                                source=f"Greenhouse ({company_name})",
                                posted_at=str(posted_at) if posted_at else None,
                            ))
                else:
                    # Non-fatal if board slug does not exist
                    pass
            except Exception as e:
                print(f"[Fetcher] Greenhouse error for slug '{slug}': {e}")

    print(f"[Fetcher] Greenhouse ATS retrieved {len(jobs)} postings across {len(slugs)} companies.")
    return jobs

def fetch_lever_jobs(slugs: List[str] = LEVER_COMPANY_SLUGS) -> List[JobPosting]:
    """Directly fetch job postings from Lever public job feeds for tracked tech companies."""
    jobs: List[JobPosting] = []
    with httpx.Client(timeout=10.0) as client:
        for slug in slugs:
            if not slug:
                continue
            url = f"https://api.lever.co/v0/postings/{slug}?mode=json"
            try:
                resp = client.get(url)
                if resp.status_code == 200:
                    data = resp.json()
                    company_name = slug.replace("-", " ").title()
                    for item in data:
                        if not isinstance(item, dict):
                            continue
                        title = clean_html(item.get("text", ""))
                        categories = item.get("categories", {})
                        location = clean_html(categories.get("location", "India")) if isinstance(categories, dict) else "India"
                        apply_url = item.get("hostedUrl", "")
                        desc = clean_html(item.get("descriptionPlain", "") or item.get("description", ""))
                        posted_at = item.get("createdAt", "")

                        if title and apply_url:
                            jobs.append(JobPosting(
                                title=title,
                                company=company_name,
                                location=location,
                                description=desc,
                                apply_url=apply_url,
                                source=f"Lever ({company_name})",
                                posted_at=str(posted_at) if posted_at else None,
                            ))
            except Exception as e:
                print(f"[Fetcher] Lever error for slug '{slug}': {e}")

    print(f"[Fetcher] Lever ATS retrieved {len(jobs)} postings across {len(slugs)} companies.")
    return jobs

# ==============================================================================
# PIPELINE ORCHESTRATOR
# ==============================================================================
def fetch_and_filter_all_jobs() -> List[JobPosting]:
    """
    Ingest jobs across JSearch, optional SerpApi, Remotive, RemoteOK, and ATS feeds.
    Applies light hard-filtering (target/remote/empty location + no Senior/3+ yrs)
    so Gemini evaluates nuanced fit in scorer.py.
    """
    raw_jobs: List[JobPosting] = []
    source_counts: Dict[str, int] = {}

    print("[Fetcher] Ingesting jobs from JSearch RapidAPI...")
    jsearch_jobs = fetch_jsearch_jobs()
    source_counts["JSearch"] = len(jsearch_jobs)
    raw_jobs.extend(jsearch_jobs)

    if SERPAPI_KEY:
        print("[Fetcher] Ingesting jobs from SerpApi Google Jobs...")
        serpapi_jobs = fetch_serpapi_jobs()
        source_counts["SerpApi"] = len(serpapi_jobs)
        raw_jobs.extend(serpapi_jobs)

    print("[Fetcher] Ingesting jobs from Remotive...")
    remotive_jobs = fetch_remotive_jobs()
    source_counts["Remotive"] = len(remotive_jobs)
    raw_jobs.extend(remotive_jobs)

    print("[Fetcher] Ingesting jobs from Remote OK...")
    remoteok_jobs = fetch_remoteok_jobs()
    source_counts["Remote OK"] = len(remoteok_jobs)
    raw_jobs.extend(remoteok_jobs)

    print("[Fetcher] Ingesting jobs from Greenhouse ATS...")
    gh_jobs = fetch_greenhouse_jobs()
    source_counts["Greenhouse"] = len(gh_jobs)
    raw_jobs.extend(gh_jobs)

    print("[Fetcher] Ingesting jobs from Lever ATS...")
    lever_jobs = fetch_lever_jobs()
    source_counts["Lever"] = len(lever_jobs)
    raw_jobs.extend(lever_jobs)

    print("\n[Fetcher Diagnostic] Per-Source Fetched Counts:")
    for src_name, cnt in source_counts.items():
        print(f"  - {src_name}: {cnt}")
    print(f"  - Total Raw Postings: {len(raw_jobs)}")

    if raw_jobs:
        print("\n[Fetcher Diagnostic] Sample Fetched Postings (up to 5):")
        for idx, sample in enumerate(raw_jobs[:5], start=1):
            print(f"  {idx}. [{sample.source}] {sample.title} @ {sample.company} ({sample.location})")

    # In-memory deduplication and hard filtering
    filtered_jobs: List[JobPosting] = []
    seen_urls = set()
    seen_job_keys = set()
    rejection_reasons: Dict[str, int] = {}

    def record_rejection(reason: str) -> None:
        rejection_reasons[reason] = rejection_reasons.get(reason, 0) + 1

    for job in raw_jobs:
        # Check in-memory duplication using normalized URL and (title, company) keys
        norm_url = normalize_url(job.apply_url)
        job_key = compute_job_key(job.title, job.company)

        is_duplicate = False
        if norm_url and norm_url in seen_urls:
            is_duplicate = True
        elif job_key and job_key != "::" and job_key in seen_job_keys:
            is_duplicate = True

        if is_duplicate:
            record_rejection("Duplicate (in-memory)")
            continue

        if norm_url:
            seen_urls.add(norm_url)
        if job_key and job_key != "::":
            seen_job_keys.add(job_key)

        # 1. Location validation (allows empty, Remote, Worldwide, India, target cities)
        if not is_valid_location(job.location):
            record_rejection("Location outside target cities/India/Remote")
            continue

        # 2. Block obvious non-target functions early (unless tech/data/AI override in title)
        non_target, non_target_reason = is_non_target_role(job.title)
        if non_target:
            record_rejection(non_target_reason)
            continue

        # 3. Hard seniority validation (only rejects Senior/Sr./Lead/Staff/Principal/Architect/Head/Director/VP/Manager or 3+ yrs)
        valid_seniority, reason = is_valid_seniority(job.title, job.description)
        if not valid_seniority:
            record_rejection(reason)
            continue

        # 4. Tag inferred cluster and priority company metadata (never drop if unmatched; let Gemini score nuanced fit)
        _, cluster_name = matches_target_cluster(job.title, job.description)
        job.inferred_cluster = cluster_name or "General / Unclassified"
        job.is_priority = is_priority_company(job.company)
        filtered_jobs.append(job)

    balanced_jobs = interleave_candidates_by_track(filtered_jobs)
    fte_cnt = sum(1 for j in balanced_jobs if not is_internship_role(j.title, j.description, j.employment_type))
    intern_cnt = len(balanced_jobs) - fte_cnt
    priority_cnt = sum(1 for j in balanced_jobs if j.is_priority)

    print("\n[Fetcher Diagnostic] Pre-Filter Rejection Breakdown:")
    if rejection_reasons:
        for reason, cnt in sorted(rejection_reasons.items(), key=lambda x: x[1], reverse=True):
            print(f"  - {reason}: {cnt}")
    else:
        print("  - None (0 postings rejected)")

    print(
        f"\n[Fetcher] Postings passing to Gemini scorer: {len(balanced_jobs)} "
        f"(Fresher/FTE: {fte_cnt} | Internships: {intern_cnt} | Priority: {priority_cnt})"
    )
    return balanced_jobs
