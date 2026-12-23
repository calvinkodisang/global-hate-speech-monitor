# Global Hate Speech Monitor

A small public-web monitoring MVP. It provides a dashboard and a manually triggered, single-page scanner.

## What it does
- Scans one publicly accessible HTML page at a time.
- Checks `robots.txt` and skips a page if crawling is disallowed or the robots file cannot be checked.
- Stores scan metadata and candidate text matches in SQLite.
- Labels every match as a potential detection requiring human contextual review.

## Important limitations
- This is **not** a global crawler and does not crawl every website.
- The starter detection rules are deliberately tiny demonstration patterns, not a validated classifier and not multilingual.
- A keyword match is not proof of hate speech. News reporting, research, satire, counterspeech and quotations require contextual review.
- It does not access login-only pages, paywalls or restricted content.
- Before public or large-scale use, add a tested contextual classifier, human review workflow, domain allowlist, abuse controls, retention policy, privacy review and legal review.

## Run locally
```bash
python -m venv .venv
# Windows: .venv\\Scripts\\activate
# macOS/Linux:
source .venv/bin/activate
pip install -r requirements.txt
uvicorn main:app --reload
```
Open http://127.0.0.1:8000

## Deploy on Render
The included `render.yaml` is a starter Blueprint. The service uses a local SQLite database, so data may not persist across restarts/redeploys on an ephemeral filesystem. For production, attach persistent storage or migrate to managed PostgreSQL before relying on stored results.
