import unittest
from emailer import (
    classify_employment_type,
    group_and_sort_jobs,
    count_grouped_jobs,
    render_email_html,
    render_plaintext_digest,
    verify_smtp_credentials,
    get_sample_digest_jobs,
    TRACK_ORDER,
    CATEGORY_ORDER,
)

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
        # Add a job with score < 7 and an extra Internship in AI / GenAI / ML
        low_score_job = {
            "title": "Unrelated Tech Role",
            "company": "Random Corp",
            "location": "Bengaluru",
            "role_category": "Backend / Python / SWE",
            "score": 5,
            "url": "https://example.com",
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
        all_jobs = self.sample_jobs + [low_score_job, extra_ai_intern]
        grouped = group_and_sort_jobs(all_jobs, min_score=7)

        # Check both tracks and all 4 categories exist
        for track in TRACK_ORDER:
            self.assertIn(track, grouped)
            for cat in CATEGORY_ORDER:
                self.assertIn(cat, grouped[track])

        # Ensure low-score job was excluded
        for track_map in grouped.values():
            for jobs in track_map.values():
                for j in jobs:
                    self.assertGreaterEqual(int(j["score"]), 7)

        # Ensure descending score order inside each (track, role) group
        intern_ai_jobs = grouped["Internships"]["AI / GenAI / ML"]
        self.assertGreaterEqual(len(intern_ai_jobs), 2)
        scores = [j["score"] for j in intern_ai_jobs]
        self.assertEqual(scores, sorted(scores, reverse=True))

        fte_swe_jobs = grouped["Full-Time (FTE)"]["Python / Backend / SWE"]
        self.assertGreaterEqual(len(fte_swe_jobs), 2)
        fte_scores = [j["score"] for j in fte_swe_jobs]
        self.assertEqual(fte_scores, sorted(fte_scores, reverse=True))

    def test_render_email_html(self):
        grouped = group_and_sort_jobs(self.sample_jobs, min_score=7)
        html = render_email_html(grouped, recipient_email="viswanathballa1420@gmail.com")

        # Two-level track headers and role categories
        self.assertIn("Internships", html)
        self.assertIn("Full-Time (FTE)", html)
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

    def test_render_plaintext_digest_tracks_and_single_track(self):
        # 1. Both tracks present
        grouped_both = group_and_sort_jobs(self.sample_jobs, min_score=7)
        txt_both = render_plaintext_digest(grouped_both, recipient_email="test@example.com")
        self.assertIn("INTERNSHIPS", txt_both)
        self.assertIn("FULL-TIME (FTE)", txt_both)
        self.assertIn("AI / GENAI / ML", txt_both)

        # 2. Only FTE track present (Internships empty -> omitted cleanly)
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
        self.assertEqual(counts["Internships"], 0)
        self.assertEqual(counts["Full-Time (FTE)"], 1)

        txt_fte = render_plaintext_digest(grouped_fte, recipient_email="test@example.com")
        self.assertNotIn("==== INTERNSHIPS", txt_fte)
        self.assertIn("FULL-TIME (FTE) (1 roles)", txt_fte)

        html_fte = render_email_html(grouped_fte, recipient_email="test@example.com")
        self.assertNotIn('<div class="track-header track-header-internships">', html_fte)
        self.assertIn('<div class="track-header track-header-fte">', html_fte)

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
        self.assertIn('<div class="track-header track-header-internships">', html)
        self.assertIn('<div class="track-header track-header-fte">', html)
        self.assertIn("0 Full-Time (FTE) roles met the score", html)
        self.assertIn("8 FTE candidates evaluated", html)

        txt = render_plaintext_digest(
            grouped,
            recipient_email="test@example.com",
            min_score=7,
            fte_evaluated_count=8,
        )
        self.assertIn("FULL-TIME (FTE) (0 roles)", txt)
        self.assertIn("8 FTE candidates evaluated", txt)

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

if __name__ == "__main__":
    unittest.main()
