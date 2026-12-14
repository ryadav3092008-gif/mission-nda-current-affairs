# Mission NDA — Daily Current Affairs

A public, bilingual (English + Hindi) current-affairs website with daily news ingestion, NDA-focused notes, MCQs and PDF export.

## What it does
- Reads RSS feeds from PIB, PIB Defence, ISRO and selected news publishers.
- Runs a daily workflow at 08:00 India time using GitHub Actions.
- Uses an OpenAI API key to select and summarize stories in English + Hindi.
- Saves the latest digest as `data/latest.json`.
- Displays the notes, source links and 10 practice MCQs.
- Provides a downloadable PDF at `/download.pdf`.

## Important accuracy note
The generator is source-grounded, but AI summaries can still make mistakes. Always open the linked original source before relying on a fact for an exam. RSS availability and publisher feed formats can change. The website deliberately does not label generated questions as official PYQs.

## Setup and publish

### 1. Create a GitHub repository
Create a new public repository, for example `mission-nda-current-affairs`, and upload all project files.

### 2. Add your API key
In GitHub: **Settings → Secrets and variables → Actions → New repository secret**.
- Name: `OPENAI_API_KEY`
- Value: your OpenAI API key

Never put the API key in frontend JavaScript or commit it into the repository.

### 3. Enable automation
Go to **Actions**, enable workflows, then run **Build daily NDA current affairs** once using **Run workflow**. The scheduled run is 08:00 IST daily. GitHub may delay scheduled jobs during busy periods.

### 4. Deploy the website
Create a web service on Render and connect the GitHub repository.
- Build command: `pip install -r requirements.txt`
- Start command: `gunicorn app:app`
- Choose a free/paid instance as available.

After deployment, Render gives you a public URL. Add a custom domain if desired.

## Local preview
```bash
python -m venv .venv
# Windows:
.venv\\Scripts\\activate
# macOS/Linux:
source .venv/bin/activate
pip install -r requirements.txt
python app.py
```
Open `http://127.0.0.1:5000`.

## Notes about pictures
The first version displays an article image only if the RSS feed supplies a valid image URL. Many feeds do not. For consistent, licensed images, add an approved image provider/API and store its key as a server-side secret. Do not scrape copyrighted images or hotlink without checking usage rights.

## Costs and accounts
- Hosting may have free-tier limits and can require a payment method.
- OpenAI API usage is billed separately; ChatGPT subscription does not automatically include API credits.
- You must own/configure the GitHub, hosting and API accounts. Do not share passwords or API keys in chat.
