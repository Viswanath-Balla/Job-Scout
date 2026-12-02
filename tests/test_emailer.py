import unittest
from emailer import (
    classify_employment_type,
    group_and_sort_jobs,
    count_grouped_jobs,
    render_email_html,
    render_plaintext_digest,
    send_digest_email,
    verify_smtp_credentials,
    get_sample_digest_jobs,
    PRIORITY_SECTION,
    INTERNSHIPS_SECTION,
    FTE_SECTION,
    TRACK_ORDER,
    CATEGORY_ORDER,
)
from config import EMAIL_ENABLED, parse_bool_env

class TestEmailer(unittest.TestCase):
    def setUp(self):
        self.sample_jobs = get_sample_digest_jobs()

    def test_classify_employment_type(self):
        # Internship cases
        self.assertEqual(
            classify_employment_type({"title": "AI / ML Intern", "experience_required": "0-1 yr"}),
            "Internships",
        )
        self.assertEqual(
            classify_employment_type({"title": "Software Engineer", "experience_required": "Internship"}),
            "Internships",
        )
        self.assertEqual(
            classify_employment_type({"title": "Data Science Role", "employment_type": "Internship"}),
            "Internships",
        )

        # Full-Time (FTE) cases
        for job in [
            {"title": "Associate ML Engineer", "experience_required": "Fresher (0-1 yr)"},
            {"title": "Graduate Engineer Trainee (GET)", "experience_required": "0-1 yr"},
            {"title": "Junior Python Developer", "experience_required": "0-2 yrs"},
            {"title": "SDE-1", "experience_required": "Fresher", "employment_type": "Full-Time"},
            {
                "title": "Associate Software Engineer",
                "experience_required": "0-1 yrs (prior internship preferred)",
                "employment_type": "FULLTIME",
            },
            {"title": None, "experience_required": None},
        ]:
            self.assertEqual(classify_employment_type(job), "Full-Time (FTE)")

    def test_group_and_sort_jobs(self):
        # Add a job with score < 7, a priority company intern, and a priority company FTE
        low_score_job = {
            "title": "Unrelated Tech Role",
            "company": "Microsoft",
            "location": "Bengaluru",
            "role_category": "Backend / Python / SWE",
            "score": 5,
            "url": "https://example.com/low",
            "match_reason": "Low fit.",
            "experience_required": "0-1 yr",
        }
        extra_ai_intern = {
            "title": "AI Research Intern",
            "company": "LabX",
            "location": "Remote",
            "role_category": "AI / ML / GenAI",
            "score": 8,
            "url": "https://example.com/labx",
            "match_reason": "Good fit.",
            "experience_required": "Internship",
        }
        priority_intern = {
            "title": "AI / ML Intern",
            "company": "NVIDIA",
            "location": "Bengaluru",
            "role_category": "AI / ML / GenAI",
            "score": 9,
            "url": "https://example.com/nvidia-intern",
            "match_reason": "Priority intern.",
            "experience_required": "Internship",
        }
        priority_fte = {
            "title": "Software Engineer (Fresher)",
            "company": "Microsoft India",
            "location": "Hyderabad",
            "role_category": "AI / ML / GenAI",
            "score": 10,
            "url": "https://example.com/ms-fte",
            "match_reason": "Priority FTE.",
            "experience_required": "0-1 yr",
        }
        all_jobs = self.sample_jobs + [low_score_job, extra_ai_intern, priority_intern, priority_fte]
        grouped = group_and_sort_jobs(all_jobs, min_score=7)

        # Check all 3 sections and all 4 role categories exist
        self.assertEqual(TRACK_ORDER, [PRIORITY_SECTION, INTERNSHIPS_SECTION, FTE_SECTION])
        for section in TRACK_ORDER:
            self.assertIn(section, grouped)
            for cat in CATEGORY_ORDER:
                self.assertIn(cat, grouped[section])

        # Ensure low-score job was excluded & no job appears in more than one section
        seen_urls = []
        for section_map in grouped.values():
            for jobs in section_map.values():
                for j in jobs:
                    self.assertGreaterEqual(int(j["score"]), 7)
                    seen_urls.append(j["url"])
        self.assertEqual(len(seen_urls), len(set(seen_urls)))

        # Priority company jobs must ONLY appear in PRIORITY_SECTION
        priority_ai = grouped[PRIORITY_SECTION]["AI / GenAI / ML"]
        self.assertEqual([j["company"] for j in priority_ai], ["Microsoft India", "NVIDIA"])
        intern_ai_companies = [j["company"] for j in grouped[INTERNSHIPS_SECTION]["AI / GenAI / ML"]]
        self.assertNotIn("NVIDIA", intern_ai_companies)
        fte_ai_companies = [j["company"] for j in grouped[FTE_SECTION]["AI / GenAI / ML"]]
        self.assertNotIn("Microsoft India", fte_ai_companies)

        # Ensure descending score order inside each (section, role) group
        intern_ai_jobs = grouped[INTERNSHIPS_SECTION]["AI / GenAI / ML"]
        self.assertGreaterEqual(len(intern_ai_jobs), 2)
        scores = [j["score"] for j in intern_ai_jobs]
        self.assertEqual(scores, sorted(scores, reverse=True))

        fte_swe_jobs = grouped[FTE_SECTION]["Python / Backend / SWE"]
        self.assertGreaterEqual(len(fte_swe_jobs), 2)
        fte_scores = [j["score"] for j in fte_swe_jobs]
        self.assertEqual(fte_scores, sorted(fte_scores, reverse=True))

    def test_render_email_html(self):
        jobs_with_priority = self.sample_jobs + [
            {
                "title": "AI / ML Engineer (Fresher)",
                "company": "Google",
                "location": "Bengaluru",
                "role_category": "AI / ML / GenAI",
                "experience_required": "0-1 yr",
                "score": 10,
                "match_reason": "Priority company match.",
                "url": "https://example.com/google-fte",
            }
        ]
        grouped = group_and_sort_jobs(jobs_with_priority, min_score=7)
        html = render_email_html(grouped, recipient_email="viswanathballa1420@gmail.com")

        # All three section headers & role categories in order
        p_idx = html.index("Priority Companies (Internships &amp; FTE)")
        i_idx = html.index(INTERNSHIPS_SECTION)
        f_idx = html.index(FTE_SECTION)
        self.assertTrue(p_idx < i_idx < f_idx)
        self.assertIn("AI / GenAI / ML", html)
        self.assertIn("Python / Backend / SWE", html)

        # Required columns/elements in rendered HTML
        self.assertIn("Score", html)
        self.assertIn("Role Title", html)
        self.assertIn("Company", html)
        self.assertIn("Location", html)
        self.assertIn("Exp / Type", html)
        self.assertIn("Why It Matches", html)
        self.assertIn("Apply", html)
        self.assertIn("viswanathballa1420@gmail.com", html)
        self.assertIn("Junior GenAI / Python Engineer", html)
        self.assertIn("Associate ML Engineer", html)
        self.assertIn("Apply &rarr;", html)

    def test_render_plaintext_digest_tracks_and_empty_states(self):
        # 1. Non-priority Internships & FTEs present, Priority empty -> "No positions available" in Priority
        grouped_sample = group_and_sort_jobs(self.sample_jobs, min_score=7)
        txt_sample = render_plaintext_digest(grouped_sample, recipient_email="test@example.com")
        self.assertIn(PRIORITY_SECTION.upper(), txt_sample)
        self.assertIn(INTERNSHIPS_SECTION.upper(), txt_sample)
        self.assertIn(FTE_SECTION.upper(), txt_sample)
        self.assertIn("No positions available", txt_sample)

        # 2. Only FTE track present (Priority & Internships empty -> both show "No positions available")
        fte_only_jobs = [
            {
                "title": "Associate Backend Engineer",
                "company": "CloudCo",
                "location": "Bengaluru",
                "role_category": "Backend / Python / SWE",
                "experience_required": "0-1 yr",
                "score": 9,
                "match_reason": "Python and FastAPI match.",
                "url": "https://example.com/fte",
            }
        ]
        grouped_fte = group_and_sort_jobs(fte_only_jobs, min_score=7)
        total, counts = count_grouped_jobs(grouped_fte)
        self.assertEqual(total, 1)
        self.assertEqual(counts[PRIORITY_SECTION], 0)
        self.assertEqual(counts[INTERNSHIPS_SECTION], 0)
        self.assertEqual(counts[FTE_SECTION], 1)

        txt_fte = render_plaintext_digest(grouped_fte, recipient_email="test@example.com")
        self.assertEqual(txt_fte.count("No positions available"), 2)
        self.assertIn(f"{FTE_SECTION.upper()} (1 roles)", txt_fte)

        html_fte = render_email_html(grouped_fte, recipient_email="test@example.com")
        self.assertEqual(html_fte.count("No positions available"), 2)
        self.assertIn("track-header-priority", html_fte)
        self.assertIn("track-header-internships", html_fte)
        self.assertIn("track-header-fte", html_fte)

        # 3. All 3 sections empty -> all 3 display "No positions available"
        grouped_empty = group_and_sort_jobs([], min_score=7)
        html_empty = render_email_html(grouped_empty, recipient_email="test@example.com")
        txt_empty = render_plaintext_digest(grouped_empty, recipient_email="test@example.com")
        self.assertEqual(html_empty.count("No positions available"), 3)
        self.assertEqual(txt_empty.count("No positions available"), 3)

    def test_render_zero_qualifying_ftes_transparent_notice(self):
        intern_only_jobs = [
            {
                "title": "AI / ML Intern",
                "company": "LabX",
                "location": "Bengaluru",
                "role_category": "AI / ML / GenAI",
                "experience_required": "Internship",
                "score": 9,
                "match_reason": "Strong Python and LLM match.",
                "url": "https://example.com/intern",
            }
        ]
        grouped = group_and_sort_jobs(intern_only_jobs, min_score=7)
        html = render_email_html(
            grouped,
            recipient_email="test@example.com",
            min_score=7,
            fte_evaluated_count=8,
        )
        self.assertIn(FTE_SECTION, html)
        self.assertIn("No positions available (0 of 8 evaluated FTE candidates met score", html)

        txt = render_plaintext_digest(
            grouped,
            recipient_email="test@example.com",
            min_score=7,
            fte_evaluated_count=8,
        )
        self.assertIn(f"{FTE_SECTION.upper()} (0 roles)", txt)
        self.assertIn("No positions available (0 of 8 evaluated FTE candidates met score >= 7).", txt)

    def test_render_email_html_dynamic_model_and_safe_urls(self):
        jobs = [
            {
                "title": "Valid URL <script>Role</script>",
                "company": "GoodCo",
                "location": "Bengaluru",
                "role_category": "AI / ML / GenAI",
                "experience_required": "Intern",
                "score": 9,
                "match_reason": "Great fit.",
                "url": "https://example.com/apply",
            },
            {
                "title": "Malformed URL Role",
                "company": "BadCo",
                "location": "Remote",
                "role_category": "AI / ML / GenAI",
                "experience_required": "Intern",
                "score": 8,
                "match_reason": "Good fit.",
                "url": "javascript:alert(1)",
            },
        ]
        grouped = group_and_sort_jobs(jobs, min_score=7)
        html = render_email_html(grouped, recipient_email="test@example.com", gemini_model="gemini-4-hydrogen")

        self.assertIn("<code>gemini-4-hydrogen</code>", html)
        self.assertIn('href="https://example.com/apply"', html)
        self.assertNotIn('href="javascript:alert(1)"', html)
        self.assertIn("javascript:alert(1)", html)
        # Autoescape protects against raw HTML/XSS in job titles
        self.assertNotIn("<script>Role</script>", html)
        self.assertIn("&lt;script&gt;Role&lt;/script&gt;", html)

    def test_verify_smtp_empty_credentials(self):
        success, message = verify_smtp_credentials(sender_email="", app_password="")
        self.assertFalse(success)
        self.assertIn("SENDER_EMAIL or GMAIL_APP_PASSWORD is not set", message)

    def test_email_enabled_env_parsing(self):
        self.assertIsInstance(EMAIL_ENABLED, bool)
        self.assertTrue(parse_bool_env(None, default=True))
        self.assertTrue(parse_bool_env("", default=True))
        for truthy in ["true", "True", "1", "yes", "ON", "  yes  "]:
            self.assertTrue(parse_bool_env(truthy, default=False))
        for falsy in ["false", "False", "0", "no", "OFF", "  false  "]:
            self.assertFalse(parse_bool_env(falsy, default=True))

    def test_send_digest_email_respects_email_enabled(self):
        from unittest.mock import patch, MagicMock

        sample_jobs = [
            {
                "title": "Junior Python Developer",
                "company": "Acme",
                "location": "Bengaluru",
                "role_category": "Backend / Python / SWE",
                "experience_required": "0-1 yr",
                "score": 9,
                "match_reason": "Strong fit.",
                "url": "https://example.com/1",
            }
        ]

        # 1. When EMAIL_ENABLED=False, SMTP must NOT be called
        with patch("emailer.EMAIL_ENABLED", False), patch("emailer.smtplib.SMTP") as mock_smtp:
            ok = send_digest_email(
                jobs=sample_jobs,
                sender_email="sender@example.com",
                app_password="app-password",
                recipient_email="rcpt@example.com",
                dry_run=False,
            )
            self.assertTrue(ok)
            mock_smtp.assert_not_called()

        # 2. When EMAIL_ENABLED=True, SMTP IS called
        mock_server = MagicMock()
        mock_smtp_cm = MagicMock()
        mock_smtp_cm.__enter__.return_value = mock_server
        with patch("emailer.EMAIL_ENABLED", True), patch("emailer.smtplib.SMTP", return_value=mock_smtp_cm) as mock_smtp:
            ok = send_digest_email(
                jobs=sample_jobs,
                sender_email="sender@example.com",
                app_password="app-password",
                recipient_email="rcpt@example.com",
                dry_run=False,
            )
            self.assertTrue(ok)
            mock_smtp.assert_called_once()
            mock_server.starttls.assert_called_once()
            mock_server.login.assert_called_once_with("sender@example.com", "app-password")
            mock_server.sendmail.assert_called_once()

if __name__ == "__main__":
    unittest.main()
