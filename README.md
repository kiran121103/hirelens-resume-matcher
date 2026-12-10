# HireLens

**Check how well your resume fits a job before you apply.**
Upload a resume (PDF), paste a job description, and HireLens tells you your match percentage, whether you should apply, which skills you are missing, and what to change.

It is a **RAG (retrieval-augmented generation)** app. A batch job indexes about 500 real job descriptions into a FAISS vector store saved on disk. For every request, the app retrieves the most similar job postings and gives them to Gemini as context, so the advice reflects what real employers ask for.

Built with **Python, Flask (REST API), LangChain, sentence-transformers, FAISS, Google Gemini and plain HTML/JavaScript**.

---

## Screenshots

| Strong match | Weaker match |
| --- | --- |
| ![Strong match](screenshots/good_match.png) | ![Weaker match](screenshots/weak_match.png) |

## Features

- **Match percentage** from 0 to 100 for one resume against one job description
- **Clear verdict**: good to go (70+), almost there (50 to 69), or not yet (below 50)
- **Skill breakdown**: matched, partial and missing skills, each tagged must-have or nice-to-have
- **Evidence from your resume**: matched skills come with a quote from the resume
- **Recommended changes** that can also point out skills common in similar real postings
- **Saved vector index**: job descriptions are chunked and embedded once, then loaded from disk in a moment
- **REST API**: one endpoint you can call from any client, not only the web page
- **Resilient**: retries automatically when Gemini is busy (HTTP 503)

## How it works (RAG architecture)

![HireLens RAG architecture](docs/architecture.png)

### 1. Offline indexing: `batchjob.py` (run once)

Turning text into vectors is the slow part of a vector search, so it is done once, ahead of time, and saved to disk.

1. Read `data.csv` (columns `Job Title` and `Description`), skipping very short and duplicate descriptions.
2. **Chunk** each description with `RecursiveCharacterTextSplitter` (1,000 characters, 150 overlap). Every chunk keeps its job id and title as metadata.
3. **Embed** the chunks with `sentence-transformers/all-mpnet-base-v2`.
4. **Store** the vectors in a **FAISS** index and save it to the `jobs_index/` folder.

```bash
python batchjob.py            # run once, and again only when data.csv changes
```

### 2. Online analysis: `app.py` (every request)

At server start the saved index is loaded from disk, so no job description is embedded again.

1. **Validate** the input: a `.pdf` resume and a job description of at least 50 characters.
2. **Extract** the resume text with LangChain `PyPDFLoader`.
3. **Retrieve.** The pasted job description is used as the query. FAISS returns the closest chunks from the indexed job postings.
   A chunk that comes from the same posting as the pasted text is skipped, so the app never "retrieves" the answer it was given.
4. **Generate.** One prompt holds the job description, the resume text and the retrieved postings. Gemini returns JSON only (`temperature=0`):
   score, matched / partial / missing skills with evidence quotes, a summary and suggested changes.
   The retrieved postings are context only. The resume is judged against the pasted job description.
5. **Verdict.** The score is clamped to 0 to 100 and mapped to a verdict (70 or more, 50 to 69, below 50).
6. The page shows the result with `textContent`, so text from a resume or job description cannot inject HTML.
   If Gemini is busy (HTTP 503) or returns bad JSON, the app waits 4 seconds and retries, up to 3 times.

### Design decisions

- **Why a batch job?** Embedding about 2,600 chunks takes minutes on a CPU. Doing it once and saving the index makes the server start fast and keeps each request quick.
- **Why retrieve other job postings?** One job description shows what one employer wants. Similar postings show what the market asks for, which makes the advice more useful.
- **Why only the job index, not the resume?** The job dataset is fixed, so it can be prepared ahead of time. A resume is different for every request, so it is read when it is uploaded.
- **Why JSON output?** A fixed format lets the page and the evaluation script read the result without parsing free text.
- **Why an evaluation?** The score comes from an LLM, so I measured it against my own labels instead of trusting it (see below).

## Tech stack

| Part | Tool |
| --- | --- |
| Backend | Python, Flask |
| Orchestration | LangChain (document loader, text splitter, vector store) |
| Embeddings | sentence-transformers `all-mpnet-base-v2` (Hugging Face) |
| Vector store | FAISS (`faiss-cpu`), saved to and loaded from disk |
| LLM | Google Gemini (`google-genai`), default model `gemini-3.5-flash-lite` |
| Frontend | HTML, CSS, vanilla JavaScript |
| Config | `python-dotenv` (`.env`) |

