import argparse
import os
import sys
import tempfile
import time
import webbrowser
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

# Ensure project root is importable when invoked as `python scripts/preview_live_digest.py`
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import emailer
import main
from config import RECIPIENT_EMAIL
from emailer import group_and_sort_jobs, render_email_html


def generate_live_preview(
    limit: int = 30,
    min_score: int = 7,
    output_path: Optional[Path] = None,
    open_browser: Optional[bool] = None,
) -> Path:
    """
    Run the live JobScout-AI pipeline (dry_run=True, sample_test=False, send_email=True),
    intercept send_digest_email to capture the exact rendered HTML using group_and_sort_jobs()
    and render_email_html(), write it to a temporary HTML file, and optionally open in browser.
    """
    start_dt = datetime.now()
    start_ts = time.perf_counter()
    print(f"[Live Preview] Start time: {start_dt.strftime('%Y-%m-%d %H:%M:%S')}", flush=True)

    captured: Dict[str, Optional[str]] = {"html": None}

    orig_emailer_send = emailer.send_digest_email
    has_main_send = hasattr(main, "send_digest_email")
    orig_main_send = getattr(main, "send_digest_email", None)

    def preview_send_digest_email(
        jobs: List[Dict[str, Any]],
        sender_email: str = emailer.SENDER_EMAIL,
        app_password: str = emailer.GMAIL_APP_PASSWORD,
        recipient_email: str = RECIPIENT_EMAIL,
        smtp_host: str = emailer.SMTP_HOST,
        smtp_port: int = emailer.SMTP_PORT,
        min_score: int = min_score,
        dry_run: bool = False,
        fte_evaluated_count: Optional[int] = None,
    ) -> bool:
        grouped = group_and_sort_jobs(jobs, min_score=min_score)
        captured["html"] = render_email_html(
            grouped,
            recipient_email=recipient_email,
            min_score=min_score,
            fte_evaluated_count=fte_evaluated_count,
        )
        return True

    emailer.send_digest_email = preview_send_digest_email
    if has_main_send:
        main.send_digest_email = preview_send_digest_email

    try:
        main.run_pipeline(
            limit=limit,
            min_score=min_score,
            dry_run=True,
            sample_test=False,
            send_email=True,
        )
    finally:
        emailer.send_digest_email = orig_emailer_send
        if has_main_send:
            main.send_digest_email = orig_main_send

    html_output = captured["html"]
    if html_output is None:
        empty_grouped = group_and_sort_jobs([], min_score=min_score)
        html_output = render_email_html(
            empty_grouped,
            recipient_email=RECIPIENT_EMAIL,
            min_score=min_score,
        )

    if output_path is not None:
        target_path = Path(output_path)
        target_path.parent.mkdir(parents=True, exist_ok=True)
        target_path.write_text(html_output, encoding="utf-8")
    else:
        with tempfile.NamedTemporaryFile(
            mode="w",
            delete=False,
            suffix=".html",
            encoding="utf-8",
        ) as tmp_file:
            tmp_file.write(html_output)
            target_path = Path(tmp_file.name)

    full_path = target_path.resolve()
    end_dt = datetime.now()
    elapsed = time.perf_counter() - start_ts
    print(f"\n[Live Preview] Rendered HTML digest written to: {full_path}", flush=True)
    print(
        f"[Live Preview] End time:   {end_dt.strftime('%Y-%m-%d %H:%M:%S')} "
        f"| Time taken: {elapsed:.2f}s",
        flush=True,
    )

    should_open = (
        open_browser
        if open_browser is not None
        else os.getenv("OPEN_PREVIEW", "1") != "0"
    )
    if should_open:
        webbrowser.open(full_path.as_uri())

    return full_path


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description="Run live JobScout-AI pipeline in dry-run mode and preview rendered HTML digest."
    )
    parser.add_argument("--limit", type=int, default=30, help="Max unseen candidates to score (default: 30)")
    parser.add_argument("--min-score", type=int, default=7, help="Minimum score threshold (default: 7)")
    parser.add_argument("--no-open", action="store_true", help="Do not open preview in web browser")
    args = parser.parse_args()

    generate_live_preview(
        limit=args.limit,
        min_score=args.min_score,
        open_browser=False if args.no_open else None,
    )
