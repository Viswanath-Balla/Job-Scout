import unittest
import tempfile
from pathlib import Path

from config import ROLE_CLUSTERS, PRIORITY_COMPANIES, DEFAULT_PRIORITY_COMPANIES, parse_priority_companies
from db import (
    init_db,
    is_job_seen,
    mark_job_seen,
    save_scored_job,
    get_top_scored_jobs,
    normalize_url,
    normalize_title_company,
    compute_job_key,
)
from fetcher import (
    JobPosting,
    is_valid_seniority,
    is_valid_location,
    is_non_target_role,
    matches_target_cluster,
    clean_html,
    is_internship_role,
    is_priority_company,
    interleave_candidates_by_track,
    select_balanced_candidates,
    fetch_jsearch_jobs,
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
    _create_gemini_client,
    GEMINI_REQUEST_TIMEOUT_MS,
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
        url = "https://example.com/jobs/101?utm_source=feed&ref=tracker#section"
        title = "Junior Python Developer"
        company = "TechCorp India"

        # Initially unseen
        self.assertFalse(is_job_seen(self.conn, url, title, company))

        # Mark seen
        mark_job_seen(self.conn, url, title, company, "Hyderabad", "JSearch")

        # Seen by clean normalized URL (query params and fragments stripped)
        self.assertTrue(is_job_seen(self.conn, "https://example.com/jobs/101", "Different Title", "OtherCo"))

        # Seen by URL with different query parameters and different casing
        self.assertTrue(is_job_seen(self.conn, "HTTPS://EXAMPLE.COM/jobs/101/?new_param=123", "Other", "Co"))

        # Seen by (title, company) even with different URL and extra internal whitespace
        self.assertTrue(is_job_seen(self.conn, "https://other.com/different-id", "  junior   python   developer ", " techcorp   india  "))

    def test_normalize_url_and_keys(self):
        raw_url = "  HTTPS://EXAMPLE.COM/Jobs/Backend-101/?utm_source=rapidapi&session=xyz#apply  "
        clean_url = normalize_url(raw_url)
        self.assertEqual(clean_url, "https://example.com/jobs/backend-101")

        self.assertEqual(normalize_url(""), "")
        self.assertEqual(normalize_url(None), "")
        self.assertEqual(normalize_url("https://example.com/"), "https://example.com/")

        norm_title, norm_company = normalize_title_company("  Junior   AI Engineer  ", "  NextGen   AI  ")
        self.assertEqual(norm_title, "junior ai engineer")
        self.assertEqual(norm_company, "nextgen ai")

        key1 = compute_job_key("Junior AI Engineer", "NextGen AI")
        key2 = compute_job_key("  junior   ai engineer  ", "nextgen   ai")
        self.assertEqual(key1, key2)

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

    def test_seniority_allows_entry_ranges(self):
        # Explicit entry-level ranges starting at 0 or 'up to 3' must pass
        allowed = [
            ("Junior Software Engineer", "0-3 years of experience in Python and SQL"),
            ("Associate Data Analyst", "Experience: 0 to 3 yrs in analytics"),
            ("Backend Developer", "Up to 3 years experience with FastAPI"),
        ]
        for title, desc in allowed:
            valid, reason = is_valid_seniority(title, desc)
            self.assertTrue(valid, f"Expected '{title}' ({desc}) to pass, got: {reason}")

        # True 3+ year requirements must still be rejected
        disallowed = [
            ("Software Engineer", "3-5 years of experience required"),
            ("Backend Engineer", "Requires 3+ years in Python"),
            ("Data Engineer", "Minimum 5 years of experience"),
        ]
        for title, desc in disallowed:
            valid, _ = is_valid_seniority(title, desc)
            self.assertFalse(valid, f"Expected '{title}' ({desc}) to be rejected")

    def test_heuristic_fte_and_intern_parity(self):
        fte_roles = [
            {
                "title": "Software Engineer",
                "company": "FinTech Co",
                "location": "Bengaluru",
                "description": "0-1 years experience. Build APIs with Python, FastAPI, and SQL.",
            },
            {
                "title": "SDE-1",
                "company": "CloudCo",
                "location": "Hyderabad",
                "description": "Freshers and 2027 graduates welcome. Python, SQL, AWS S3.",
            },
            {
                "title": "Graduate Engineer Trainee (GET)",
                "company": "DataSystems",
                "location": "Pune",
                "description": "Python, SQL, and machine learning fundamentals.",
            },
        ]
        for role in fte_roles:
            res = heuristic_score_job(role)
            self.assertGreaterEqual(
                res.score,
                7,
                f"Expected FTE role '{role['title']}' to score >= 7, got {res.score}",
            )

        intern_role = {
            "title": "Python Backend Intern",
            "company": "FinTech Co",
            "location": "Bengaluru",
            "description": "Internship. Build APIs with Python, FastAPI, and SQL.",
        }
        intern_res = heuristic_score_job(intern_role)
        self.assertGreaterEqual(intern_res.score, 7)

    def test_interleave_candidates_by_track(self):
        interns = [
            {"title": f"ML Intern #{i}", "description": "Internship"}
            for i in range(6)
        ]
        ftes = [
            {"title": f"Junior AI Engineer #{i}", "description": "0-1 years experience"}
            for i in range(4)
        ]
        # Even when all interns come first, interleaving keeps both tracks in top N
        combined = interns + ftes
        balanced = interleave_candidates_by_track(combined)[:6]
        intern_count = sum(1 for j in balanced if is_internship_role(j["title"], j["description"]))
        fte_count = len(balanced) - intern_count
        self.assertEqual(intern_count, 3)
        self.assertEqual(fte_count, 3)

    def test_batch_scoring_skips_redundant_single_calls_on_full_batch_failure(self):
        from unittest.mock import patch, MagicMock

        jobs = [
            {
                "title": f"Junior Python Developer #{i}",
                "company": f"Corp {i}",
                "location": "Bengaluru",
                "description": "Entry-level Python and FastAPI.",
                "url": f"https://example.com/job-{i}",
                "source": "Test",
            }
            for i in range(6)
        ]

        mock_client = MagicMock()
        mock_client.models.generate_content.side_effect = Exception(
            "429 RESOURCE_EXHAUSTED: GenerateRequestsPerDayPerProjectPerModel-FreeTier"
        )

        with patch("google.genai.Client", return_value=mock_client):
            pairs, stats = score_jobs_in_batches(
                jobs,
                resume_text="Python FastAPI",
                batch_size=5,
                api_key="fake-key",
                model_name="gemini-test-primary",
            )

        self.assertEqual(len(pairs), 6)
        # Should NOT have fallen back to 5x per-job Gemini calls
        self.assertEqual(stats["single_fallback_jobs"], [])
        self.assertEqual(len(stats["heuristic_fallback_jobs"]), 6)
        # Batch 2 should short-circuit with 0 API calls once all models are exhausted in Batch 1
        self.assertEqual(stats["batches_sent"], 1)

    def test_jsearch_query_specs_and_fte_params(self):
        from unittest.mock import patch, MagicMock
        from config import JSEARCH_QUERY_SPECS

        fulltime_specs = [s for s in JSEARCH_QUERY_SPECS if s.get("employment_types") == "FULLTIME"]
        self.assertGreaterEqual(len(fulltime_specs), 3)
        for spec in fulltime_specs:
            self.assertEqual(spec.get("job_requirements"), "under_3_years_experience,no_experience")

        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.json.return_value = {
            "data": [
                {
                    "job_title": "Associate Python Developer",
                    "employer_name": "TechNova",
                    "job_city": "Bengaluru",
                    "job_country": "India",
                    "job_is_remote": False,
                    "job_apply_link": "https://example.com/fte-1",
                    "job_description": "0-1 yrs Python FastAPI role.",
                    "job_employment_type": "FULLTIME",
                }
            ]
        }
        mock_client = MagicMock()
        mock_client.__enter__.return_value = mock_client
        mock_client.get.return_value = mock_resp

        with patch("fetcher.RAPIDAPI_KEY", "test-rapid-key"), patch("httpx.Client", return_value=mock_client):
            jobs = fetch_jsearch_jobs(query_specs=[fulltime_specs[0]])

        self.assertEqual(len(jobs), 1)
        self.assertEqual(jobs[0].employment_type, "FULLTIME")
        _, call_kwargs = mock_client.get.call_args
        self.assertEqual(call_kwargs["params"]["employment_types"], "FULLTIME")
        self.assertEqual(call_kwargs["params"]["job_requirements"], "under_3_years_experience,no_experience")

    def test_is_internship_role_avoids_fte_false_positives(self):
        self.assertFalse(
            is_internship_role(
                "Associate Software Engineer",
                "Prior internship experience preferred. Build FastAPI microservices.",
                employment_type="FULLTIME",
            )
        )
        self.assertFalse(
            is_internship_role(
                "Graduate Engineer Trainee",
                "Candidates with internship background are welcome to apply full-time.",
                employment_type=None,
            )
        )
        self.assertTrue(
            is_internship_role(
                "AI / ML Intern",
                "Summer internship for 2027 graduates.",
                employment_type="INTERN",
            )
        )

    def test_select_balanced_candidates_reserves_fte_slots(self):
        interns = [
            {"title": f"ML Intern #{i}", "description": "Internship", "employment_type": "INTERN"}
            for i in range(25)
        ]
        ftes = [
            {"title": f"Junior Python Engineer #{i}", "description": "0-1 yrs", "employment_type": "FULLTIME"}
            for i in range(10)
        ]
        selected = select_balanced_candidates(interns + ftes, limit=12)
        self.assertEqual(len(selected), 12)
        fte_count = sum(1 for j in selected if not is_internship_role(j["title"], j["description"], j["employment_type"]))
        intern_count = len(selected) - fte_count
        self.assertEqual(fte_count, 6)
        self.assertEqual(intern_count, 6)

    def test_priority_companies_parsing_and_matching(self):
        # Default list contains expected 13 companies
        self.assertEqual(PRIORITY_COMPANIES, DEFAULT_PRIORITY_COMPANIES)
        self.assertIn("AWS", PRIORITY_COMPANIES)
        self.assertIn("TCS", PRIORITY_COMPANIES)

        # Stripping & case-insensitive deduplication
        parsed = parse_priority_companies("  Google , aws, NVIDIA , google , , TCS  ")
        self.assertEqual(parsed, ["Google", "aws", "NVIDIA", "TCS"])

        # Empty/whitespace falls back to defaults
        self.assertEqual(parse_priority_companies("   "), DEFAULT_PRIORITY_COMPANIES)

        # Positive matches (including short names & aliases)
        for company in [
            "Microsoft India",
            "Amazon",
            "AWS",
            "Amazon Web Services",
            "TCS Digital",
            "Tata Consultancy Services",
            "NVIDIA Corporation",
            "Visa Inc.",
            "Qualcomm India",
            "Sanofi Healthcare",
        ]:
            self.assertTrue(
                is_priority_company(company),
                f"Expected '{company}' to match PRIORITY_COMPANIES",
            )

        # Negative matches (prevent false substring hits)
        for non_priority in [
            "Claws Analytics",
            "Jaws Tech",
            "Logistics India",
            "Diagnostics Lab",
            "Advisable AI",
            "",
            None,
        ]:
            self.assertFalse(
                is_priority_company(non_priority),
                f"Did not expect '{non_priority}' to match PRIORITY_COMPANIES",
            )

    def test_job_posting_is_priority_and_slot_prioritization(self):
        posting = JobPosting(
            title="Associate Software Engineer",
            company="Microsoft",
            location="Hyderabad",
            description="Python and FastAPI",
            apply_url="https://example.com/ms-1",
            source="JSearch",
            is_priority=True,
        )
        self.assertTrue(posting.is_priority)
        self.assertTrue(posting.get("is_priority"))
        self.assertTrue(posting.to_dict()["is_priority"])

        # Priority companies should be placed first within each track while keeping FTE/Intern balance
        jobs = [
            JobPosting(
                title="Regular FTE 1", company="Startup A", location="Bengaluru",
                description="0-1 yrs", apply_url="https://example.com/1", source="Test", is_priority=False,
            ),
            JobPosting(
                title="Regular Intern 1", company="Startup B", location="Bengaluru",
                description="Internship", apply_url="https://example.com/2", source="Test", is_priority=False,
            ),
            JobPosting(
                title="Priority FTE", company="Google", location="Bengaluru",
                description="0-1 yrs", apply_url="https://example.com/3", source="Test", is_priority=True,
            ),
            JobPosting(
                title="Priority Intern", company="NVIDIA", location="Bengaluru",
                description="Internship", apply_url="https://example.com/4", source="Test", is_priority=True,
            ),
        ]
        selected = select_balanced_candidates(jobs, limit=2)
        self.assertEqual(len(selected), 2)
        self.assertEqual(selected[0].company, "Google")
        self.assertEqual(selected[1].company, "NVIDIA")

    def test_gemini_client_timeout_and_timeout_fallback(self):
        from unittest.mock import patch, MagicMock

        # 1. Verify _create_gemini_client passes HttpOptions(timeout=60000)
        with patch("google.genai.Client") as mock_client_cls:
            _create_gemini_client("fake-key")
            mock_client_cls.assert_called_once()
            _, kwargs = mock_client_cls.call_args
            self.assertEqual(kwargs["api_key"], "fake-key")
            self.assertEqual(kwargs["http_options"].timeout, GEMINI_REQUEST_TIMEOUT_MS)
            self.assertEqual(GEMINI_REQUEST_TIMEOUT_MS, 60_000)

        # 2. Verify TimeoutError / ReadTimeout classify as transient
        self.assertEqual(_classify_gemini_error(TimeoutError("timed out")), "transient")
        self.assertEqual(_classify_gemini_error(Exception("httpx.ReadTimeout: timed out")), "transient")

        # 3. Verify timed-out Gemini calls fall back cleanly without dropping candidates
        jobs = [
            {
                "title": "Junior Python Developer",
                "company": "Acme Tech",
                "location": "Bengaluru",
                "description": "Entry-level Python, FastAPI, SQL role.",
                "url": "https://example.com/py-1",
                "source": "Test",
            },
            {
                "title": "AI / ML Intern",
                "company": "NVIDIA",
                "location": "Hyderabad",
                "description": "Internship working on Python, LLM, and Gemini.",
                "url": "https://example.com/nv-1",
                "source": "Test",
            },
        ]
        mock_client = MagicMock()
        mock_client.models.generate_content.side_effect = TimeoutError("The read operation timed out")

        with patch("google.genai.Client", return_value=mock_client), patch("scorer.time.sleep"):
            pairs, stats = score_jobs_in_batches(
                jobs,
                resume_text="Python FastAPI Gemini SQL",
                batch_size=5,
                api_key="fake-key",
                model_name="gemini-test-primary",
            )

        self.assertEqual(len(pairs), 2)
        self.assertEqual(len(stats["heuristic_fallback_jobs"]), 2)
        self.assertEqual(stats["single_fallback_jobs"], [])
        for _, score_out in pairs:
            self.assertGreaterEqual(score_out.score, 7)

    def test_run_pipeline_stops_completely_when_email_disabled(self):
        from unittest.mock import patch
        import main

        with (
            patch("main.EMAIL_ENABLED", False),
            patch("main.init_db") as mock_db,
            patch("main.fetch_and_filter_all_jobs") as mock_fetch,
            patch("main.score_jobs_in_batches") as mock_score,
            patch("emailer.send_digest_email") as mock_email,
        ):
            main.run_pipeline(limit=30, min_score=7, dry_run=False, sample_test=False, send_email=True)

        mock_db.assert_not_called()
        mock_fetch.assert_not_called()
        mock_score.assert_not_called()
        mock_email.assert_not_called()

if __name__ == "__main__":
    unittest.main()
