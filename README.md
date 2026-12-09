# HireLens

**Check how well your resume fits a job before you apply.**
Upload a resume (PDF), paste a job description, and HireLens tells you your match percentage, whether you should apply, which skills you are missing, and what to change.

Built with **Python, Flask (REST API), Google Gemini and plain HTML/JavaScript**.

---

## Screenshots

| Strong match | Weaker match |
| --- | --- |
| ![Strong match](screenshots/good_match.png) | ![Weaker match](screenshots/weak_match.png) |

## Features

- **Match percentage** from 0 to 100 for one resume against one job description
- **Clear verdict**: good to go (70+), almost there (50 to 69), or not yet (below 50)
- **Skill breakdown**: matched, partial and missing skills, each tagged must-have or nice-to-have
- **Evidence from your resume**: a quote shows why a skill was counted as matched
- **Recommended changes**: specific actions to improve your chances for that job
- **REST API**: one endpoint you can call from any client, not only the web page
- **Resilient**: retries automatically when Gemini is busy (HTTP 503)

## How it works

HireLens is an **LLM-based pipeline** with a Flask API in front of it. It does not use retrieval (RAG): a resume and a job
description are short enough to fit in one Gemini prompt, so the whole text goes in directly.

```mermaid
flowchart TD
    A["Web page: resume PDF + job description"] -->|"POST /api/analyze"| B["1. Validate input"]
    B --> C["2. Extract resume text (PyPDFLoader)"]
    C --> D["3. Build one prompt: resume + job description + JSON format"]
    D --> E["4. Gemini returns JSON (temperature 0)"]
    E -->|"503 / bad JSON"| R["Retry up to 3 times"]
    R --> E
    E --> F["5. Clean the score and pick the verdict"]
    F --> G["6. JSON response"]
    G --> A
```

### Step by step

1. **Validate the input (`app.py`).** The upload must be a `.pdf`, and the job description must be at least 50 characters.
   Bad input returns a clear `400` error before any LLM call is made.
2. **Extract the resume text.** The PDF is saved to a temporary file, read page by page with LangChain `PyPDFLoader`,
   joined into one string, and the temporary file is deleted. If no text comes out (for example a scanned image), the API returns an error.
3. **Build the prompt.** One prompt holds the job description (first 6,000 characters) and the resume text (first 6,000 characters).
   It tells Gemini to use only the resume text, not to invent experience, and to return JSON in an exact format:
   `job_title`, `score`, `matched`, `partial`, `missing` (each skill has a `category` of must-have or nice-to-have and an
   `evidence` quote from the resume), a plain-words `summary`, and 3 to 5 `suggestions`.
4. **Call Gemini.** The request uses `response_mime_type="application/json"` so the reply is valid JSON, and `temperature=0` to
   keep answers as stable as possible. If Gemini is busy (HTTP 503) or the reply cannot be parsed, the app waits 4 seconds and
   tries again, up to 3 times, then returns a friendly error.
5. **Clean the score and decide the verdict.** The score is clamped to 0 to 100. Then:

   | Score | Verdict |
   | --- | --- |
   | 70 or more | Good to go. You can apply for this job. |
   | 50 to 69 | Almost there. Make the changes below, then apply. |
   | below 50 | Not yet. There are big gaps for this job. |

6. **Return JSON and render it.** The page (`templates/index.html`) reads the response and shows the score bar, verdict,
   skill cards with evidence quotes, and the recommended changes. Text is inserted with `textContent`, so a malicious
   job description or resume cannot inject HTML into the page.

### Design decisions

- **Why no RAG?** RAG helps when the source text is too large for the prompt. A resume and a job description are about one
  to three pages each, so retrieval would add complexity without adding information.
- **Why JSON output?** A fixed format lets the page and the evaluation script read the result without parsing free text.
- **Why an evaluation?** The score comes from an LLM, so I measured it against my own labels instead of trusting it (see below).
- **Why a verdict as well as a score?** A single number is hard to act on. The verdict says what to do next.

## Tech stack

| Part | Tool |
| --- | --- |
| Backend | Python, Flask |
| LLM | Google Gemini (`google-genai`), default model `gemini-3.5-flash-lite` |
| PDF reading | LangChain `PyPDFLoader` (pypdf) |
| Job index script (optional) | LangChain text splitter, sentence-transformers `all-mpnet-base-v2`, FAISS |
| Frontend | HTML, CSS, vanilla JavaScript |
| Config | `python-dotenv` (`.env`) |

## Project structure

```
app.py                 Flask REST API: validates input, reads the PDF, calls Gemini, returns the verdict
templates/index.html   the web page (HTML, CSS, JavaScript)
evaluate.py            measures the app against hand-checked labels
batchjob.py            offline step: builds and saves a FAISS index of job descriptions (jobs_index/)
requirements.txt
.env.example           copy to .env and add your Gemini API key
screenshots/           images used in this README
eval/                  evaluation labels and the app's predictions
```

### `batchjob.py` (offline indexing, run once)

Turning text into vectors is the slow part of a vector search: every chunk has to go through the embedding model.
`batchjob.py` does that work **once, ahead of time**, and saves the result to disk, so it never has to be repeated while the app is running.

