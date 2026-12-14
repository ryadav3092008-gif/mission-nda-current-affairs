import json, os
from datetime import date
from io import BytesIO
from flask import Flask, jsonify, send_file, abort
from reportlab.lib.pagesizes import A4
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_FILE = os.path.join(BASE_DIR, "data", "latest.json")
app = Flask(__name__)

def load_digest():
    try:
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {
            "date": date.today().isoformat(),
            "title": "NDA Daily Current Affairs",
            "intro": "Your first edition will appear after the daily news workflow runs.",
            "items": [], "mcqs": [], "sources": [], "updated_at": None
        }

@app.route("/")
def home():
    return send_file(os.path.join(BASE_DIR, "index.html"))

@app.route("/style.css")
def stylesheet():
    return send_file(os.path.join(BASE_DIR, "style.css"), mimetype="text/css")

@app.route("/api/digest")
def api_digest():
    return jsonify(load_digest())

@app.route("/download.pdf")
def download_pdf():
    digest = load_digest()
    buf = BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, rightMargin=16*mm, leftMargin=16*mm,
                            topMargin=15*mm, bottomMargin=15*mm)
    styles = getSampleStyleSheet()
    story = [
        Paragraph("NDA DAILY CURRENT AFFAIRS", styles["Title"]),
        Paragraph("Date: " + str(digest.get("date", "")), styles["Heading2"]),
        Paragraph(str(digest.get("intro", "")), styles["BodyText"]), Spacer(1, 8)
    ]
    for i, item in enumerate(digest.get("items", []), 1):
        story.extend([
            Paragraph(f"{i}. {item.get('headline_en','')}", styles["Heading2"]),
            Paragraph("English: " + str(item.get("summary_en", "")), styles["BodyText"]),
            Paragraph("NDA Exam Point: " + str(item.get("exam_point", "")), styles["BodyText"]),
            Spacer(1, 7)
        ])
    if digest.get("mcqs"):
        story.append(Paragraph("DAILY NDA PRACTICE MCQs", styles["Heading1"]))
        for i, q in enumerate(digest["mcqs"], 1):
            story.extend([
                Paragraph(f"{i}. {q.get('question_en','')}", styles["BodyText"]),
                Paragraph(" | ".join(map(str, q.get("options", []))), styles["BodyText"]),
                Paragraph("Answer: " + str(q.get("answer", "")), styles["BodyText"]),
                Paragraph(str(q.get("explanation", "")), styles["BodyText"]),
                Spacer(1, 5)
            ])
    doc.build(story)
    buf.seek(0)
    return send_file(buf, as_attachment=True,
                     download_name=f"NDA_Current_Affairs_{digest.get('date','today')}.pdf",
                     mimetype="application/pdf")

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), debug=False)
