---
name: scan-jobs
description: Activate workspace .venv, execute JobScout-AI pipeline (main.py --send-email), present a structured summary table of top-scoring roles in the terminal, and verify Gmail digest dispatch.
---

# JobScout-AI Daily Scan & Digest Workflow

Use this workflow to trigger the daily job discovery, deduplication, Gemini scoring, and email digest pipeline directly inside the workspace.

## Step 1: Environment & Virtualenv Verification

1. Verify that the Python virtual environment exists at `.venv`:
   - On Windows (PowerShell):
     ```powershell
     .\.venv\Scripts\python.exe --version
     ```
   - On Unix/macOS:
     ```bash
     source .venv/bin/activate
     python --version
     ```

2. Confirm configuration readiness:
   - Ensure `.env` is populated with `GEMINI_API_KEY` (or verify that fallback heuristic scoring is accepted).
   - If `resume.pdf` is not present in the workspace root, confirm that `RESUME_TEXT` is set in `.env` or candidate defaults will be used.
   - Check if `SENDER_EMAIL` and `GMAIL_APP_PASSWORD` are configured for email dispatch.

## Step 2: Execute Job Discovery & Scoring Pipeline

Run `main.py` with the `--send-email` flag using the workspace `.venv`:

```powershell
.\.venv\Scripts\python.exe main.py --send-email
```

*Optional execution flags:*
- `--min-score 7` (Default: 7): Only highlight and email strong matches.
- `--limit <N>`: Cap number of newly fetched candidate jobs to process.
- `--dry-run`: Evaluate and score jobs without updating `seen_jobs.db` or sending emails.
- `--sample-test`: Run an end-to-end multi-cluster test using sample data.

## Step 3: Present Terminal Summary Table

Inspect the output and format a Markdown table of all unique jobs discovered today that scored $\ge 7$, grouped by target cluster:

### Top Ranked Opportunities

| Score | Role Title | Company | Location | Exp / Type | Cluster | Why It Matches | Apply Link |
| :---: | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **10/10** | *Role Title* | *Company* | *City / Remote* | *Intern / Fresher / 0-2 yrs* | AI / GenAI / ML | *Match rationale relative to skills & 2027 timeline* | [Apply](url) |

*Repeat for any high-match roles across:*
1. **AI / GenAI / ML**
2. **Data Science & Analytics**
3. **Python / Backend / SWE**
4. **Data / Cloud**

## Step 4: Confirm Email Dispatch & SMTP Status

Confirm whether the daily HTML email digest was sent:

1. **If SMTP credentials (`SENDER_EMAIL` & `GMAIL_APP_PASSWORD`) are present:**
   - Confirm successful delivery to the recipient (`viswanathballa1420@gmail.com`).
   - If delivery failed with authentication error, instruct user to verify the 16-character Google App Password.

2. **If SMTP credentials are missing:**
   - Report: `[Email Digest Notice] SENDER_EMAIL or GMAIL_APP_PASSWORD not set in .env. Email dispatch skipped.`
   - Point the user to [`digest_preview.html`](digest_preview.html) to view the rendered HTML email locally in their browser.

3. **Report Database Stats:**
   - Total tracked seen jobs in `seen_jobs.db`.
   - New high-match roles scored today.
