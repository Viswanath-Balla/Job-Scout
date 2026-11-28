import unittest
import tempfile
from pathlib import Path

from config import ROLE_CLUSTERS
from db import init_db, is_job_seen, mark_job_seen, save_scored_job, get_top_scored_jobs
from fetcher import (
    JobPosting,
    is_valid_seniority,
    is_valid_location,
    is_non_target_role,
    matches_target_cluster,
    clean_html,
)
from scorer import (
    JobScoreOutput,
    JobScoreItem,
    BatchScoreResponse,
    heuristic_score_job,
    extract_resume_text,
    trim_job_description,
    score_jobs_in_batches,
    _classify_gemini_error,
)

class TestJobScoutPipeline(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "test_seen_jobs.db"
        self.conn = init_db(self.db_path)

    def tearDown(self):
        self.conn.close()
        self.temp_dir.cleanup()

    def test_job_posting_model(self):
        posting = JobPosting(
            title="Junior Python Developer",
            company="TechCorp India",
            location="Bengaluru, Karnataka",
            description="<p>FastAPI backend role for freshers</p>",
            apply_url="https://example.com/apply/101",
            source="JSearch",
            posted_at="2026-11-20T10:00:00Z",
        )
        self.assertEqual(posting.title, "Junior Python Developer")
        self.assertEqual(posting.apply_url, "https://example.com/apply/101")
        self.assertEqual(posting.url, "https://example.com/apply/101")
        self.assertEqual(posting.get("url"), "https://example.com/apply/101")
        self.assertEqual(posting["url"], "https://example.com/apply/101")
        self.assertIn("url", posting)

        as_dict = posting.to_dict()
        self.assertIsInstance(as_dict, dict)
        self.assertEqual(as_dict["apply_url"], "https://example.com/apply/101")
        self.assertEqual(as_dict["url"], "https://example.com/apply/101")

    def test_clean_html(self):
        raw = "<div>Senior &amp; Junior <b>Python</b> Dev</div>"
        clean = clean_html(raw)
        self.assertEqual(clean, "Senior & Junior Python Dev")

    def test_database_deduplication(self):
        url = "https://example.com/jobs/101"
        title = "Junior Python Developer"
        company = "TechCorp India"

        # Initially unseen
        self.assertFalse(is_job_seen(self.conn, url, title, company))

        # Mark seen
        mark_job_seen(self.conn, url, title, company, "Hyderabad", "JSearch")

        # Seen by exact URL
        self.assertTrue(is_job_seen(self.conn, url, "Different Title", "OtherCo"))

        # Seen by (title, company) even with different URL
        self.assertTrue(is_job_seen(self.conn, "https://other.com/101", title, company))

    def test_database_scoring_save(self):
        job = {
            "title": "Junior GenAI Developer",
            "company": "DeepTech Labs",
            "location": "Bengaluru",
            "url": "https://example.com/genai-jr",
            "source": "Sample",
            "description": "Building RAG systems with FastAPI, Gemini, and LangChain.",
        }
        score_data = {
            "score": 9,
            "role_category": "AI / ML / GenAI",
            "experience_required": "0-1 yrs",
            "match_reason": "Direct match for Python, FastAPI, and GenAI skills.",
        }
        self.assertTrue(save_scored_job(self.conn, job, score_data))

        top_jobs = get_top_scored_jobs(self.conn, min_score=7)
        self.assertEqual(len(top_jobs), 1)
        self.assertEqual(top_jobs[0]["title"], "Junior GenAI Developer")
        self.assertEqual(top_jobs[0]["score"], 9)

    def test_seniority_filter_exclusions(self):
        # Must discard senior/lead/manager/architect/head
        disallowed = [
            ("Senior Python Developer", "Looking for seasoned backend dev"),
            ("Lead Machine Learning Engineer", "Lead a team of engineers"),
            ("Engineering Manager", "Manage backend operations"),
            ("Head of AI", "Oversee AI strategy across org"),
            ("Principal Cloud Architect", "10+ years required"),
            ("Software Engineer", "Must have minimum 5 years of experience"),
            ("Data Scientist", "Requires 3+ years in production ML"),
        ]
        for title, desc in disallowed:
            valid, reason = is_valid_seniority(title, desc)
            self.assertFalse(valid, f"Expected '{title}' with '{desc}' to be discarded, but got valid. Reason: {reason}")

    def test_seniority_filter_inclusions(self):
        # Must accept entry-level, fresher, GET, intern, and general non-senior roles
        allowed = [
            ("Junior Python Developer", "Freshers welcome to apply"),
            ("Associate Machine Learning Engineer", "0-2 years of experience with Python"),
            ("Graduate Engineer Trainee (GET)", "Looking for 2026/2027 graduates"),
            ("Data Science Intern", "Internship for college students"),
            ("FastAPI Backend Trainee", "0-1 years hands-on experience"),
            ("Software Engineer", "Build backend services using Python and FastAPI."),
        ]
        for title, desc in allowed:
            valid, reason = is_valid_seniority(title, desc)
            self.assertTrue(valid, f"Expected '{title}' to be accepted, but got: {reason}")

    def test_location_filter(self):
        self.assertTrue(is_valid_location("Bengaluru, Karnataka"))
        self.assertTrue(is_valid_location("Hyderabad, Telangana"))
        self.assertTrue(is_valid_location("Pune, Maharashtra"))
        self.assertTrue(is_valid_location("Chennai, Tamil Nadu"))
        self.assertTrue(is_valid_location("Mumbai, Maharashtra"))
        self.assertTrue(is_valid_location("Remote - India"))
        self.assertTrue(is_valid_location("Worldwide (Work From Home)"))
        self.assertTrue(is_valid_location("Remote"))
        self.assertTrue(is_valid_location(""))

        # Disallow irrelevant outside locations
        self.assertFalse(is_valid_location("London, UK"))
        self.assertFalse(is_valid_location("New York, NY, USA"))
        self.assertFalse(is_valid_location("Berlin, Germany"))

    def test_role_cluster_matching(self):
        # Cluster 1: AI / ML / GenAI
        matched, cluster = matches_target_cluster("Associate GenAI Engineer", "LangChain and LLMs")
        self.assertTrue(matched)
        self.assertEqual(cluster, "AI / ML / GenAI")

        # Cluster 2: Data Science & Analytics
        matched, cluster = matches_target_cluster("Data Analyst Trainee", "SQL and BI reporting")
        self.assertTrue(matched)
        self.assertEqual(cluster, "Data Science & Analytics")

        # Cluster 3: Backend / Python / SWE
        matched, cluster = matches_target_cluster("Junior Python Developer", "FastAPI APIs")
        self.assertTrue(matched)
        self.assertEqual(cluster, "Backend / Python / SWE")

        # Cluster 4: Data & Cloud
        matched, cluster = matches_target_cluster("Associate Data Engineer", "ETL and DuckDB")
        self.assertTrue(matched)
        self.assertEqual(cluster, "Data & Cloud")

    def test_pydantic_schema_and_heuristic_scorer(self):
        job = {
            "title": "Junior Python / GenAI Intern",
            "company": "AI StartUp",
            "location": "Bengaluru",
            "description": "Internship for 2027 batch. Work with Python, FastAPI, Gemini API, and SQL.",
        }
        result = heuristic_score_job(job)
        self.assertIsInstance(result, JobScoreOutput)
        self.assertGreaterEqual(result.score, 7)
        self.assertIn("AI", result.role_category)
        self.assertIn("Internship", result.experience_required)

    def test_non_target_role_filtering_and_heuristic_other(self):
        # Should reject pure non-target functions
        for title in ["Remote Office Assistant", "Inside Sales Contractor", "Freelance Writer", "Content - Intern"]:
            rejected, reason = is_non_target_role(title)
            self.assertTrue(rejected, f"Expected '{title}' to be rejected as non-target")

        # Should allow if title also has engineering/data/AI override
        for title in ["Content Data Analyst", "Sales Engineer", "Marketing AI Developer"]:
            rejected, _ = is_non_target_role(title)
            self.assertFalse(rejected, f"Expected '{title}' to be allowed due to tech override")

        # Heuristic scorer should assign cluster='Other' and score <= 2 for non-tech jobs
        non_tech_job = {
            "title": "Remote Office Assistant",
            "company": "Acme Corp",
            "location": "Remote",
            "description": "Manage calendars, answer emails, and schedule meetings.",
        }
        res = heuristic_score_job(non_tech_job)
        self.assertEqual(res.role_category, "Other")
        self.assertLessEqual(res.score, 2)

    def test_trim_job_description(self):
        long_desc = (
            "<p>About us: We are a global technology company building cloud platforms.</p> "
            + ("Filler corporate text about culture and perks. " * 40)
            + "<p>Requirements: Python, FastAPI, SQL, DuckDB, and Gemini API experience. Location: Remote India.</p>"
        )
        trimmed = trim_job_description(long_desc, max_chars=1600)
        self.assertLessEqual(len(trimmed), 1603)
        self.assertNotIn("<p>", trimmed)
        self.assertIn("Requirements: Python, FastAPI", trimmed)

    def test_score_jobs_in_batches_offline_and_chunking(self):
        jobs = [
            {
                "title": f"Junior Python Developer #{i}",
                "company": f"TechCo {i}",
                "location": "Bengaluru",
                "description": "Entry-level Python and FastAPI backend role.",
                "url": f"https://example.com/{i}",
                "source": "Test",
            }
            for i in range(7)
        ]
        pairs, stats = score_jobs_in_batches(jobs, resume_text="Python FastAPI", batch_size=5, api_key="")
        self.assertEqual(len(pairs), 7)
        self.assertEqual(stats["total_candidates"], 7)
        self.assertEqual(len(stats["heuristic_fallback_jobs"]), 7)
        for job, score_out in pairs:
            self.assertIsInstance(score_out, JobScoreOutput)
            self.assertGreaterEqual(score_out.score, 7)

    def test_classify_gemini_daily_quota_error(self):
        err_per_day = Exception("429 RESOURCE_EXHAUSTED: GenerateRequestsPerDayPerProjectPerModel-FreeTier")
        self.assertEqual(_classify_gemini_error(err_per_day), "daily_quota")

        err_retry_delay = Exception("429 RESOURCE_EXHAUSTED: retryDelay: '59105s'")
        self.assertEqual(_classify_gemini_error(err_retry_delay), "daily_quota")

        err_rate = Exception("429 RESOURCE_EXHAUSTED: retryDelay: '15s'")
        self.assertEqual(_classify_gemini_error(err_rate), "rate_limit")

        err_503 = Exception("503 UNAVAILABLE: high demand")
        self.assertEqual(_classify_gemini_error(err_503), "transient")

    def test_resume_text_secret_fallback(self):
        import os
        import config
        # When resume.pdf is missing but RESUME_TEXT is set
        fake_path = Path(self.temp_dir.name) / "non_existent_resume.pdf"
        os.environ["RESUME_TEXT"] = "Student developer specialized in FastAPI and Gemini SDK."
        config.RESUME_TEXT = "Student developer specialized in FastAPI and Gemini SDK."

        text = extract_resume_text(fake_path)
        self.assertIn("FastAPI and Gemini SDK", text)

        # Cleanup
        del os.environ["RESUME_TEXT"]
        config.RESUME_TEXT = ""

if __name__ == "__main__":
    unittest.main()
