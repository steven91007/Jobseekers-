"""Upload one cover-letter PDF to the company's Drive folder and print its link (the daily pipeline's own uploader).

    python3 tools/cv-dashboard/scripts/upload_letter.py <company> <pdf>
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / ".claude" / "skills" / "daily-job-tracker" / "scripts"))
import drive_upload  # noqa: E402

print(drive_upload.upload_application(sys.argv[1], None, sys.argv[2])["cover_letter"] or "")
