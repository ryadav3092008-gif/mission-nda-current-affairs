import json, os
from datetime import date
from flask import Flask, jsonify, render_template, send_file, abort
from io import BytesIO
from reportlab.lib.pagesizes import A4
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, PageBreak
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib import colors
from reportlab.lib.units import mm
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfbase import pdfmetrics

app = Flask(__name__)
DATA_FILE = os.path.join(os.path.dirname(__file__), "data", "latest.json")

def load_digest():
    try:
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, json.JSONDecodeError):
        return {
            "date": date.today().isoformat(),
            "title": "NDA Daily Current Affairs",
            "intro": "Your first verified digest will appear after the daily generator runs.",
            "items": [], "mcqs": [],
            "sources": [], "updated_at": None
        }

@app.route("/")
def home():
    return render_template("index.html", digest=load_digest())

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
    styles.add(ParagraphStyle(name="Hindi", parent=styles["BodyText"], fontName="Helvetica",
                              fontSize=9, leading=13, spaceAfter=5))
    story = [
        Paragraph("NDA DAILY CURRENT AFFAIRS", styles["Title"]),
        Paragraph(f"Date: {digest.get('date','')}", styles["Heading2"]),
        Paragraph(digest.get("intro",""), styles["BodyText"]), Spacer(1, 8)
    ]
    for i, item in enumerate(digest.get("items", []), 1):
        story += [
            Paragraph(f"{i}. {item.get('headline_en','')}", styles["Heading2"]),
            Paragraph(f"<b>English:</b> {item.get('summary_en','')}", styles["BodyText"]),
            Paragraph(f"<b>हिंदी:</b> {item.get('summary_hi','')}", styles["BodyText"]),
            Paragraph(f"<b>NDA Exam Point:</b> {item.get('exam_point','')}", styles["BodyText"]),
            Paragraph(f"<b>Priority:</b> {item.get('priority','Should Know')}", styles["BodyText"]),
            Spacer(1, 7)
        ]
    if digest.get("mcqs"):
        story.append(Paragraph("DAILY NDA PRACTICE MCQs", styles["Heading1"]))
        for i, q in enumerate(digest["mcqs"], 1):
            story.append(Paragraph(f"{i}. {q.get('question_en','')}", styles["BodyText"]))
            story.append(Paragraph(" | ".join(q.get("options", [])), styles["BodyText"]))
            story.append(Paragraph(f"Answer: {q.get('answer','')} — {q.get('explanation','')}", styles["BodyText"]))
            story.append(Spacer(1, 5))
    story.append(Spacer(1, 10))
    story.append(Paragraph("Sources: " + " | ".join(digest.get("sources", [])), styles["BodyText"]))
    doc.build(story)
    buf.seek(0)
    return send_file(buf, as_attachment=True, download_name=f"NDA_Current_Affairs_{digest.get('date','today')}.pdf",
                     mimetype="application/pdf")

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), debug=False)
