"""Fetch RSS headlines and generate a source-grounded bilingual NDA digest with Gemini.
Requires GEMINI_API_KEY in the environment (never commit the key)."""
import os, json, re, urllib.request, urllib.error
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
import feedparser

FEEDS = [
    ("PIB", "https://pib.gov.in/RssMain.aspx?ModId=6&Lang=1"),
    ("PIB Defence", "https://pib.gov.in/RssMain.aspx?ModId=6&Lang=3"),
    ("ISRO", "https://www.isro.gov.in/ISRO_RSS_Feed.xml"),
    ("The Hindu National", "https://www.thehindu.com/news/national/feeder/default.rss"),
    ("Indian Express Explained", "https://indianexpress.com/section/explained/feed/"),
    ("Reuters World", "https://feeds.reuters.com/Reuters/worldNews"),
    ("Olympics", "https://olympics.com/en/news/rss")
]
MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")
API_URL = f"https://generativelanguage.googleapis.com/v1beta/models/{MODEL}:generateContent"
OUT = os.path.join(os.path.dirname(__file__), "data", "latest.json")
os.makedirs(os.path.dirname(OUT), exist_ok=True)

def fetch_items():
    cutoff = datetime.now(timezone.utc) - timedelta(days=2)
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
                try:
                    dt = parsedate_to_datetime(published)
                    if dt.tzinfo is None:
                        dt = dt.replace(tzinfo=timezone.utc)
                    if dt < cutoff:
                        continue
                except Exception:
                    pass
                if title and link.startswith("http"):
                    gathered.append({"source": source, "title": title, "summary": summary[:900],
                                     "url": link, "published": published})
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
If a record lacks enough detail, omit it. Prefer official PIB/ISRO/defence sources.
Select 8-12 high-value stories from the previous calendar day (India time), across national,
international, defence, science/space, sports, awards/appointments and government schemes.
Avoid duplicate stories and low-value celebrity/entertainment news.
For each story, source_url MUST be copied exactly from one supplied record URL. Never create a URL.
Return ONLY valid JSON with keys: date, title, intro, items, mcqs, sources.
Each item: headline_en, summary_en (2-3 clear sentences), summary_hi (accurate simple Hindi),
exam_point (one concise NDA-relevant fact), category, priority (Must Know/Should Know/Low Priority),
source_name, source_url, image_url (only if an image URL exists in supplied record; otherwise empty).
Create 10 MCQs from the selected stories, each with question_en, question_hi, options (4 strings),
answer (exact option text), explanation (brief English and Hindi).
Questions must be answerable from the selected stories; do not label them as PYQs.
Set date to the previous calendar date in Asia/Kolkata.
News records:
{json.dumps(raw, ensure_ascii=False)}
"""
    body = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.2,
            "maxOutputTokens": 8192,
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
    result["updated_at"] = datetime.now(timezone.utc).isoformat()
    return result

if __name__ == "__main__":
    print("Starting NDA current-affairs generation...", flush=True)
    raw = fetch_items()
    if not raw:
        raise SystemExit("No feed entries collected; retaining previous digest.")
    digest = call_gemini(raw)
    with open(OUT, "w", encoding="utf-8") as file:
        json.dump(digest, file, ensure_ascii=False, indent=2)
    print("Saved", len(digest.get("items", [])), "stories and", len(digest.get("mcqs", [])), "MCQs", flush=True)
