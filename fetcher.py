import re
import html
from typing import List, Dict, Any, Optional, Tuple
import httpx
from config import (
    ADZUNA_APP_ID,
    ADZUNA_APP_KEY,
    ADZUNA_COUNTRY,
    TARGET_CITIES,
    REMOTE_LOCATIONS,
    EXCLUDE_TITLE_KEYWORDS,
    EXCLUDE_EXP_PATTERNS,
    ENTRY_LEVEL_MARKERS,
    ROLE_CLUSTERS,
    SEARCH_QUERIES,
)

def clean_html(raw_html: str) -> str:
    """Strip basic HTML tags and unescape entities."""
    if not raw_html:
        return ""
    clean = re.sub(r"<[^>]+>", " ", raw_html)
    return html.unescape(clean).strip()

def matches_target_cluster(title: str, description: str = "") -> Tuple[bool, Optional[str]]:
    """
    Check if the job matches any of our 4 target role clusters.
    Returns (is_match, cluster_name).
    """
    text_to_check = f"{title.lower()} {description[:500].lower()}"

    for cluster_name, keywords in ROLE_CLUSTERS.items():
        for kw in keywords:
            if kw in text_to_check:
                return True, cluster_name

    # Check for general keywords like 'python', 'fastapi', 'machine learning'
    generic_matches = [
        ("AI / ML / GenAI", ["machine learning", "deep learning", "genai", "llm", "rag", "artificial intelligence"]),
        ("Data Science & Analytics", ["data science", "data analytics", "predictive analytics", "bi analyst"]),
        ("Backend / Python / SWE", ["python", "fastapi", "django", "flask", "backend engineer", "software engineer"]),
        ("Data & Cloud", ["data engineer", "etl", "aws developer", "cloud engineer", "database developer"]),
    ]
    for cluster_name, kws in generic_matches:
        if any(kw in text_to_check for kw in kws):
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
        # Match as distinct word boundary or clear prefix
        pattern = rf"(^|[\s\-_/,\.\(]){re.escape(excl)}([\s\-_/,\.\)]|$)"
        if re.search(pattern, title_lower):
            return False, f"Disallowed seniority in title ('{excl}')"

    # Rule 2: Reject roles explicitly requiring 3+ years experience
    full_text = f"{title_lower} {desc_lower}"
    for exp_pat in EXCLUDE_EXP_PATTERNS:
        match = re.search(exp_pat, full_text)
        if match:
            # Verify it's not preceded by 'up to' or 'within' e.g. '0 to 2 years'
            matched_str = match.group(0)
            return False, f"Disallowed experience requirement detected: '{matched_str}'"

    # Rule 3: Allow if clear entry-level/fresher markers are present
    has_entry_marker = any(marker in title_lower or marker in desc_lower[:600] for marker in ENTRY_LEVEL_MARKERS)
    
    # If no explicit entry marker in title, ensure title matches a target cluster role
    # and description does not indicate advanced seniority
    is_cluster_match, _ = matches_target_cluster(title, description)
    if not is_cluster_match and not has_entry_marker:
        return False, "Does not match target role clusters or entry-level markers"

    return True, "Valid entry-level/fresher role"

def fetch_adzuna_jobs(
    cities: List[str] = TARGET_CITIES,
    queries: List[str] = SEARCH_QUERIES,
    limit_per_query: int = 15,
) -> List[Dict[str, Any]]:
    """
    Fetch jobs from Adzuna India API (country='in') across target cities and role clusters.
    """
    if not ADZUNA_APP_ID or not ADZUNA_APP_KEY:
        print("[Fetcher] ADZUNA_APP_ID or ADZUNA_APP_KEY not provided. Skipping Adzuna live search.")
        return []

    jobs: List[Dict[str, Any]] = []
    base_url = f"https://api.adzuna.com/v1/api/jobs/{ADZUNA_COUNTRY}/search/1"

    # Query combinations of queries and cities
    with httpx.Client(timeout=10.0) as client:
        for city in cities[:3]:  # Top cities first
            for query in queries[:4]:  # Focused query groups
                try:
                    params = {
                        "app_id": ADZUNA_APP_ID,
                        "app_key": ADZUNA_APP_KEY,
                        "what": f"{query} fresher intern junior",
                        "where": city,
                        "results_per_page": min(limit_per_query, 20),
                        "content-type": "application/json",
                    }
                    resp = client.get(base_url, params=params)
                    if resp.status_code == 200:
                        data = resp.json()
                        results = data.get("results", [])
                        for item in results:
                            title = clean_html(item.get("title", ""))
                            desc = clean_html(item.get("description", ""))
                            company_data = item.get("company", {})
                            company = company_data.get("display_name", "Unknown") if isinstance(company_data, dict) else "Unknown"
                            loc_data = item.get("location", {})
                            loc_name = loc_data.get("display_name", city) if isinstance(loc_data, dict) else city
                            url = item.get("redirect_url", "")

                            jobs.append({
                                "title": title,
                                "company": company,
                                "location": loc_name,
                                "url": url,
                                "description": desc,
                                "source": "Adzuna India",
                                "salary": item.get("salary_is_predicted", "N/A"),
                                "created": item.get("created", ""),
                            })
                    else:
                        print(f"[Fetcher] Adzuna request returned status {resp.status_code} for {query} in {city}")
                except Exception as e:
                    print(f"[Fetcher] Error querying Adzuna for {query} in {city}: {e}")

    return jobs

