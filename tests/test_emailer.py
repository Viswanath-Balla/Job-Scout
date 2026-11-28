import unittest
from emailer import (
    group_and_sort_jobs,
    render_email_html,
    render_plaintext_digest,
    verify_smtp_credentials,
    get_sample_digest_jobs,
    CATEGORY_ORDER,
)

class TestEmailer(unittest.TestCase):
    def setUp(self):
        self.sample_jobs = get_sample_digest_jobs()

    def test_group_and_sort_jobs(self):
        # Add a job with score < 7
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
        all_jobs = self.sample_jobs + [low_score_job]
        grouped = group_and_sort_jobs(all_jobs, min_score=7)

        # Check all 4 categories exist
        for cat in CATEGORY_ORDER:
            self.assertIn(cat, grouped)

        # Ensure low-score job was excluded
        for cat, jobs in grouped.items():
            for j in jobs:
                self.assertGreaterEqual(int(j["score"]), 7)

        # Ensure descending score order
        ai_jobs = grouped["AI / GenAI / ML"]
        self.assertTrue(len(ai_jobs) >= 2)
        scores = [j["score"] for j in ai_jobs]
        self.assertEqual(scores, sorted(scores, reverse=True))

    def test_render_email_html(self):
        grouped = group_and_sort_jobs(self.sample_jobs, min_score=7)
        html = render_email_html(grouped, recipient_email="viswanathballa1420@gmail.com")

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
        self.assertIn("Apply &rarr;", html)

    def test_render_email_html_dynamic_model_and_safe_urls(self):
        jobs = [
            {
                "title": "Valid URL Role",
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

    def test_verify_smtp_empty_credentials(self):
        success, message = verify_smtp_credentials(sender_email="", app_password="")
        self.assertFalse(success)
        self.assertIn("SENDER_EMAIL or GMAIL_APP_PASSWORD is not set", message)

if __name__ == "__main__":
    unittest.main()
