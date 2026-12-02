import os
import re
import sys
import smtplib
from datetime import datetime
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path
from typing import List, Dict, Any, Tuple, Optional

from jinja2 import Template

from config import (
    EMAIL_ENABLED,
    SENDER_EMAIL,
    GMAIL_APP_PASSWORD,
    RECIPIENT_EMAIL,
    SMTP_HOST,
    SMTP_PORT,
    DB_PATH,
    GEMINI_MODEL,
)
from fetcher import is_priority_company

# Standard Section & Category Ordering
PRIORITY_SECTION = "Priority Companies (Internships & FTE)"
INTERNSHIPS_SECTION = "Internships (Excluding Priority Companies)"
FTE_SECTION = "Full-Time (FTE) (Excluding Priority Companies)"

TRACK_ORDER = [
    PRIORITY_SECTION,
    INTERNSHIPS_SECTION,
    FTE_SECTION,
]

CATEGORY_ORDER = [
    "AI / GenAI / ML",
    "Data Science & Analytics",
    "Python / Backend / SWE",
    "Data / Cloud",
]

HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>JobScout-AI Daily Digest</title>
<style>
  body {
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
    line-height: 1.5;
    background-color: #f4f6f9;
    color: #1f2937;
    margin: 0;
    padding: 20px;
  }
  .container {
    max-width: 960px;
    margin: 0 auto;
    background-color: #ffffff;
    border-radius: 12px;
    overflow: hidden;
    box-shadow: 0 4px 12px rgba(0, 0, 0, 0.08);
  }
  .header {
    background: linear-gradient(135deg, #1e293b 0%, #0f172a 100%);
    color: #ffffff;
    padding: 32px 36px;
    border-bottom: 3px solid #3b82f6;
  }
  .header h1 {
    margin: 0 0 8px 0;
    font-size: 26px;
    font-weight: 700;
    letter-spacing: -0.5px;
  }
  .header p {
    margin: 0;
    font-size: 14px;
    color: #94a3b8;
  }
  .meta-badges {
    margin-top: 16px;
    display: flex;
    flex-wrap: wrap;
    gap: 10px;
  }
  .meta-badge {
    display: inline-block;
    padding: 4px 12px;
    background: rgba(255, 255, 255, 0.12);
    border-radius: 20px;
    font-size: 12px;
    font-weight: 500;
    color: #e2e8f0;
  }
  .content {
    padding: 30px 36px;
  }
  .track-section {
    margin-bottom: 42px;
  }
  .track-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 12px 16px;
    border-radius: 8px;
    margin-bottom: 20px;
    font-size: 20px;
    font-weight: 800;
    letter-spacing: -0.3px;
  }
  .track-header-priority {
    background: #fef3c7;
    color: #92400e;
    border-left: 5px solid #f59e0b;
  }
  .track-header-internships {
    background: #eff6ff;
    color: #1e3a8a;
    border-left: 5px solid #2563eb;
  }
  .track-header-fte {
    background: #ecfdf5;
    color: #064e3b;
    border-left: 5px solid #10b981;
  }
  .track-count {
    font-size: 13px;
    font-weight: 700;
    padding: 4px 12px;
    border-radius: 999px;
    background: rgba(255, 255, 255, 0.85);
    color: #0f172a;
    margin-left: 10px;
  }
  .category-section {
    margin-bottom: 28px;
  }
  .category-title {
    font-size: 16px;
    font-weight: 700;
    color: #0f172a;
    padding-bottom: 6px;
    border-bottom: 2px solid #e2e8f0;
    margin-bottom: 14px;
    display: flex;
    align-items: center;
  }
  .category-count {
    font-size: 12px;
    background: #e0e7ff;
    color: #4338ca;
    padding: 2px 8px;
    border-radius: 12px;
    margin-left: 8px;
    font-weight: 600;
  }
  table.jobs-table {
    width: 100%;
    border-collapse: separate;
    border-spacing: 0;
    margin-bottom: 20px;
    font-size: 13px;
    border: 1px solid #e2e8f0;
    border-radius: 8px;
    overflow: hidden;
  }
  table.jobs-table th {
    background-color: #f8fafc;
    color: #475569;
    font-weight: 600;
    text-transform: uppercase;
    font-size: 11px;
    letter-spacing: 0.5px;
    padding: 12px 14px;
    text-align: left;
    border-bottom: 1px solid #e2e8f0;
  }
  table.jobs-table td {
    padding: 14px;
    border-bottom: 1px solid #f1f5f9;
    vertical-align: middle;
  }
  table.jobs-table tr:last-child td {
    border-bottom: none;
  }
  table.jobs-table tr:hover {
    background-color: #f8fafc;
  }
  .score-badge {
    display: inline-block;
    padding: 4px 10px;
    border-radius: 6px;
    font-weight: 700;
    font-size: 12px;
    text-align: center;
  }
  .score-10 { background: #dcfce7; color: #15803d; border: 1px solid #86efac; }
  .score-9  { background: #ecfdf5; color: #047857; border: 1px solid #a7f3d0; }
  .score-8  { background: #e0f2fe; color: #0369a1; border: 1px solid #7dd3fc; }
  .score-7  { background: #f0fdf4; color: #166534; border: 1px solid #bbf7d0; }
  .job-title {
    font-weight: 600;
    color: #0f172a;
    font-size: 14px;
    margin-bottom: 2px;
  }
  .company-name {
    font-weight: 500;
    color: #334155;
  }
  .location-tag {
    color: #64748b;
    font-size: 12px;
    white-space: nowrap;
  }
  .exp-tag {
    display: inline-block;
    padding: 3px 8px;
    background: #f1f5f9;
    color: #475569;
    border-radius: 4px;
    font-size: 11px;
    font-weight: 500;
    white-space: nowrap;
  }
  .match-reason {
    color: #475569;
    font-size: 12px;
    line-height: 1.4;
    max-width: 260px;
  }
  .apply-btn {
    display: inline-block;
    background: #2563eb;
    color: #ffffff !important;
    text-decoration: none;
    font-weight: 600;
    font-size: 12px;
    padding: 8px 14px;
    border-radius: 6px;
    text-align: center;
    white-space: nowrap;
    transition: background-color 0.15s ease;
  }
  .apply-btn:hover {
    background: #1d4ed8;
  }
  .footer {
    background: #f8fafc;
    padding: 24px 36px;
    border-top: 1px solid #e2e8f0;
    text-align: center;
    color: #64748b;
    font-size: 12px;
  }
  .footer a {
    color: #3b82f6;
    text-decoration: none;
  }
  .empty-notice {
    padding: 20px;
    background: #f8fafc;
    border: 1px dashed #cbd5e1;
    border-radius: 8px;
    color: #64748b;
    text-align: center;
    font-size: 13px;
  }
</style>
</head>
<body>
<div class="container">
  <div class="header">
    <h1>JobScout-AI Daily Digest</h1>
    <p>Targeted job discovery & resume-match report for <strong>{{ recipient_email }}</strong></p>
    <div class="meta-badges">
      <span class="meta-badge">📅 {{ date_str }}</span>
      <span class="meta-badge">🎯 {{ total_jobs }} High-Match Roles (Score ≥ {{ min_score }})</span>
      <span class="meta-badge">⭐ {{ track_counts.get(priority_section, 0) }} Priority</span>
      <span class="meta-badge">🎓 {{ track_counts.get(internships_section, 0) }} Internships</span>
      <span class="meta-badge">💼 {{ track_counts.get(fte_section, 0) }} Full-Time (FTE)</span>
      <span class="meta-badge">📍 Hyderabad | Bengaluru | Mumbai | Pune | Chennai | Remote</span>
    </div>
  </div>

  <div class="content">
      {% for track in tracks %}
        {% set track_map = grouped_jobs.get(track, {}) %}
        {% set track_total = track_counts.get(track, 0) %}
        <div class="track-section">
          <div class="track-header {% if track == priority_section %}track-header-priority{% elif track == internships_section %}track-header-internships{% else %}track-header-fte{% endif %}">
            <span>{% if track == priority_section %}⭐{% elif track == internships_section %}🎓{% else %}💼{% endif %} {{ track }}</span>
            <span class="track-count">{{ track_total }} {{ 'role' if track_total == 1 else 'roles' }}</span>
          </div>

          {% if track_total == 0 %}
            <div class="empty-notice">
              {% if track == fte_section and fte_evaluated_count is not none %}
                No positions available (0 of {{ fte_evaluated_count }} evaluated FTE candidates met score &ge; {{ min_score }}).
              {% else %}
                No positions available
              {% endif %}
            </div>
          {% else %}
            {% for category in categories %}
              {% set jobs = track_map.get(category, []) %}
              {% if jobs %}
                <div class="category-section">
                  <div class="category-title">
                    {{ category }}
                    <span class="category-count">{{ jobs|length }}</span>
                  </div>
                  <table class="jobs-table">
                    <thead>
                      <tr>
                        <th style="width: 10%;">Score</th>
                        <th style="width: 25%;">Role Title</th>
                        <th style="width: 15%;">Company</th>
                        <th style="width: 15%;">Location</th>
                        <th style="width: 10%;">Exp / Type</th>
                        <th style="width: 15%;">Why It Matches</th>
                        <th style="width: 10%; text-align: center;">Apply</th>
                      </tr>
                    </thead>
                    <tbody>
                      {% for job in jobs %}
                        <tr>
                          <td>
                            <span class="score-badge score-{{ job.score }}">
                              {{ job.score }}/10
                            </span>
                          </td>
                          <td>
                            <div class="job-title">{{ job.title or 'Untitled Role' }}</div>
                          </td>
                          <td>
                            <span class="company-name">{{ job.company or 'Unknown' }}</span>
                          </td>
                          <td>
                            <span class="location-tag">📍 {{ job.location or 'India / Remote' }}</span>
                          </td>
                          <td>
                            <span class="exp-tag">{{ job.experience_required or 'Entry-Level' }}</span>
                          </td>
                          <td>
                            <div class="match-reason">{{ job.match_reason or '' }}</div>
                          </td>
                          <td style="text-align: center;">
                            {% if job.url and (job.url.startswith('http://') or job.url.startswith('https://')) %}
                              <a href="{{ job.url }}" target="_blank" class="apply-btn">Apply &rarr;</a>
                            {% else %}
                              <span class="exp-tag">{{ job.url or 'N/A' }}</span>
                            {% endif %}
                          </td>
                        </tr>
                      {% endfor %}
                    </tbody>
                  </table>
                </div>
              {% endif %}
            {% endfor %}
          {% endif %}
        </div>
      {% endfor %}
  </div>

  <div class="footer">
    <p>Automated digest generated by <strong>JobScout-AI</strong> with Google Gemini AI (<code>{{ gemini_model }}</code>) & PyMuPDF.</p>
    <p>Filtered for Entry-Level / Fresher / Trainee / Internship opportunities across Indian Tech Hubs & India-Friendly Remote roles.</p>
  </div>
</div>
</body>
</html>
"""

def map_to_standard_category(raw_category: Optional[str]) -> str:
    """Normalize raw cluster labels to the 4 canonical groups."""
    if not raw_category:
        return "Python / Backend / SWE"
    cat = raw_category.lower()
    if any(k in cat for k in ["ai", "genai", "ml", "machine learning", "deep learning", "llm", "rag"]):
        return "AI / GenAI / ML"
    elif any(k in cat for k in ["data science", "predictive", "decision science", "analyst", "analytics", "bi "]):
        return "Data Science & Analytics"
    elif any(k in cat for k in ["data", "cloud", "etl", "aws", "database"]):
        return "Data / Cloud"
    elif any(k in cat for k in ["backend", "python", "swe", "software", "sde", "trainee", "get"]):
        return "Python / Backend / SWE"
    return "Python / Backend / SWE"

def classify_employment_type(job: Dict[str, Any]) -> str:
    """
    Classify a job into 'Internships' or 'Full-Time (FTE)' based on
    title, employment_type, and experience_required.
    Explicit FULLTIME employment_type overrides incidental internship mentions.
    """
    title = str(job.get("title") or "").lower()
    if re.search(r"\b(?:intern|internship|interns)\b", title):
        return "Internships"

    employment_type = str(job.get("employment_type") or "").strip().lower()
    if employment_type in {"fulltime", "full_time", "full-time", "full time"}:
        return "Full-Time (FTE)"
    if re.search(r"\b(?:intern|internship|interns)\b", employment_type):
        return "Internships"

    exp_req = str(job.get("experience_required") or "").lower()
    if re.search(r"\b(?:intern|internship|interns)\b", exp_req):
        return "Internships"

    return "Full-Time (FTE)"


def _is_job_priority(job: Dict[str, Any]) -> bool:
    """Return True if the job belongs to a configured priority company."""
    if job.get("is_priority"):
        return True
    return is_priority_company(job.get("company"))


def group_and_sort_jobs(
    jobs: List[Dict[str, Any]],
    min_score: int = 7,
) -> Dict[str, Dict[str, List[Dict[str, Any]]]]:
    """
    Filter jobs with score >= min_score and partition them into three mutually
    exclusive sections:
      1. Priority Companies (Internships & FTE)
      2. Internships (Excluding Priority Companies)
      3. Full-Time (FTE) (Excluding Priority Companies)
    Within each section, jobs are grouped by canonical role category and sorted
    by score descending.
    """
    grouped: Dict[str, Dict[str, List[Dict[str, Any]]]] = {
        track: {cat: [] for cat in CATEGORY_ORDER}
        for track in TRACK_ORDER
    }

    for job in jobs:
        try:
            score = int(job.get("score", 0))
        except (TypeError, ValueError):
            score = 0
        if score < min_score:
            continue

        if _is_job_priority(job):
            section = PRIORITY_SECTION
        elif classify_employment_type(job) == "Internships":
            section = INTERNSHIPS_SECTION
        else:
            section = FTE_SECTION

        raw_cat = job.get("role_category") or job.get("category") or ""
        standard_cat = map_to_standard_category(raw_cat)

        if section not in grouped:
            grouped[section] = {cat: [] for cat in CATEGORY_ORDER}
        if standard_cat not in grouped[section]:
            grouped[section][standard_cat] = []

        grouped[section][standard_cat].append(job)

    # Sort each (section, category) group by score descending, then title/company
    for section in grouped:
        for cat in grouped[section]:
            grouped[section][cat].sort(
                key=lambda j: (
                    -int(j.get("score", 0) or 0),
                    str(j.get("title") or "").lower(),
                    str(j.get("company") or "").lower(),
                )
            )

    return grouped


def count_grouped_jobs(
    grouped_jobs: Dict[str, Dict[str, List[Dict[str, Any]]]],
) -> Tuple[int, Dict[str, int]]:
    """Compute total qualifying jobs and per-section counts."""
    track_counts: Dict[str, int] = {}
    total_jobs = 0
    for track in TRACK_ORDER:
        cat_map = grouped_jobs.get(track, {})
        cnt = sum(len(jobs) for jobs in cat_map.values())
        track_counts[track] = cnt
        total_jobs += cnt
    return total_jobs, track_counts


def render_email_html(
    grouped_jobs: Dict[str, Dict[str, List[Dict[str, Any]]]],
    recipient_email: str = RECIPIENT_EMAIL,
    gemini_model: str = GEMINI_MODEL,
    min_score: int = 7,
    fte_evaluated_count: Optional[int] = None,
) -> str:
    """Render full HTML email string using Jinja2 with three mutually exclusive sections."""
    total_jobs, track_counts = count_grouped_jobs(grouped_jobs)
    date_str = datetime.now().strftime("%B %d, %Y")

    template = Template(HTML_TEMPLATE, autoescape=True)
    rendered = template.render(
        grouped_jobs=grouped_jobs,
        tracks=TRACK_ORDER,
        priority_section=PRIORITY_SECTION,
        internships_section=INTERNSHIPS_SECTION,
        fte_section=FTE_SECTION,
        categories=CATEGORY_ORDER,
        track_counts=track_counts,
        total_jobs=total_jobs,
        recipient_email=recipient_email,
        date_str=date_str,
        gemini_model=gemini_model,
        min_score=min_score,
        fte_evaluated_count=fte_evaluated_count,
    )
    return rendered


def render_plaintext_digest(
    grouped_jobs: Dict[str, Dict[str, List[Dict[str, Any]]]],
    recipient_email: str = RECIPIENT_EMAIL,
    min_score: int = 7,
    fte_evaluated_count: Optional[int] = None,
) -> str:
    """Plain-text alternative displaying all three sections in order."""
    total_jobs, track_counts = count_grouped_jobs(grouped_jobs)
    lines = [
        "=" * 70,
        f" JobScout-AI Daily Digest - {datetime.now().strftime('%B %d, %Y')}",
        f" Recipient: {recipient_email}",
        (
            f" Total: {total_jobs} roles "
            f"(Priority: {track_counts.get(PRIORITY_SECTION, 0)} | "
            f"Internships: {track_counts.get(INTERNSHIPS_SECTION, 0)} | "
            f"Full-Time (FTE): {track_counts.get(FTE_SECTION, 0)})"
        ),
        "=" * 70,
        "",
    ]

    for track in TRACK_ORDER:
        track_total = track_counts.get(track, 0)
        lines.append(f"\n==================== {track.upper()} ({track_total} roles) ====================")
        if track_total == 0:
            if track == FTE_SECTION and fte_evaluated_count is not None:
                lines.append(
                    f"No positions available (0 of {fte_evaluated_count} evaluated FTE candidates met score >= {min_score}).\n"
                )
            else:
                lines.append("No positions available\n")
            continue

        cat_map = grouped_jobs.get(track, {})
        for category in CATEGORY_ORDER:
            jobs = cat_map.get(category, [])
            if not jobs:
                continue
            lines.append(f"\n--- {category.upper()} ({len(jobs)} jobs) ---")
            for job in jobs:
                lines.append(f"[{job.get('score')}/10] {job.get('title') or 'Untitled Role'} - {job.get('company') or 'Unknown'}")
                lines.append(f"  Location: {job.get('location') or 'India / Remote'} | Exp: {job.get('experience_required') or 'Entry-Level'}")
                lines.append(f"  Why it matches: {job.get('match_reason') or ''}")
                lines.append(f"  Apply: {job.get('url') or 'N/A'}\n")

    return "\n".join(lines)

def verify_smtp_credentials(
    sender_email: str = SENDER_EMAIL,
    app_password: str = GMAIL_APP_PASSWORD,
    smtp_host: str = SMTP_HOST,
    smtp_port: int = SMTP_PORT,
) -> Tuple[bool, str]:
    """
    Verify Gmail SMTP server connectivity and authentication.
    """
    if not sender_email or not app_password:
        return (
            False,
            "SENDER_EMAIL or GMAIL_APP_PASSWORD is not set in .env. "
            "Please configure a 16-character Google App Password.",
        )

    try:
        print(f"[SMTP Test] Connecting to {smtp_host}:{smtp_port}...")
        server = smtplib.SMTP(smtp_host, smtp_port, timeout=12)
        server.ehlo()
        print("[SMTP Test] Initiating STARTTLS encryption...")
        server.starttls()
        server.ehlo()

        print(f"[SMTP Test] Authenticating user '{sender_email}'...")
        server.login(sender_email, app_password)
        server.quit()
        return True, f"SMTP Authentication succeeded for {sender_email} on {smtp_host}:{smtp_port}!"

    except smtplib.SMTPAuthenticationError as e:
        return False, f"Authentication Failed (Bad credentials or invalid App Password): {e}"
    except smtplib.SMTPConnectError as e:
        return False, f"Connection Failed to {smtp_host}:{smtp_port}: {e}"
    except Exception as e:
        return False, f"SMTP error: {e}"

def send_digest_email(
    jobs: List[Dict[str, Any]],
    sender_email: str = SENDER_EMAIL,
    app_password: str = GMAIL_APP_PASSWORD,
    recipient_email: str = RECIPIENT_EMAIL,
    smtp_host: str = SMTP_HOST,
    smtp_port: int = SMTP_PORT,
    min_score: int = 7,
    dry_run: bool = False,
    fte_evaluated_count: Optional[int] = None,
    email_enabled: Optional[bool] = None,
) -> bool:
    """
    Build and dispatch the daily job digest email via Gmail SMTP.
    Respects EMAIL_ENABLED kill-switch when dry_run is False.
    """
    is_email_enabled = EMAIL_ENABLED if email_enabled is None else email_enabled
    grouped_jobs = group_and_sort_jobs(jobs, min_score=min_score)
    total_matches, track_counts = count_grouped_jobs(grouped_jobs)

    html_content = render_email_html(
        grouped_jobs,
        recipient_email,
        min_score=min_score,
        fte_evaluated_count=fte_evaluated_count,
    )
    text_content = render_plaintext_digest(
        grouped_jobs,
        recipient_email,
        min_score=min_score,
        fte_evaluated_count=fte_evaluated_count,
    )

    subject = f"🎯 JobScout Daily Digest: {total_matches} New High-Match Roles (Score ≥ {min_score})"

    if dry_run:
        print("\n" + "=" * 70)
        print(" [EMAILER DRY-RUN] Message Preview")
        print("=" * 70)
        print(f"From:    {sender_email or '[NOT CONFIGURED]'}")
        print(f"To:      {recipient_email}")
        print(f"Subject: {subject}")
        print(
            f"Matches: {total_matches} roles "
            f"(Priority: {track_counts.get(PRIORITY_SECTION, 0)} | "
            f"Internships: {track_counts.get(INTERNSHIPS_SECTION, 0)} | "
            f"Full-Time (FTE): {track_counts.get(FTE_SECTION, 0)})"
        )
        print("-" * 70)
        print(text_content[:800] + ("..." if len(text_content) > 800 else ""))
        print("=" * 70)

        # Save HTML preview file for visual verification
        preview_path = Path("digest_preview.html")
        preview_path.write_text(html_content, encoding="utf-8")
        print(f"\n[Preview Saved] Full HTML digest written to: {preview_path.resolve()}")
        return True

    if not is_email_enabled:
        print(
            "[Emailer] Email sending is disabled (EMAIL_ENABLED=false). "
            f"Skipping SMTP dispatch ({total_matches} qualifying role(s))."
        )
        return True

    # Real Send Check
    if not sender_email or not app_password:
        print("[Emailer] Error: Cannot send email. SENDER_EMAIL or GMAIL_APP_PASSWORD not set in .env.")
        return False

    if total_matches == 0:
        print("[Emailer] Notice: No new jobs scored >= 7. Skipping email dispatch.")
        return True

    # Build MIME message
    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = sender_email
    msg["To"] = recipient_email

    msg.attach(MIMEText(text_content, "plain", "utf-8"))
    msg.attach(MIMEText(html_content, "html", "utf-8"))

    try:
        with smtplib.SMTP(smtp_host, smtp_port, timeout=15) as server:
            server.ehlo()
            server.starttls()
            server.ehlo()
            server.login(sender_email, app_password)
            server.sendmail(sender_email, [recipient_email], msg.as_string())
        print(f"[Emailer] Successfully sent digest with {total_matches} jobs to {recipient_email}!")
        return True
    except Exception as e:
        print(f"[Emailer] Failed to deliver email: {e}")
        return False

def get_sample_digest_jobs() -> List[Dict[str, Any]]:
    """Sample jobs covering all 4 clusters for testing email rendering."""
    return [
        {
            "title": "Junior GenAI / Python Engineer",
            "company": "NextGen AI Labs",
            "location": "Bengaluru",
            "role_category": "AI / ML / GenAI",
            "experience_required": "Intern / 0-1 yr",
            "score": 10,
            "match_reason": "Direct match for Python, FastAPI, LangChain, and Gemini API with 2027 grad timeline.",
            "url": "https://example.com/apply/genai-bengaluru",
        },
        {
            "title": "Associate ML Engineer",
            "company": "Cognitive AI Systems",
            "location": "Hyderabad",
            "role_category": "AI / ML / GenAI",
            "experience_required": "Fresher (0-1 yr)",
            "score": 9,
            "match_reason": "Great overlap in Scikit-learn, Python, and RAG architectures for entry-level hiring.",
            "url": "https://example.com/apply/ml-hyd",
        },
        {
            "title": "Associate Data Scientist",
            "company": "FinTech Analytics India",
            "location": "Hyderabad",
            "role_category": "Data Science & Analytics",
            "experience_required": "Fresher / GET",
            "score": 9,
            "match_reason": "Strong focus on SQL, Python data pipelines, and predictive modeling for freshers.",
            "url": "https://example.com/apply/ds-hyd",
        },
        {
            "title": "Data Analyst Trainee",
            "company": "MetroMetrics",
            "location": "Mumbai",
            "role_category": "Data Science & Analytics",
            "experience_required": "0-1 yr / Trainee",
            "score": 8,
            "match_reason": "Focuses on SQL queries, BI dashboards, and Python automation for entry-level analysts.",
            "url": "https://example.com/apply/da-mum",
        },
        {
            "title": "Backend Developer Trainee (Python / FastAPI)",
            "company": "CloudScale Systems",
            "location": "Pune",
            "role_category": "Backend / Python / SWE",
            "experience_required": "GET (0-2 yrs)",
            "score": 9,
            "match_reason": "Excellent match for FastAPI, WebSockets, PostgreSQL, and AWS S3 background.",
            "url": "https://example.com/apply/backend-pune",
        },
        {
            "title": "Associate Software Engineer - Python",
            "company": "Zenith Tech",
            "location": "Chennai",
            "role_category": "Backend / Python / SWE",
            "experience_required": "0-1 yr",
            "score": 8,
            "match_reason": "Solid entry-level SWE role requiring Python backend logic and RESTful microservices.",
            "url": "https://example.com/apply/swe-chennai",
        },
        {
            "title": "Junior Data Engineer",
            "company": "DataStream Solutions",
            "location": "Chennai",
            "role_category": "Data & Cloud",
            "experience_required": "Internship / Fresher",
            "score": 10,
            "match_reason": "Ideal for DuckDB, TiDB/SQL, and Python ETL pipeline development.",
            "url": "https://example.com/apply/de-chennai",
        },
        {
            "title": "Associate Cloud / AWS Developer",
            "company": "SkyHigh Cloud",
            "location": "Remote (India)",
            "role_category": "Data & Cloud",
            "experience_required": "0-2 yrs",
            "score": 8,
            "match_reason": "Emphasizes AWS S3 storage handling, Python automation scripts, and database hooks.",
            "url": "https://example.com/apply/aws-remote",
        },
    ]

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="JobScout-AI Email Digest Dispatcher")
    parser.add_argument("--dry-run", action="store_true", default=True, help="Preview rendered HTML and test SMTP configuration without dispatching")
    parser.add_argument("--send", action="store_true", help="Send actual email to recipient")
    parser.add_argument("--verify-smtp", action="store_true", help="Test live SMTP authentication against Gmail server")
    parser.add_argument("--min-score", type=int, default=7, help="Minimum score threshold for inclusion (default 7)")
    args = parser.parse_args()

    # Load top jobs from DB if available, else use sample test jobs
    import sqlite3
    db_jobs = []
    if DB_PATH.exists():
        try:
            conn = sqlite3.connect(str(DB_PATH))
            conn.row_factory = sqlite3.Row
            cur = conn.cursor()
            cur.execute("""
                SELECT title, company, location, role_category, experience_required,
                       score, match_reason, url
                FROM scored_jobs
                WHERE score >= ?
                ORDER BY score DESC;
            """, (args.min_score,))
            db_jobs = [dict(r) for r in cur.fetchall()]
            conn.close()
        except Exception as e:
            print(f"[DB] Could not read from {DB_PATH}: {e}")

    test_jobs = db_jobs if db_jobs else get_sample_digest_jobs()

    is_dry_run = not args.send

    # 1. Test / Verify SMTP credentials
    print("\n--- Verifying SMTP Configuration ---")
    if not SENDER_EMAIL or not GMAIL_APP_PASSWORD:
        print("[SMTP Auth Status] SENDER_EMAIL or GMAIL_APP_PASSWORD is empty in .env.")
        print("  -> To send actual emails, generate a 16-character App Password at: https://myaccount.google.com/apppasswords")
        print(f"  -> Configured Recipient: {RECIPIENT_EMAIL}")
    else:
        print(f"Found credentials for sender: {SENDER_EMAIL}. Testing SMTP connection...")
        success, msg = verify_smtp_credentials(SENDER_EMAIL, GMAIL_APP_PASSWORD, SMTP_HOST, SMTP_PORT)
        status_label = "[SUCCESS]" if success else "[FAILED]"
        print(f"{status_label} {msg}")

    # 2. Render and output digest
    print("\n--- Rendering Digest Preview ---")
    send_digest_email(
        jobs=test_jobs,
        min_score=args.min_score,
        dry_run=is_dry_run,
    )
