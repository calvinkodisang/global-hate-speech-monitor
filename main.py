import os, re, sqlite3, ipaddress, socket, time
from datetime import datetime, timezone
from urllib.parse import urlparse
from urllib.request import Request, urlopen
from urllib.error import URLError, HTTPError
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, HttpUrl

DB = os.getenv("DATABASE_PATH", "monitor.db")
AGENT = "GlobalHateSpeechMonitor/0.1 (public-interest research; contact: admin@example.org)"
app = FastAPI(title="Global Hate Speech Monitor", version="0.1.0")
app.mount("/static", StaticFiles(directory="static"), name="static")

# Small demonstration rules only. Matches are candidates for human review, not verdicts.
RULES = [
    re.compile(r"\b(?:all|every)\s+(?:members of\s+)?(?:group|race|religion)\s+(?:are|should be)\s+(?:vermin|subhuman)\b", re.I),
    re.compile(r"\b(?:kill|exterminate|wipe out)\s+(?:all\s+)?(?:members of\s+)?(?:that\s+)?(?:group|race|religion)\b", re.I),
    re.compile(r"\b(?:racial|religious)\s+purity\b", re.I),
]

def db():
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    con.execute("""CREATE TABLE IF NOT EXISTS pages(
        id INTEGER PRIMARY KEY, url TEXT UNIQUE, title TEXT, checked_at TEXT,
        status TEXT, candidate_count INTEGER)""")
    con.execute("""CREATE TABLE IF NOT EXISTS detections(
        id INTEGER PRIMARY KEY, page_url TEXT, phrase TEXT, review_status TEXT DEFAULT 'needs_review',
        created_at TEXT)""")
    con.commit()
    return con

def validate_public_host(url):
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ValueError("Enter a valid public HTTP or HTTPS URL.")
    if parsed.username or parsed.password:
        raise ValueError("URLs containing login credentials are not supported.")
    try:
        addresses = socket.getaddrinfo(parsed.hostname, parsed.port or (443 if parsed.scheme == "https" else 80))
        for item in addresses:
            ip = ipaddress.ip_address(item[4][0])
            if not ip.is_global:
                raise ValueError("Private or local network addresses cannot be scanned.")
    except socket.gaierror:
        raise ValueError("The website hostname could not be resolved.")

def allowed_by_robots(url):
    from urllib.robotparser import RobotFileParser
    p = urlparse(url)
    robots_url = f"{p.scheme}://{p.netloc}/robots.txt"
    rp = RobotFileParser()
    rp.set_url(robots_url)
    req = Request(robots_url, headers={"User-Agent": AGENT})
    with urlopen(req, timeout=8) as response:
        rp.parse(response.read(200000).decode("utf-8", "ignore").splitlines())
    return rp.can_fetch(AGENT, url)

def fetch(url):
    validate_public_host(url)
    if not allowed_by_robots(url):
        raise PermissionError("robots.txt disallows crawling, or could not be checked. Scan skipped.")
    req = Request(url, headers={"User-Agent": AGENT})
    with urlopen(req, timeout=12) as response:
        if "text/html" not in response.headers.get("Content-Type", "").lower():
            raise ValueError("Only public HTML pages are supported.")
        html = response.read(1_000_000).decode("utf-8", "ignore")
    title_match = re.search(r"<title[^>]*>(.*?)</title>", html, re.I | re.S)
    title = re.sub(r"\s+", " ", title_match.group(1)).strip() if title_match else url
    # Remove non-visible/script content before a simple text extraction.
    html = re.sub(r"<(script|style|noscript)[^>]*>.*?</\1>", " ", html, flags=re.I | re.S)
    text = re.sub(r"<[^>]+>", " ", html)
    text = re.sub(r"\s+", " ", text).strip()
    return title[:250], text[:300000]

class ScanInput(BaseModel):
    url: HttpUrl

@app.get("/")
def home():
    return FileResponse("static/index.html")

@app.get("/health")
def health():
    return {"status": "ok"}

@app.get("/api/summary")
def summary():
    con = db()
    return {
        "pages_checked": con.execute("SELECT COUNT(*) n FROM pages").fetchone()["n"],
        "candidate_detections": con.execute("SELECT COUNT(*) n FROM detections").fetchone()["n"],
        "awaiting_review": con.execute("SELECT COUNT(*) n FROM detections WHERE review_status='needs_review'").fetchone()["n"]
    }

@app.get("/api/pages")
def pages():
    con = db()
    return [dict(r) for r in con.execute("SELECT url,title,checked_at,status,candidate_count FROM pages ORDER BY id DESC LIMIT 100")]

@app.get("/api/detections")
def detections():
    con = db()
    return [dict(r) for r in con.execute("SELECT page_url,phrase,review_status,created_at FROM detections ORDER BY id DESC LIMIT 100")]

@app.post("/api/scan")
def scan(data: ScanInput):
    url = str(data.url)
    try:
        title, body = fetch(url)
    except PermissionError as e:
        raise HTTPException(403, str(e))
    except (ValueError, URLError, HTTPError, TimeoutError) as e:
        raise HTTPException(400, str(e))
    matches = []
    for rule in RULES:
        matches.extend(m.group(0)[:200] for m in rule.finditer(body))
    now = datetime.now(timezone.utc).isoformat()
    con = db()
    con.execute("""INSERT INTO pages(url,title,checked_at,status,candidate_count) VALUES(?,?,?,?,?)
        ON CONFLICT(url) DO UPDATE SET title=excluded.title,checked_at=excluded.checked_at,
        status=excluded.status,candidate_count=excluded.candidate_count""",
        (url, title, now, "checked", len(matches)))
    con.execute("DELETE FROM detections WHERE page_url=?", (url,))
    for phrase in matches:
        con.execute("INSERT INTO detections(page_url,phrase,created_at) VALUES(?,?,?)", (url, phrase, now))
    con.commit()
    con.close()
    time.sleep(1)
    return {"url": url, "title": title, "candidate_detections": len(matches),
            "notice": "Potential matches only. Human contextual review is required."}
