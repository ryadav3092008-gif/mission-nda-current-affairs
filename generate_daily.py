"""Fetch RSS headlines and generate a source-grounded bilingual NDA digest with Gemini.
Requires GEMINI_API_KEY in the environment (never commit the key)."""
import os, json, re, urllib.request, urllib.error
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
import feedparser

FEEDS = [
    ("PIB", "https://pib.gov.in/RssMain.aspx?ModId=6&Lang=1"),
    ("PIB Defence", "https://pib.gov.in/RssMain.aspx?ModId=6&Lang=3"),
    ("ISRO", "https://www.isro.gov.in/ISRO_RSS_Feed.xml"),
    ("The Hindu National", "https://www.thehindu.com/news/national/feeder/default.rss"),
    ("Indian Express Explained", "https://indianexpress.com/section/explained/feed/"),
    ("Reuters World", "https://feeds.reuters.com/Reuters/worldNews"),
    ("Olympics", "https://olympics.com/en/news/rss"),
    ("Google News India", "https://news.google.com/rss?hl=en-IN&gl=IN&ceid=IN:en"),
    ("Google News World", "https://news.google.com/rss/headlines/section/world?hl=en-IN&gl=IN&ceid=IN:en"),
    ("Google News Defence", "https://news.google.com/rss/search?q=India+defence+OR+military&hl=en-IN&gl=IN&ceid=IN:en"),
    ("Google News Science", "https://news.google.com/rss/search?q=India+science+OR+space+OR+ISRO&hl=en-IN&gl=IN&ceid=IN:en")
]
MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")
API_URL = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent"
OUT = os.path.join(os.path.dirname(__file__), "data", "latest.json")
IST = ZoneInfo("Asia/Kolkata")
TARGET_DATE = (datetime.now(IST).date() - timedelta(days=1)).isoformat()
os.makedirs(os.path.dirname(OUT), exist_ok=True)

def fetch_items():
    target_date = datetime.strptime(TARGET_DATE, "%Y-%m-%d").date()
    gathered = []
    for source, url in FEEDS:
        print(f"Fetching RSS: {source}", flush=True)
        try:
            # Apply a firm timeout; feedparser.parse(url) can otherwise wait without
            # giving the Actions log any indication of which feed is responding.
            request = urllib.request.Request(url, headers={"User-Agent": "NDA-Current-Affairs-Bot/1.0"})
            with urllib.request.urlopen(request, timeout=20) as response:
                feed_bytes = response.read()
            feed = feedparser.parse(feed_bytes)
            print(f"  {source}: {len(feed.entries)} entries received", flush=True)
            for entry in feed.entries[:18]:
                title = entry.get("title", "").strip()
                link = entry.get("link", "").strip()
                summary = re.sub(r"<[^>]+>", " ", entry.get("summary", "")).strip()
                published = entry.get("published") or entry.get("updated") or ""
                parsed = entry.get("published_parsed") or entry.get("updated_parsed")
                # Do not silently accept undated or stale records as today's news.
                if not parsed:
                    continue
                published_date = datetime(*parsed[:6], tzinfo=timezone.utc).astimezone(IST).date()
                if published_date != target_date:
                    continue
                if title and link.startswith("http"):
                    gathered.append({"source": source, "title": title, "summary": summary[:900],
                                     "url": link, "published": published, "published_date": published_date.isoformat()})
        except Exception as e:
            print(f"  Feed failed: {source}: {e}", flush=True)
    seen, unique = set(), []
    for item in gathered:
        key = re.sub(r"\W+", "", item["title"].lower())
        if key not in seen:
            seen.add(key)
            unique.append(item)
    print(f"RSS complete: {len(unique)} unique stories collected", flush=True)
    return unique[:75]

