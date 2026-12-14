"""Fetches RSS headlines and asks an LLM to produce a source-grounded bilingual NDA digest.
Run once daily from GitHub Actions. Requires OPENAI_API_KEY."""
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
OUT = os.path.join(os.path.dirname(__file__), "data", "latest.json")
os.makedirs(os.path.dirname(OUT), exist_ok=True)

def fetch_items():
    cutoff = datetime.now(timezone.utc) - timedelta(days=2)
    gathered = []
    for source, url in FEEDS:
        try:
            feed = feedparser.parse(url)
            for entry in feed.entries[:18]:
                title = entry.get("title", "").strip()
                link = entry.get("link", "").strip()
                summary = re.sub(r"<[^>]+>", " ", entry.get("summary", "")).strip()
                published = entry.get("published") or entry.get("updated") or ""
                try:
                    dt = parsedate_to_datetime(published)
                    if dt.tzinfo is None: dt = dt.replace(tzinfo=timezone.utc)
                    if dt < cutoff: continue
                except Exception:
                    pass
                if title and link:
                    gathered.append({"source": source, "title": title, "summary": summary[:900],
                                     "url": link, "published": published})
        except Exception as e:
            print("Feed failed:", source, str(e))
    # dedupe by normalized title
    seen, unique = set(), []
    for x in gathered:
        k = re.sub(r"\W+", "", x["title"].lower())
        if k not in seen:
            seen.add(k); unique.append(x)
    return unique[:75]

def call_openai(raw):
    key = os.environ.get("OPENAI_API_KEY")
    if not key:
        raise RuntimeError("OPENAI_API_KEY is missing")
    prompt = f"""
You are an accurate NDA (India National Defence Academy) current-affairs editor.
Use ONLY the supplied news records. Never invent facts, dates, names, numbers, quotes or links.
If a record lacks enough detail, omit it. Prefer official PIB/ISRO/defence sources.
Select 8-12 high-value stories from the previous calendar day (India time), across national,
international, defence, science/space, sports, awards/appointments and government schemes.
Avoid duplicate stories and low-value celebrity/entertainment news.
Return ONLY valid JSON with keys: date, title, intro, items, mcqs, sources.
Each item: headline_en, summary_en (2-3 clear sentences), summary_hi (accurate simple Hindi),
exam_point (one concise NDA-relevant fact), category, priority (Must Know/Should Know/Low Priority),
source_name, source_url, image_url (only if an image URL exists in supplied record; otherwise empty).
Create 10 MCQs from the selected stories, each with question_en, question_hi, options (4 strings),
answer (exact option text), explanation (English and Hindi brief).
Questions must be answerable from the selected stories; do not label them as PYQs.
Set date to the previous calendar date in Asia/Kolkata.
News records:
{json.dumps(raw, ensure_ascii=False)}
"""
    body = {"model": os.environ.get("OPENAI_MODEL", "gpt-4.1-mini"),
            "input": [{"role":"user","content":[{"type":"input_text","text":prompt}]}],
            "text":{"format":{"type":"json_object"}}}
    req = urllib.request.Request("https://api.openai.com/v1/responses",
        data=json.dumps(body).encode("utf-8"),
        headers={"Authorization":"Bearer "+key, "Content-Type":"application/json"})
    with urllib.request.urlopen(req, timeout=90) as r:
        response = json.loads(r.read().decode("utf-8"))
    text = ""
    for block in response.get("output", []):
        for c in block.get("content", []):
            if c.get("type") == "output_text":
                text += c.get("text", "")
    if not text:
        raise RuntimeError("No JSON text returned by model")
    result = json.loads(text)
    result["updated_at"] = datetime.now(timezone.utc).isoformat()
    # Keep only valid URLs and attach original source links where model omitted them.
    result["sources"] = list(dict.fromkeys(
        [x.get("source_url","") for x in result.get("items",[]) if x.get("source_url","").startswith("http")]
    ))
    if not result["sources"]:
        result["sources"] = [x["url"] for x in raw[:15]]
    return result

if __name__ == "__main__":
    raw = fetch_items()
    if not raw:
        raise SystemExit("No feed entries collected; retaining previous digest.")
    digest = call_openai(raw)
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(digest, f, ensure_ascii=False, indent=2)
    print("Saved", len(digest.get("items", [])), "stories and", len(digest.get("mcqs", [])), "MCQs")