def fetch_remotive_jobs() -> List[Dict[str, Any]]:
    """Fetch software & data jobs from Remotive API and filter for remote/India."""
    jobs: List[Dict[str, Any]] = []
    endpoints = [
        "https://remotive.com/api/remote-jobs?category=software-dev&limit=40",
        "https://remotive.com/api/remote-jobs?category=data&limit=30",
    ]
    with httpx.Client(timeout=10.0) as client:
        for url in endpoints:
            try:
                resp = client.get(url)
                if resp.status_code == 200:
                    data = resp.json()
                    for item in data.get("jobs", []):
                        location = item.get("candidate_required_location", "")
                        # Check if applicable to India or worldwide remote
                        if not any(k in location.lower() for k in ["india", "worldwide", "anywhere", "apac"]):
                            continue

                        title = clean_html(item.get("title", ""))
                        desc = clean_html(item.get("description", ""))
                        company = item.get("company_name", "Unknown")
                        job_url = item.get("url", "")

                        jobs.append({
                            "title": title,
                            "company": company,
                            "location": f"Remote ({location})" if location else "Remote",
                            "url": job_url,
                            "description": desc,
                            "source": "Remotive",
                            "salary": item.get("salary", "N/A"),
                            "created": item.get("publication_date", ""),
                        })
            except Exception as e:
                print(f"[Fetcher] Remotive API error: {e}")
    return jobs

def fetch_jobicy_jobs() -> List[Dict[str, Any]]:
    """Fetch jobs from Jobicy API for India/Remote."""
    jobs: List[Dict[str, Any]] = []
    url = "https://jobicy.com/api/v2/remote-jobs?count=40&geo=india"
    try:
        with httpx.Client(timeout=10.0) as client:
            resp = client.get(url)
            if resp.status_code == 200:
                data = resp.json()
                for item in data.get("jobs", []):
                    title = clean_html(item.get("jobTitle", ""))
                    desc = clean_html(item.get("jobDescription", ""))
                    company = item.get("companyName", "Unknown")
                    job_url = item.get("url", "")
                    location = item.get("jobGeo", "India (Remote)")

                    jobs.append({
                        "title": title,
                        "company": company,
                        "location": location,
                        "url": job_url,
                        "description": desc,
                        "source": "Jobicy",
                        "salary": item.get("annualSalaryMin", "N/A"),
                        "created": item.get("pubDate", ""),
                    })
    except Exception as e:
        print(f"[Fetcher] Jobicy API error: {e}")
    return jobs

def fetch_himalayas_jobs() -> List[Dict[str, Any]]:
    """Fetch jobs from Himalayas API."""
    jobs: List[Dict[str, Any]] = []
    url = "https://himalayas.app/jobs/api?limit=40"
    try:
        with httpx.Client(timeout=10.0) as client:
            resp = client.get(url)
            if resp.status_code == 200:
                data = resp.json()
                for item in data.get("jobs", []):
                    location_restrictions = [loc.lower() for loc in item.get("locationRestrictions", [])]
                    # Filter for India or worldwide remote
                    is_india_eligible = any("india" in r or "worldwide" in r or "anywhere" in r for r in location_restrictions) or not location_restrictions
                    if not is_india_eligible:
                        continue

                    title = clean_html(item.get("title", ""))
                    desc = clean_html(item.get("description", ""))
                    company = item.get("companyName", "Unknown")
                    slug = item.get("slug", "")
                    job_url = f"https://himalayas.app/jobs/{slug}" if slug else item.get("applicationUrl", "")

                    jobs.append({
                        "title": title,
                        "company": company,
                        "location": "Remote (India/Worldwide)",
                        "url": job_url,
                        "description": desc,
                        "source": "Himalayas",
                        "salary": item.get("salary", "N/A"),
                        "created": item.get("pubDate", ""),
                    })
    except Exception as e:
        print(f"[Fetcher] Himalayas API error: {e}")
    return jobs

def fetch_and_filter_all_jobs() -> List[Dict[str, Any]]:
    """
    Fetch all jobs across Adzuna and free job feeds, then apply:
    1. Seniority filtering (exclude 3+ yrs, Sr/Lead/Manager).
    2. Target clusters matching (AI/ML, Data Science, Python/SWE, Data & Cloud).
    3. Location verification (5 Target Cities or Remote/India).
    """
    raw_jobs: List[Dict[str, Any]] = []

    print("[Fetcher] Fetching jobs from Adzuna India...")
    raw_jobs.extend(fetch_adzuna_jobs())

    print("[Fetcher] Fetching jobs from Remotive...")
    raw_jobs.extend(fetch_remotive_jobs())

    print("[Fetcher] Fetching jobs from Jobicy...")
    raw_jobs.extend(fetch_jobicy_jobs())

    print("[Fetcher] Fetching jobs from Himalayas...")
    raw_jobs.extend(fetch_himalayas_jobs())

    print(f"[Fetcher] Total raw jobs gathered: {len(raw_jobs)}")

    filtered_jobs: List[Dict[str, Any]] = []
    for job in raw_jobs:
        title = job.get("title", "")
        desc = job.get("description", "")
        loc = job.get("location", "")

        # 1. Location Check
        if not is_valid_location(loc):
            continue

        # 2. Seniority Check
        valid_seniority, _ = is_valid_seniority(title, desc)
        if not valid_seniority:
            continue

        # 3. Target Role Cluster Check
        is_cluster, cluster_name = matches_target_cluster(title, desc)
        if not is_cluster:
            continue

        job["inferred_cluster"] = cluster_name
        filtered_jobs.append(job)

    print(f"[Fetcher] Jobs after seniority, cluster & location filtering: {len(filtered_jobs)}")
    return filtered_jobs