def call_gemini(raw):
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        raise RuntimeError("GEMINI_API_KEY is missing. Add it in GitHub repository Actions secrets.")

    prompt = f"""
You are an accurate NDA (India National Defence Academy) current-affairs editor.
Use ONLY the supplied news records. Never invent facts, dates, names, numbers, quotes or links.
Select up to 12 genuinely important, exam-relevant stories published on exactly {TARGET_DATE} (India time).
Prioritise India national affairs, government decisions/schemes, defence/security, international relations,
science/space, economy, environment, sports, awards and appointments.
Exclude routine local crime, celebrity news, routine court disputes, anniversaries without current significance,
opinion-only pieces and stories with insufficient factual detail.
Aim for source diversity: do not select more than 3 stories from one publisher if alternatives exist.
Do not invent a source or claim independent verification. Each source_url MUST be copied exactly from a supplied record.
Return ONLY valid JSON with keys: date, title, intro, items, mcqs, sources.
Each item: headline_en, summary_en (2-3 factual sentences), summary_hi (accurate simple Hindi),
exam_point (one concise NDA-relevant fact), category, priority (Must Know/Should Know/Low Priority),
source_name, source_url, image_url (empty unless a valid image URL is actually supplied).
Set mcqs to an empty array []. Daily news quality and reliable source links are the priority; do not spend tokens creating quizzes.
Set date to exactly {TARGET_DATE}. Do not use today's date.
News records:
{json.dumps(raw, ensure_ascii=False)}
"""
    body = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.2,
            "maxOutputTokens": 6144,
            "responseMimeType": "application/json"
        }
    }
    request = urllib.request.Request(
        API_URL,
        data=json.dumps(body).encode("utf-8"),
        headers={"x-goog-api-key": key, "Content-Type": "application/json"},
        method="POST"
    )
    print(f"Sending {len(raw)} source records to Gemini model {MODEL}...", flush=True)
    # Gemini can temporarily return 429/5xx during demand spikes.
    # Retry a few times with backoff instead of failing the daily build immediately.
    payload = None
    retryable = {429, 500, 502, 503, 504}
    for attempt, delay in enumerate((0, 12, 25, 45), start=1):
        if delay:
            print(f"Gemini retry {attempt}/4 after {delay}s...", flush=True)
            import time
            time.sleep(delay)
        try:
            with urllib.request.urlopen(request, timeout=90) as response:
                payload = json.loads(response.read().decode("utf-8"))
            break
        except urllib.error.HTTPError as error:
            detail = error.read().decode("utf-8", errors="replace")[:1800]
            if error.code not in retryable or attempt == 4:
                raise RuntimeError(f"Gemini API HTTP {error.code}: {detail}") from error
            print(f"Gemini HTTP {error.code}; temporary server/rate issue.", flush=True)
        except urllib.error.URLError as error:
            if attempt == 4:
                raise RuntimeError(f"Could not reach Gemini API after 4 attempts: {error}") from error
            print(f"Gemini connection issue: {error}", flush=True)
    if payload is None:
        raise RuntimeError("Gemini did not return a response after 4 attempts.")

    candidates = payload.get("candidates", [])
    parts = candidates[0].get("content", {}).get("parts", []) if candidates else []
    output = "".join(part.get("text", "") for part in parts)
    if not output:
        reason = candidates[0].get("finishReason", "unknown") if candidates else "no candidates"
        raise RuntimeError(f"Gemini returned no text (finish reason: {reason}).")
    try:
        result = json.loads(output)
    except json.JSONDecodeError as error:
        raise RuntimeError(f"Gemini response was not valid JSON: {error}") from error

    if not isinstance(result, dict) or not isinstance(result.get("items"), list) or not isinstance(result.get("mcqs"), list):
        raise RuntimeError("Gemini JSON is missing the required items or mcqs lists.")
    if result.get("date") != TARGET_DATE:
        raise RuntimeError(f"Gemini returned date {result.get('date')!r}; expected {TARGET_DATE}.")
    if not result["items"]:
        raise RuntimeError("Gemini returned no usable news stories.")
    for number, item in enumerate(result["items"], 1):
        required = ("headline_en", "summary_en", "summary_hi", "exam_point", "source_name", "source_url")
        if any(not str(item.get(field, "")).strip() for field in required):
            raise RuntimeError(f"Story {number} is missing a required bilingual/source field.")
    for number, question in enumerate(result["mcqs"], 1):
        if not question.get("question_en") or not question.get("question_hi"):
            raise RuntimeError(f"MCQ {number} is missing its English or Hindi question.")
        if not isinstance(question.get("options"), list) or len(question["options"]) != 4:
            raise RuntimeError(f"MCQ {number} must have exactly four options.")
        if question.get("answer") not in question["options"]:
            raise RuntimeError(f"MCQ {number} answer does not match one of its options.")
        if not question.get("explanation_en") or not question.get("explanation_hi"):
            raise RuntimeError(f"MCQ {number} is missing its bilingual explanation.")

    allowed_urls = {item["url"] for item in raw}
    for item in result.get("items", []):
        if item.get("source_url") not in allowed_urls:
            item["source_url"] = ""
        if item.get("image_url") and not str(item["image_url"]).startswith("https://"):
            item["image_url"] = ""
    result["sources"] = list(dict.fromkeys(
        item["source_url"] for item in result["items"] if item.get("source_url")
    ))
    if not result["sources"]:
        result["sources"] = [item["url"] for item in raw[:15]]
    result["date"] = TARGET_DATE
    result["updated_at"] = datetime.now(timezone.utc).isoformat()
    return result

if __name__ == "__main__":
    print("Starting NDA current-affairs generation...", flush=True)
    print(f"Target publication date (IST): {TARGET_DATE}", flush=True)
    raw = fetch_items()
    if not raw:
        raise SystemExit(f"No RSS entries published on {TARGET_DATE}; retaining previous digest.")
    digest = call_gemini(raw)
    with open(OUT, "w", encoding="utf-8") as file:
        json.dump(digest, file, ensure_ascii=False, indent=2)
    print("Saved", len(digest.get("items", [])), "stories and", len(digest.get("mcqs", [])), "MCQs", flush=True)
