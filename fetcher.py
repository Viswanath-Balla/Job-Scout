import re
import html
from typing import List, Dict, Any, Optional, Tuple
import httpx
from pydantic import BaseModel, Field

from config import (
    RAPIDAPI_KEY,
    JSEARCH_DATE_POSTED,
    JSEARCH_QUERIES,
    SERPAPI_KEY,
    GREENHOUSE_COMPANY_SLUGS,
    LEVER_COMPANY_SLUGS,
    TARGET_CITIES,
    REMOTE_LOCATIONS,
    EXCLUDE_TITLE_KEYWORDS,
    EXCLUDE_EXP_PATTERNS,
    ENTRY_LEVEL_MARKERS,
    ROLE_CLUSTERS,
)

class JobPosting(BaseModel):
    """Unified Pydantic model for normalized job postings across all sources."""
    title: str = Field(..., description="Job role title")
    company: str = Field(..., description="Company or hiring organization")
    location: str = Field(..., description="Job location or Remote indicator")
    description: str = Field(..., description="Cleaned job description text")
    apply_url: str = Field(..., description="Direct link or application URL")
    source: str = Field(..., description="Data origin (e.g. JSearch, RemoteOK, Greenhouse, Lever)")
    posted_at: Optional[str] = Field(None, description="Timestamp or date string of job posting")
    inferred_cluster: Optional[str] = Field(None, description="Matched role cluster")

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
    Validate if location is within target Indian tech hubs or India-friendly remote.
    Target Cities: Hyderabad, Bengaluru/Bangalore, Mumbai, Pune, Chennai.
    """
    if not location_str:
        return False
    loc = location_str.lower()

    # Check target cities
    for city in TARGET_CITIES:
        if city in loc:
            return True

    # Check remote keywords
    for remote_kw in REMOTE_LOCATIONS:
        if remote_kw in loc:
            return True

    return False

def is_valid_seniority(title: str, description: str = "") -> Tuple[bool, str]:
    """
    Strict seniority filter:
    1. Reject any Senior/Lead/Manager/Architect/Staff/Principal/Director/VP titles.
    2. Reject any mention requiring 3+ years experience.
    3. Accept Entry-level, Fresher, GET, Associate (0-2 yrs), Internships.
    """
    title_lower = title.lower()
    desc_lower = description.lower()

    # Rule 1: Reject excluded title keywords
    for excl in EXCLUDE_TITLE_KEYWORDS:
        pattern = rf"(^|[\s\-_/,\.\(]){re.escape(excl)}([\s\-_/,\.\)]|$)"
        if re.search(pattern, title_lower):
            return False, f"Disallowed seniority in title ('{excl}')"

    # Rule 2: Reject roles explicitly requiring 3+ years experience
    full_text = f"{title_lower} {desc_lower}"
    for exp_pat in EXCLUDE_EXP_PATTERNS:
        match = re.search(exp_pat, full_text)
        if match:
            matched_str = match.group(0)
            return False, f"Disallowed experience requirement detected: '{matched_str}'"

    # Rule 3: Allow if clear entry-level/fresher markers are present
    has_entry_marker = any(marker in title_lower or marker in desc_lower[:600] for marker in ENTRY_LEVEL_MARKERS)

    is_cluster_match, _ = matches_target_cluster(title, description)
    if not is_cluster_match and not has_entry_marker:
        return False, "Does not match target role clusters or entry-level markers"

    return True, "Valid entry-level/fresher role"

# ==============================================================================
# SOURCE 1: JSearch API (RapidAPI)
# ==============================================================================
def fetch_jsearch_jobs(
    queries: List[str] = JSEARCH_QUERIES,
    date_posted: str = JSEARCH_DATE_POSTED,
) -> List[JobPosting]:
    """
    Query the JSearch RapidAPI endpoint across the 4 clusters in India.
    Free tier: 200 requests/month. 4-5 daily queries keep usage under 150/month.
    """
    if not RAPIDAPI_KEY:
        print("[Fetcher] RAPIDAPI_KEY not found in environment. Skipping JSearch live query.")
        return []

    jobs: List[JobPosting] = []
    url = "https://jsearch.p.rapidapi.com/search"
    headers = {
        "x-rapidapi-key": RAPIDAPI_KEY,
        "x-rapidapi-host": "jsearch.p.rapidapi.com",
    }

    with httpx.Client(timeout=12.0) as client:
        for query in queries:
            try:
                params = {
                    "query": query,
                    "country": "in",
                    "date_posted": date_posted,
                    "employment_types": "FULLTIME,INTERN",
                    "num_pages": "1",
                }
                resp = client.get(url, headers=headers, params=params)
                if resp.status_code == 200:
                    data = resp.json()
                    results = data.get("data", [])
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

                        if title and apply_url:
                            jobs.append(JobPosting(
                                title=title,
                                company=company,
                                location=location,
                                description=desc,
                                apply_url=apply_url,
                                source="JSearch",
                                posted_at=str(posted_at) if posted_at else None,
                            ))
                else:
                    print(f"[Fetcher] JSearch API returned status {resp.status_code} for query: {query[:40]}...")
            except Exception as e:
                print(f"[Fetcher] JSearch error for query '{query[:30]}...': {e}")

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
    Strictly filters by:
    1. Location (Hyderabad, Bengaluru, Mumbai, Pune, Chennai or India-friendly Remote).
    2. Seniority (0-2 yrs, freshers, GET, internships; rejects 3+ yrs & Sr/Lead/Manager).
    3. Target role cluster (AI/ML/GenAI, Data Science, Python/SWE, Data & Cloud).
    """
    raw_jobs: List[JobPosting] = []

    print("[Fetcher] Ingesting jobs from JSearch RapidAPI...")
    raw_jobs.extend(fetch_jsearch_jobs())

    if SERPAPI_KEY:
        print("[Fetcher] Ingesting jobs from SerpApi Google Jobs...")
        raw_jobs.extend(fetch_serpapi_jobs())

    print("[Fetcher] Ingesting jobs from Remotive...")
    raw_jobs.extend(fetch_remotive_jobs())

    print("[Fetcher] Ingesting jobs from Remote OK...")
    raw_jobs.extend(fetch_remoteok_jobs())

    print("[Fetcher] Ingesting jobs from Greenhouse ATS...")
    raw_jobs.extend(fetch_greenhouse_jobs())

    print("[Fetcher] Ingesting jobs from Lever ATS...")
    raw_jobs.extend(fetch_lever_jobs())

    print(f"[Fetcher] Total raw postings collected: {len(raw_jobs)}")

    # In-memory deduplication and filtering
    filtered_jobs: List[JobPosting] = []
    seen_keys = set()

    for job in raw_jobs:
        # Check in-memory duplication
        key = f"{job.title.lower()}::{job.company.lower()}"
        if job.apply_url in seen_keys or key in seen_keys:
            continue
        seen_keys.add(job.apply_url)
        seen_keys.add(key)

        # 1. Location validation
        if not is_valid_location(job.location):
            continue

        # 2. Seniority validation
        valid_seniority, _ = is_valid_seniority(job.title, job.description)
        if not valid_seniority:
            continue

        # 3. Target cluster validation
        is_cluster, cluster_name = matches_target_cluster(job.title, job.description)
        if not is_cluster:
            continue

        job.inferred_cluster = cluster_name
        filtered_jobs.append(job)

    print(f"[Fetcher] Postings after seniority, cluster & location filtering: {len(filtered_jobs)}")
    return filtered_jobs