1. Reads `data.csv` (job descriptions, columns `Job Title` and `Description`), skipping very short and duplicate ones.
2. Splits each description into 1,000-character chunks (150 overlap). Every chunk keeps its job id and title.
3. Converts the chunks to vectors with `all-mpnet-base-v2`. This is the slow step and takes a few minutes for about 2,600 chunks.
4. Saves the **FAISS** index in the `jobs_index/` folder.

```bash
python batchjob.py            # run once, and again only when data.csv changes
```

A server can then load the saved index in a moment with `FAISS.load_local("jobs_index", embeddings)` and search it right away,
instead of re-embedding the whole dataset on every start or every request.
Only data that does not change, like a job dataset, can be prepared this way. A resume is different for every request, so it has to be processed when it is uploaded.

> Note: the analyzer in `app.py` currently does **not** load `jobs_index/`. The index is built for features that search the job dataset,
> such as finding jobs similar to a resume.

## Quick start

Developed on Windows with Python 3.14.

```bash
git clone https://github.com/YOUR_USERNAME/hirelens.git
cd hirelens

python -m venv venv
venv\Scripts\activate            # macOS/Linux: source venv/bin/activate
pip install -r requirements.txt

copy .env.example .env           # macOS/Linux: cp .env.example .env
# open .env and paste your key:  GEMINI_API_KEY=your_key_here

python app.py
```

Open **http://127.0.0.1:5000**, upload a PDF resume, paste a job description and click **Analyse match**.
Get a free Gemini API key at [aistudio.google.com](https://aistudio.google.com).
To use a different model, add `GEMINI_MODEL=model-name` to `.env`.

## API

### `POST /api/analyze`

`multipart/form-data`

| Field | Type | Rules |
| --- | --- | --- |
| `resume` | file | PDF with selectable text (scanned images are not supported) |
| `job_description` | text | at least 50 characters |

```bash
curl -X POST http://127.0.0.1:5000/api/analyze \
  -F "resume=@my_resume.pdf" \
  -F "job_description=We are hiring a Data Analyst with SQL, Excel and Power BI..."
```

Example response (shortened, values are illustrative):

```json
{
  "job_title": "Data Analyst",
  "score": 82,
  "verdict": { "decision": "apply", "text": "Good to go. You can apply for this job." },
  "summary": "Strong SQL, Excel and Power BI match; no Tableau experience.",
  "matched": [{ "skill": "SQL", "category": "must_have", "evidence": "Used MySQL to find that discounts above 20%..." }],
  "partial": [{ "skill": "Unit Testing", "category": "nice_to_have", "evidence": "unit tests written in pytest" }],
  "missing": [{ "skill": "Tableau", "category": "must_have", "evidence": "" }],
  "suggestions": ["Add a Tableau project or certificate to your resume."]
}
```

Errors return `{"error": "..."}` with status `400` (bad input) or `500` (Gemini failed after 3 tries).

## Evaluation

A demo that looks good is not proof that it works, so I measured it against my own judgement.

**Method**
1. `evaluate.py generate` ran the app on 10 job descriptions picked from a dataset of data and business analyst jobs (fixed random seed) and saved every skill the app listed, 85 in total.
2. I labelled each skill as `matched`, `partial` or `missing` by reading my own resume. The labels started from an AI-assisted first draft that I reviewed and corrected. The labelling file does not show the app's answers.
3. `evaluate.py score` compared the app's answers with my labels.

**Result**

| Measure | Result | Meaning |
| --- | --- | --- |
| Skills labelled | 85 | 10 job descriptions, 1 resume |
| Agreement | **82%** (70/85) | app and my label were the same |
| False credit | 14% (12/85) | app credited a skill my resume does not show |
| Missed credit | 4% (3/85) | app missed a skill my resume does show |

The main weakness is being **too generous**: false credit is higher than missed credit.
This is a small sample with one resume and one labeller, so treat the numbers as indicative, not as a benchmark.

Repeat it (needs a `data.csv` with the columns `Job Title` and `Description`, and your resume at `eval/kiran.pdf`):

```bash
python app.py                                         # keep running in one window
python evaluate.py generate data.csv eval\kiran.pdf   # second window
# fill the human_status column in eval/to_label.csv with matched / partial / missing
python evaluate.py score
```

## Limitations

- The score and skill labels come from an LLM, so they can change slightly between runs and can be too generous (see false credit).
- Image-only (scanned) PDFs are not supported because the app reads text from the PDF.
- The 70 and 50 verdict thresholds are my own choice, not validated against real hiring decisions.
- The evaluation covers analyst-type jobs and one resume only.
- It is guidance, not a hiring decision.

## Ideas for next steps

- Make the prompt stricter and re-run the evaluation to reduce false credit.
- Add a real RAG step: split the resume into chunks, store them in FAISS, and retrieve the best evidence for each required skill.
- Check in code that every evidence quote really appears in the resume.
- Calculate the score in code from the skill lists, so it is the same on every run.

## Privacy

Resume text is sent to Google's Gemini API for analysis. The app does not store resumes or job descriptions.
Do not upload sensitive personal information, and never commit your `.env` file or a resume to a public repository.

## Author

**Kiran Kumar Nagaram** - B.Tech in AI and Data Science
[GitHub](https://github.com/kiran121103) | [LinkedIn](https://www.linkedin.com/in/nagaram-kiran-kumar)