## Project structure

```
batchjob.py            offline: chunks job descriptions, embeds them, saves the FAISS index (jobs_index/)
app.py                 Flask REST API: loads the index, retrieves, calls Gemini, returns the verdict
templates/index.html   the web page (HTML, CSS, JavaScript)
evaluate.py            measures the app against hand-checked labels
requirements.txt
.env.example           copy to .env and add your Gemini API key
docs/                  architecture diagram
screenshots/           images used in this README
eval/                  evaluation labels and the app's predictions
```

## Quick start

Developed on Windows with Python 3.14.

```bash
git clone https://github.com/kiran121103/hirelens-resume-matcher.git
cd hirelens-resume-matcher

python -m venv venv
venv\Scripts\activate            # macOS/Linux: source venv/bin/activate
pip install -r requirements.txt

copy .env.example .env           # macOS/Linux: cp .env.example .env
# open .env and paste your key:  GEMINI_API_KEY=your_key_here

# put your job descriptions in data.csv (columns: Job Title, Description), then build the index once
python batchjob.py

python app.py
```

`batchjob.py` downloads the embedding model the first time, so it can take a few minutes. After it prints `Saved the index in the folder: jobs_index`, start the app, open http://127.0.0.1:5000, upload a PDF resume, paste a job description and click **Analyse match**.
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
  "suggestions": ["Add a Tableau project or certificate to your resume."],
  "similar_jobs": ["Data Reporting Analyst", "Business Analyst"]
}
```

Errors return `{"error": "..."}` with status `400` (bad input) or `500` (Gemini failed after 3 tries).

## Evaluation

A demo that looks good is not proof that it works, so I measured it against my own judgement.

**Method**
1. `evaluate.py generate` runs the app on 10 job descriptions picked from the dataset (fixed random seed) and saves every skill the app listed.
2. I labelled each skill as `matched`, `partial` or `missing` by reading my own resume. The labels started from an AI-assisted first draft that I reviewed and corrected. The labelling file does not show the app's answers.
3. `evaluate.py score` compares the app's answers with my labels.

**Results**

| Version | Skills labelled | Agreement | False credit | Missed credit |
| --- | --- | --- | --- | --- |
| v1 (first version): single prompt, no retrieval | 85 | 82% (70/85) | 14% (12/85) | 4% (3/85) |

- *False credit*: the app credited a skill my resume does not show. *Missed credit*: the app missed a skill my resume shows.
- Small sample with one resume and one labeller, so treat the numbers as indicative, not as a benchmark.
- These results are for the first version (single prompt, no retrieval). Its labels and predictions are in
  `eval/to_label_v1.csv` and `eval/predictions_v1.csv`. The current version, which retrieves similar postings from the saved job index, is not evaluated yet.

Repeat it (needs `data.csv` and your resume at `eval/kiran.pdf`):

```bash
python app.py                                         # keep running in one window
python evaluate.py generate data.csv eval\kiran.pdf   # second window
# fill the human_status column in eval/to_label.csv with matched / partial / missing
python evaluate.py score
```

## Limitations

- The judgements come from an LLM, so they can change slightly between runs and can still be too generous.
- The retrieved postings are context for the advice. They do not change how skills are scored against the pasted job description.
- The index only covers the jobs in `data.csv`, which are mostly data and business analyst roles.
- Image-only (scanned) PDFs are not supported because the app reads text from the PDF.
- The 70 and 50 verdict thresholds are my own choice, not validated against real hiring decisions.
- It is guidance, not a hiring decision.

## Ideas for next steps

- Hybrid retrieval (keyword search plus embeddings) and a reranker for better matches.
- Verify evidence quotes in code and calculate the score in Python, so results are repeatable.
- Evaluate more resumes and job types, and more labellers.
- Show the similar jobs on the web page.

## Privacy

Resume text is sent to Google's Gemini API for analysis. The app does not store resumes or job descriptions you paste.
Do not upload sensitive personal information, and never commit your `.env` file, `data.csv` or a resume to a public repository.

## Author

**Kiran Kumar Nagaram** - B.Tech in AI and Data Science
[GitHub](https://github.com/kiran121103) | [LinkedIn](https://www.linkedin.com/in/nagaram-kiran-kumar)