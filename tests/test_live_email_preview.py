import os
import pytest
from pathlib import Path

from scripts.preview_live_digest import generate_live_preview


@pytest.mark.skipif(
    os.getenv("RUN_LIVE_PIPELINE_TEST") != "1",
    reason="Live pipeline preview test skipped unless RUN_LIVE_PIPELINE_TEST=1",
)
def test_live_email_preview(tmp_path: Path):
    output_file = tmp_path / "live_digest_preview.html"
    preview_path = generate_live_preview(
        limit=10,
        min_score=7,
        output_path=output_file,
        open_browser=False,
    )

    assert preview_path.exists()
    content = preview_path.read_text(encoding="utf-8")
    assert "<!DOCTYPE html>" in content
    assert "JobScout-AI Daily Digest" in content
