# 🎯 JobScout-AI

[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-blue.svg?logo=python&logoColor=white)](https://www.python.org/)
[![Google Gemini](https://img.shields.io/badge/LLM-Google%20Gemini-orange.svg?logo=google&logoColor=white)](https://aistudio.google.com/)
[![SQLite](https://img.shields.io/badge/Database-SQLite-003B57.svg?logo=sqlite&logoColor=white)](https://www.sqlite.org/)
[![GitHub Actions](https://img.shields.io/badge/Automated-GitHub%20Actions-2088FF.svg?logo=githubactions&logoColor=white)](https://github.com/features/actions)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

> **Automated daily job discovery and resume-matching pipeline powered by Google Gemini, Python, SQLite, and GitHub Actions.**

JobScout-AI discovers entry-level, fresher, and internship roles across multiple job boards and ATS portals, pre-filters them by location, function, and seniority, deduplicates candidates against an SQLite database, scores unseen jobs against your resume using batched Gemini LLM evaluations, and dispatches a clean, styled HTML email digest every morning via Gmail SMTP.

---

## 📋 Table of Contents

- [📋 User Setup Checklist](#-user-setup-checklist)
- [🌟 Project Overview & Architecture](#-project-overview--architecture)
- [💻 Cloning & Local Environment Setup](#-cloning--local-environment-setup)
- [⚙️ Configuration & Environment Variables (`.env`)](#️-configuration--environment-variables-env)
  - [Environment Variable Reference Table](#environment-variable-reference-table)
  - [How to Obtain API Keys & Credentials](#how-to-obtain-api-keys--credentials)
- [🚀 Running Locally & Testing](#-running-locally--testing)
  - [Running the Main Pipeline (`main.py`)](#running-the-main-pipeline-mainpy)
  - [Testing the Email Dispatcher (`emailer.py`)](#testing-the-email-dispatcher-emailerpy)
  - [Running the Test Suite (`pytest`)](#running-the-test-suite-pytest)
- [🤖 Setting Up Automated Daily Runs via GitHub Actions](#-setting-up-automated-daily-runs-via-github-actions)
  - [Workflow Details](#workflow-details)
  - [Adding Repository Secrets](#adding-repository-secrets)
  - [Enabling Workflow Write Permissions](#enabling-workflow-write-permissions)
  - [Triggering a Manual Test Run](#triggering-a-manual-test-run)
  - [Operational Caveats & Best Practices](#operational-caveats--best-practices)
- [📜 License](#-license)

---

## 📋 User Setup Checklist

> [!TIP]
> **⚡ Interactive Web Checklist Available:**
> Open or double-click **[`checklist.html`](checklist.html)** in your browser for an interactive checklist where you can click to tick/untick steps, watch the progress bar update in real time, and auto-save your progress!

Follow this checklist to get JobScout-AI configured, tested locally, and automated in GitHub Actions:

### 🛠️ Phase 1: Local Environment
- [ ] **Clone repository**: Clone `JobScout-AI` and navigate into the root directory.
- [ ] **Create virtual environment**: Run `python -m venv .venv` and activate it.
- [ ] **Install dependencies**: Run `pip install -r requirements.txt`.
- [ ] **Initialize `.env`**: Copy `.env.example` to `.env`.
- [ ] **Add your resume**: Place `resume.pdf` in the project root (or set `RESUME_TEXT` in `.env`).

### 🔑 Phase 2: Credentials & Keys
- [ ] **Google Gemini API Key**: Get key from [Google AI Studio](https://aistudio.google.com/) and set `GEMINI_API_KEY`.
- [ ] **RapidAPI JSearch Key**: Subscribe to the free plan on [RapidAPI JSearch](https://rapidapi.com/letscrape-6bRBa3qguO5/api/jsearch) and set `RAPIDAPI_KEY`.
- [ ] **Gmail App Password**: Enable 2-Step Verification and generate a 16-character App Password at [Google App Passwords](https://myaccount.google.com/apppasswords).
- [ ] **SMTP Config**: Fill `SENDER_EMAIL`, `GMAIL_APP_PASSWORD`, and `RECIPIENT_EMAIL` in `.env`.

### 🧪 Phase 3: Local Verification
- [ ] **Run test suite**: Execute `pytest -v` (all 18 tests should pass).
- [ ] **Verify SMTP**: Run `python emailer.py --verify-smtp` to confirm Gmail authentication.
- [ ] **Run sample pipeline test**: Run `python main.py --sample-test --dry-run` to test scoring and filtering offline.
- [ ] **(Optional) Send test email**: Run `python emailer.py --send` to receive a sample digest in your inbox.

### 🤖 Phase 4: GitHub Actions Cloud Automation
- [ ] **Add Repository Secrets**: Add the 9 required secrets in GitHub (`Settings -> Secrets and variables -> Actions`).
- [ ] **Enable Write Permissions**: Set **Workflow permissions** to **Read and write permissions** in `Settings -> Actions -> General`.
- [ ] **Manual Workflow Run**: Go to the **Actions** tab $\rightarrow$ **Daily Job Discovery & Resume Matching** $\rightarrow$ **Run workflow**.
- [ ] **Verify Inbox**: Confirm delivery of the daily digest email and check that `seen_jobs.db` was committed back to the repository.

---

## 🌟 Project Overview & Architecture

JobScout-AI automates the entire job search lifecycle for early-career technologists (graduating batches, freshers, and junior engineers with 0–2 years of experience):

```
┌────────────────────────────────────────────────────────────────────────────────────────┐
│                               1. 🌐 Multi-Source Ingestion                             │
│   • JSearch (RapidAPI)   • Remotive API   • Remote OK API   • Greenhouse & Lever ATS   │
│   • SerpApi Google Jobs (Optional secondary source)                                    │
└───────────────────────────────────────────┬────────────────────────────────────────────┘
                                            │
                                            ▼
┌────────────────────────────────────────────────────────────────────────────────────────┐
│                             2. 🔍 Deterministic Pre-Filtering                          │
│   • Location: Target Hubs (Hyderabad, Bengaluru, Mumbai, Pune, Chennai), Remote,      │
│     Worldwide, and India-wide roles.                                                   │
│   • Function: Discards non-tech titles (sales, HR, marketing, telecaller) unless      │
│     overridden by engineering/data/AI terms.                                           │
│   • Seniority: Excludes Senior/Lead/Manager/Architect roles and 3+ years reqs;        │
│     preserves intern, fresher, GET, trainee, SDE-1, and 0-2 yrs roles.                 │
└───────────────────────────────────────────┬────────────────────────────────────────────┘
                                            │
                                            ▼
┌────────────────────────────────────────────────────────────────────────────────────────┐
│                             3. 🗄️ SQLite Deduplication                                 │
│   • Checks URL, title, and company against seen_jobs.db                                │
│   • Skips previously evaluated jobs to conserve API quotas and prevent duplicate emails│
└───────────────────────────────────────────┬────────────────────────────────────────────┘
                                            │
                                            ▼
┌────────────────────────────────────────────────────────────────────────────────────────┐
│                     4. 🧠 Resilient Gemini Prompt-Batched Scoring                      │
│   • Cleans HTML & trims descriptions to ~1,600 chars of high-signal requirements       │
│   • Batches 5 jobs per Gemini API request using Pydantic structured JSON schemas       │
│   • Primary model (e.g. gemini-3.8-flash) ──> Fallbacks (e.g. gemini-3.5-flash)       │
│     ──> Single-job fallback ──> Offline heuristic scoring                              │
│   • Fast failover on daily quota exhaustion (429 RESOURCE_EXHAUSTED / PerDay)          │
└───────────────────────────────────────────┬────────────────────────────────────────────┘
                                            │
                                            ▼
┌────────────────────────────────────────────────────────────────────────────────────────┐
│                          5. 📬 Digest & Database Persistence                           │
│   • Records evaluated jobs and scores (1-10) in SQLite (seen_jobs.db)                  │
│   • Generates responsive HTML + plain-text daily email digest via Gmail SMTP           │
│   • Categorizes top roles (score >= 7) into 4 clusters:                                │
│     1) AI / ML / GenAI  2) Data Science & Analytics  3) Backend / SWE  4) Data & Cloud │
└────────────────────────────────────────────────────────────────────────────────────────┘
```

---

## 💻 Cloning & Local Environment Setup

### 1. Clone the Repository

```bash
git clone https://github.com/<your-username>/JobScout-AI.git
cd JobScout-AI
```

### 2. Create and Activate a Python Virtual Environment

JobScout-AI requires **Python 3.10+** (Python 3.11 is recommended).

**On Windows (PowerShell):**
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```
*(If PowerShell blocks script execution, run `Set-ExecutionPolicy -ExecutionPolicy RemoteSigned -Scope CurrentUser` once).*

**On Windows (Command Prompt):**
```cmd
python -m venv .venv
.\.venv\Scripts\activate.bat
```

**On macOS / Linux (bash/zsh):**
```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 3. Install Dependencies

```bash
python -m pip install --upgrade pip
pip install -r requirements.txt
```

### 4. Create Your `.env` File

Copy the template file `.env.example` to create your local `.env`:

**Windows (PowerShell):**
```powershell
Copy-Item .env.example .env
```

**macOS / Linux:**
```bash
cp .env.example .env
```

> [!NOTE]
> Both `.env` and `resume.pdf` are included in `.gitignore` by default to keep your credentials and personal information private.

### 5. Add Your Resume

JobScout-AI's resume text extractor (`scorer.extract_resume_text()`) looks for candidate information in the following three-tier priority order:
1. **📄 Local PDF file (`resume.pdf`)**: Place your resume PDF in the root of the project as `resume.pdf` (or point `RESUME_PATH` in `.env` to its path). PyMuPDF will automatically parse its text.
2. **📝 `RESUME_TEXT` environment variable**: If `resume.pdf` does not exist on disk, the pipeline checks for a plain-text summary in `RESUME_TEXT` (defined in `.env` or passed via GitHub Secrets).
3. **⚙️ Built-in `CANDIDATE_PROFILE` fallback**: If neither the PDF file nor `RESUME_TEXT` is found, the pipeline falls back to the default profile defined in `config.py` (B.Tech CSE AI/ML, 2027 graduate with Python, FastAPI, LangChain, and SQL skills).

---

## ⚙️ Configuration & Environment Variables (`.env`)

### Environment Variable Reference Table

| Variable | Required? | Default in `config.py` | Description |
| :--- | :---: | :--- | :--- |
| `GEMINI_API_KEY` | **Yes** (for AI scoring) | `""` | Google Gemini API key from Google AI Studio. |
| `GEMINI_MODEL` | No | `gemini-3.8-flash` | Primary Gemini model identifier for scoring. |
| `GEMINI_FALLBACK_MODELS` | No | `gemini-3.5-flash` | Comma-separated secondary models used on 503 errors or daily quota limits. |
| `RAPIDAPI_KEY` | **Yes** (for JSearch) | `""` | RapidAPI key subscribed to the JSearch API. |
| `JSEARCH_DATE_POSTED` | No | `week` | Time filter for JSearch API (`today`, `3days`, `week`, `month`, `all`). |
| `SERPAPI_KEY` | No (Optional) | `""` | SerpApi key for Google Jobs searches (leave empty if unused). |
| `GREENHOUSE_COMPANY_SLUGS` | No | `postman,razorpay,cred,swiggy,groww,atlan` | Comma-separated Greenhouse job board tokens. |
| `LEVER_COMPANY_SLUGS` | No | `browserstack,hotstar,atlan` | Comma-separated Lever job board tokens. |
| `SENDER_EMAIL` | **Yes** (for email digest) | `""` | Gmail address used to dispatch notifications. |
| `GMAIL_APP_PASSWORD` | **Yes** (for email digest) | `""` | 16-character Google App Password (not your Gmail login password). |
| `RECIPIENT_EMAIL` | **Yes** (for email digest) | `""` | Destination email address where digest is delivered. |
| `SMTP_HOST` | No | `smtp.gmail.com` | SMTP relay server host. |
| `SMTP_PORT` | No | `587` | SMTP port (STARTTLS). |
| `DB_PATH` | No | `seen_jobs.db` | Path to SQLite database relative to project root. |
| `RESUME_PATH` | No | `resume.pdf` | Path to candidate resume PDF relative to project root. |
| `RESUME_TEXT` | No | `""` | Plain-text resume fallback when PDF file is not present. |

---

### How to Obtain API Keys & Credentials

#### 1. 🧠 Google Gemini API (`GEMINI_API_KEY`, `GEMINI_MODEL`, `GEMINI_FALLBACK_MODELS`)
1. Go to [Google AI Studio](https://aistudio.google.com/).
2. Sign in with your Google account and click **Get API key** $\rightarrow$ **Create API key**.
3. Copy the generated key and set it as `GEMINI_API_KEY` in your `.env`.
4. **Model Selection & Quotas**:
   - `GEMINI_MODEL="gemini-3.8-flash"` (or `gemini-2.5-flash`).
   - `GEMINI_FALLBACK_MODELS="gemini-3.5-flash,gemini-2.5-flash"`: If the primary model experiences transient `503 Service Unavailable` errors or hits daily rate limits (`RESOURCE_EXHAUSTED` / `PerDay`), JobScout-AI automatically fails over to these models before resorting to offline heuristic scoring.
   - Synchronous prompt batching (5 jobs per request) ensures a run evaluating 30 candidate jobs consumes only ~6 Gemini API calls, keeping you well within free-tier daily quotas.

#### 2. ⚡ RapidAPI / JSearch API (`RAPIDAPI_KEY`, `JSEARCH_DATE_POSTED`)
1. Create a free account at [RapidAPI](https://rapidapi.com/).
2. Navigate to the [JSearch API page on RapidAPI](https://rapidapi.com/letscrape-6bRBa3qguO5/api/jsearch).
3. Click **Subscribe to Test** and select the **Basic (Free)** plan (includes **200 requests/month** at zero cost).
4. In the API documentation or Endpoints tab, copy the value of `X-RapidAPI-Key` and paste it as `RAPIDAPI_KEY` in `.env`.
5. **Configuring `JSEARCH_DATE_POSTED`**:
   - Accepts: `today`, `3days`, `week`, `month`, or `all`.
   - Recommended: `"week"` or `"3days"`.
   - **Monthly Quota Budgeting**: JobScout-AI runs 6 concise queries per pipeline execution. At 1 run per day $\times$ 6 queries = **180 requests/month**, staying safely inside the 200/month free tier. Avoid running full queries multiple times a day or setting `num_pages > 1` on the free tier.

#### 3. 🔍 SerpApi Google Jobs (`SERPAPI_KEY`) &mdash; Optional
1. If you wish to query Google Jobs through SerpApi as a secondary source, sign up at [SerpApi](https://serpapi.com/) (includes 100 free searches/month).
2. Copy your API Key and paste it into `SERPAPI_KEY`.
3. If you do not wish to use SerpApi, leave it blank (`SERPAPI_KEY=""`). JobScout-AI gracefully skips SerpApi if the key is empty.

#### 4. ✉️ Gmail SMTP Setup (`SENDER_EMAIL`, `GMAIL_APP_PASSWORD`, `RECIPIENT_EMAIL`)
To allow JobScout-AI to send formatted emails through Google's SMTP servers:
1. Ensure **2-Step Verification** is turned ON for your Google account:
   - Go to [Google Account Security](https://myaccount.google.com/security).
2. Generate an **App Password**:
   - Visit [Google App Passwords](https://myaccount.google.com/apppasswords).
   - Give the app a name (e.g. `JobScout-AI`) and click **Create**.
   - Copy the 16-character generated code (e.g., `abcd efgh ijkl mnop`).
3. Set your `.env` variables:
   ```ini
   SENDER_EMAIL="your.email@gmail.com"
   GMAIL_APP_PASSWORD="abcd efgh ijkl mnop"
   RECIPIENT_EMAIL="your.email@gmail.com"
   ```
   *(Note: You can use spaces or omit spaces in the app password; Python's `smtplib` handles either format).*

> [!CAUTION]
> Never use your personal Gmail login password. Gmail SMTP strictly requires a 16-character App Password when 2-Step Verification is active.

#### 5. 🏢 Direct ATS Slugs (`GREENHOUSE_COMPANY_SLUGS`, `LEVER_COMPANY_SLUGS`)
JobScout-AI scrapes public JSON feeds from Greenhouse and Lever directly without requiring any API keys.
- **Greenhouse**: When you visit a company's job board at `https://boards.greenhouse.io/<company_slug>`, the last segment is the slug. For example, for `https://boards.greenhouse.io/postman`, the slug is `postman`.
- **Lever**: When you visit `https://jobs.lever.co/<company_slug>`, the slug is the identifier. For example, `https://jobs.lever.co/browserstack` uses `browserstack`.
- Provide comma-separated lists in `.env` to track companies of interest.

---

## 🚀 Running Locally & Testing

### Running the Main Pipeline (`main.py`)

The primary entry point is `main.py`. It accepts the following command-line flags:

```bash
python main.py [OPTIONS]
```

| Flag | Type | Default | Description |
| :--- | :---: | :---: | :--- |
| `--limit` | integer | `30` | Maximum number of candidate jobs to evaluate and score in this run. |
| `--min-score` | integer | `7` | Minimum score threshold (1–10) required for a job to qualify for email alerts. |
| `--dry-run` | flag | `False` | Executes full scoring without saving evaluated jobs to `seen_jobs.db` or mutating records. |
| `--sample-test` | flag | `False` | Runs the pipeline offline with mock jobs across all 4 target clusters (bypasses live API calls). |
| `--send-email` | flag | `False` | Forces sending the email digest to `RECIPIENT_EMAIL` (also sent automatically if new high matches are found during non-dry runs). |

#### Example Commands

1. **Verify offline end-to-end flow with sample jobs (Safe test, no API usage):**
   ```bash
   python main.py --sample-test --dry-run
   ```

2. **Run live discovery with custom limit and score threshold:**
   ```bash
   python main.py --limit 20 --min-score 8
   ```

3. **Dry-run live discovery (scrapes & scores live jobs without writing to database):**
   ```bash
   python main.py --limit 10 --dry-run
   ```

4. **Run live discovery and dispatch digest email immediately:**
   ```bash
   python main.py --send-email
   ```

---

### Testing the Email Dispatcher (`emailer.py`)

`emailer.py` can be invoked independently to test SMTP connectivity, verify email credentials, or preview the HTML template without running a full job search.

```bash
python emailer.py [OPTIONS]
```

| Flag | Type | Default | Description |
| :--- | :---: | :---: | :--- |
| `--dry-run` | flag | `True` | Previews the rendered digest HTML and tests configuration without dispatching an email. |
| `--send` | flag | `False` | Sends the test email to `RECIPIENT_EMAIL`. |
| `--verify-smtp` | flag | `False` | Tests live authentication against Gmail SMTP servers without sending an email. |
| `--min-score` | integer | `7` | Score cutoff for jobs loaded from `seen_jobs.db` (falls back to sample jobs if DB is empty). |

#### Example Commands

1. **Test Gmail SMTP connection & credentials:**
   ```bash
   python emailer.py --verify-smtp
   ```

2. **Send a live test email digest to your inbox:**
   ```bash
   python emailer.py --send
   ```

3. **Preview HTML email generation locally:**
   ```bash
   python emailer.py --dry-run
   ```

---

### Running the Test Suite (`pytest`)

JobScout-AI includes 18 unit tests covering HTML cleaning, resume text extraction, seniority filtering, location rules, non-target role rejection, database deduplication, prompt batch chunking, dynamic email rendering, and Gemini quota error handling.

Run tests using pytest in your activated virtual environment:

```bash
python -m pytest -v
```

Expected output:
```text
============================= test session starts ==============================
collected 18 items

tests/test_emailer.py::TestEmailer::test_group_and_sort_jobs PASSED      [  5%]
tests/test_emailer.py::TestEmailer::test_render_email_html PASSED        [ 11%]
tests/test_emailer.py::TestEmailer::test_render_email_html_dynamic_model_and_safe_urls PASSED [ 16%]
tests/test_emailer.py::TestEmailer::test_verify_smtp_empty_credentials PASSED [ 22%]
tests/test_pipeline.py::TestJobScoutPipeline::test_classify_gemini_daily_quota_error PASSED [ 27%]
tests/test_pipeline.py::TestJobScoutPipeline::test_clean_html PASSED     [ 33%]
tests/test_pipeline.py::TestJobScoutPipeline::test_database_deduplication PASSED [ 38%]
tests/test_pipeline.py::TestJobScoutPipeline::test_database_scoring_save PASSED [ 44%]
tests/test_pipeline.py::TestJobScoutPipeline::test_job_posting_model PASSED [ 50%]
tests/test_pipeline.py::TestJobScoutPipeline::test_location_filter PASSED [ 55%]
tests/test_pipeline.py::TestJobScoutPipeline::test_non_target_role_filtering_and_heuristic_other PASSED [ 61%]
tests/test_pipeline.py::TestJobScoutPipeline::test_pydantic_schema_and_heuristic_scorer PASSED [ 66%]
tests/test_pipeline.py::TestJobScoutPipeline::test_resume_text_secret_fallback PASSED [ 72%]
tests/test_pipeline.py::TestJobScoutPipeline::test_role_cluster_matching PASSED [ 77%]
tests/test_pipeline.py::TestJobScoutPipeline::test_score_jobs_in_batches_offline_and_chunking PASSED [ 83%]
tests/test_pipeline.py::TestJobScoutPipeline::test_seniority_filter_exclusions PASSED [ 88%]
tests/test_pipeline.py::TestJobScoutPipeline::test_seniority_filter_inclusions PASSED [ 94%]
tests/test_pipeline.py::TestJobScoutPipeline::test_trim_job_description PASSED [100%]

============================= 18 passed in 1.02s ===============================
```

---

## 🤖 Setting Up Automated Daily Runs via GitHub Actions

JobScout-AI is configured to run automatically in the cloud every day via GitHub Actions.

### Workflow Details

The workflow is defined in `.github/workflows/daily_jobs.yml`:
- **⏰ Schedule**: Runs automatically at `03:30 UTC` daily (**9:00 AM IST**).
- **🔘 Manual Trigger**: Supports on-demand execution via `workflow_dispatch`.
- **💻 Environment**: Runs on `ubuntu-latest` with Python 3.11 (`actions/checkout@v6` and `actions/setup-python@v6`).
- **💾 Database Persistence**: After running `python main.py --send-email`, the workflow checks if `seen_jobs.db` was modified. If new jobs were scored, it automatically commits and pushes the updated SQLite database back to the repo with commit message `chore(db): update seen_jobs.db [skip ci]`.

---

### Adding Repository Secrets

To allow GitHub Actions to query APIs and send emails, add your environment variables as **Repository Secrets**:

1. On GitHub, navigate to your repository.
2. Click **Settings** $\rightarrow$ **Secrets and variables** (in the left sidebar) $\rightarrow$ **Actions**.
3. Under **Repository secrets**, click **New repository secret** for each variable below:

| Secret Name | Example Value (Do NOT include surrounding quotes) | Notes |
| :--- | :--- | :--- |
| `GEMINI_API_KEY` | `AIzaSyD...` | Your Google AI Studio API key. |
| `GEMINI_MODEL` | `gemini-3.8-flash` | Primary Gemini model. |
| `GEMINI_FALLBACK_MODELS` | `gemini-3.5-flash` | Comma-separated fallback models. |
| `RAPIDAPI_KEY` | `839ab7c...` | Your RapidAPI key for JSearch. |
| `JSEARCH_DATE_POSTED` | `week` | Date range (`today`, `3days`, `week`, `month`, `all`). |
| `SENDER_EMAIL` | `youremail@gmail.com` | Dispatcher Gmail address. |
| `GMAIL_APP_PASSWORD` | `abcd efgh ijkl mnop` | 16-character Google App Password. |
| `RECIPIENT_EMAIL` | `youremail@gmail.com` | Destination inbox for the digest. |
| `RESUME_TEXT` | `B.Tech CSE (AI & ML) 2027 graduate...` | Plain text resume summary so GitHub Actions can score jobs without needing `resume.pdf`. |

> [!WARNING]
> **Do not include quotation marks (`"` or `'`)** in GitHub Secret values. Paste the raw string directly into the value field. Adding quotes causes the secret to be read with literal quote characters.

> [!IMPORTANT]
> **Repository Secrets vs. Environment Secrets**: Be sure to add these under **Repository secrets**, not **Environment secrets**. The workflow file runs at the repository level without an `environment:` declaration. If you put secrets in an Environment (e.g. `production`), the workflow will not be able to access them.

---

### Enabling Workflow Write Permissions

Because the workflow commits and pushes updates to `seen_jobs.db`, the default `GITHUB_TOKEN` must have write permissions:

1. In your GitHub repository, navigate to **Settings** $\rightarrow$ **Actions** $\rightarrow$ **General**.
2. Scroll down to **Workflow permissions**.
3. Select **Read and write permissions**.
4. Check **Allow GitHub Actions to approve pull requests** (optional, recommended).
5. Click **Save**.

*(If this is not enabled, the workflow step `Commit and push seen_jobs.db updates` will fail with an HTTP 403 error during `git push`).*

---

### Triggering a Manual Test Run

Once secrets and permissions are configured, test the workflow immediately:

1. Click on the **Actions** tab in your repository.
2. Under "All workflows" on the left, click **Daily Job Discovery & Resume Matching**.
3. Click the **Run workflow** dropdown on the right.
4. Select the `main` branch and click the green **Run workflow** button.
5. Watch the real-time execution logs and check your inbox for the daily digest email!

---

### Operational Caveats & Best Practices

1. **🔄 Pull Database Updates Locally (`git pull --rebase`):**
   - Because GitHub Actions automatically commits `seen_jobs.db` back to `main` after each run, remember to pull remote changes before making local edits:
     ```bash
     git pull --rebase origin main
     ```
   - This ensures your local database remains synchronized with the cloud run, preventing merge conflicts on binary SQLite files.

2. **📊 Managing JSearch Monthly Free Quota:**
   - RapidAPI's free plan allows **200 requests/month**.
   - With 6 daily queries $\times$ 30 days = 180 requests/month, the schedule is designed to stay within quota.
   - If you trigger manual workflow runs repeatedly or increase queries in `config.py`, monitor your usage at [RapidAPI Developer Dashboard](https://rapidapi.com/developer/dashboard) to avoid hitting request limits.

3. **⏰ GitHub Actions 60-Day Inactivity Rule:**
   - GitHub automatically pauses scheduled cron workflows for repositories that have had no code commits or repository activity for 60 consecutive days.
   - If your daily emails stop arriving after a few months, check the Actions tab. GitHub displays a banner allowing you to re-enable scheduled runs with a single click.

---

## 📜 License

This project is licensed under the MIT License. Feel free to modify and adapt it for your own job search!
