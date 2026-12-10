from flask import Flask, request, jsonify, render_template
from langchain_community.document_loaders import PyPDFLoader
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_community.vectorstores import FAISS
from google import genai
from google.genai import types
from dotenv import load_dotenv
import os
import re
import json
import tempfile
import time

load_dotenv()

app = Flask(__name__)

# step:0 load everything ONCE when the server starts
# the jobs index (chunks + vectors) was made by batchjob.py, so we only load the saved file here
if not os.path.exists("jobs_index"):
    raise SystemExit("jobs_index folder not found. Run: python batchjob.py")
embeddings = HuggingFaceEmbeddings(model_name='sentence-transformers/all-mpnet-base-v2')
jobs_store = FAISS.load_local("jobs_index", embeddings, allow_dangerous_deserialization=True)
client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))
MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")


def clean(text):
    # lower case and remove punctuation so two texts can be compared
    return re.sub(r"\W+", " ", (text or "").lower()).strip()


@app.route('/')
def home():
    return render_template('index.html')


@app.route('/api/analyze', methods=['POST'])
def analyze_api():
    # step:1 get the resume pdf and the job description from the request
    resume = request.files.get('resume')
    job_description = request.form.get('job_description', '').strip()
    if not resume or not resume.filename.lower().endswith('.pdf'):
        return jsonify({"error": "Please upload your resume as a PDF."}), 400
    if len(job_description) < 50:
        return jsonify({"error": "Please paste a longer job description."}), 400

    # step:2 read the resume pdf (save as temp file, read it, delete it)
    temp = tempfile.NamedTemporaryFile(suffix=".pdf", delete=False)
    temp.write(resume.read())
    temp.close()
    try:
        pages = PyPDFLoader(temp.name).load()
    except Exception as e:
        return jsonify({"error": f"Could not read the PDF: {e}"}), 400
    finally:
        os.remove(temp.name)
    resume_text = " ".join(p.page_content for p in pages)
    if not resume_text.strip():
        return jsonify({"error": "No text found in the PDF."}), 400

    # step:3 RAG retrieval: search the saved jobs index for chunks of postings similar to this job description
    similar_jobs = []
    context_parts = []
    for doc in jobs_store.similarity_search(job_description[:2000], k=10):
        if clean(doc.page_content) in clean(job_description):
            continue                      # this is the same posting the user pasted, skip it
        title = doc.metadata.get("title", "")
        context_parts.append(f"[{title}] {doc.page_content[:500]}")
        if title and title not in similar_jobs:
            similar_jobs.append(title)
        if len(context_parts) == 4:
            break
    similar_postings = "\n\n".join(context_parts)

    # step:4 make a prompt and ask gemini to compare the resume with the job description
    myprompt = f'''
            Compare this resume with this job description. Use only the resume text given.
            Return json in exactly this format:
            {{"job_title": "...", "score": 0 to 100,
              "matched": [{{"skill": "SQL", "category": "must_have", "evidence": "short quote from the resume"}}],
              "partial": [{{"skill": "...", "category": "nice_to_have", "evidence": "..."}}],
              "missing": [{{"skill": "...", "category": "must_have", "evidence": ""}}],
              "summary": "one or two sentences explaining the score in plain words",
              "suggestions": ["3 to 5 specific changes to make in the resume or skills to get this job"]}}
            category is must_have or nice_to_have. do not invent experience that is not in the resume.
            The similar job postings below are context only. Judge the resume against the main job description.
            In suggestions you may also mention skills that appear in several similar postings but are missing from the resume.

            job description : {job_description[:6000]}

            resume : {resume_text[:6000]}

            similar job postings (context only) :
            {similar_postings}
    '''
    # gemini is sometimes busy (error 503), so we try up to 3 times and wait a few seconds in between
    result = None
    for attempt in range(3):
        try:
            response = client.models.generate_content(
                model=MODEL,
                contents=myprompt,
                config=types.GenerateContentConfig(response_mime_type="application/json", temperature=0)
            )
            result = json.loads(response.text)
            break
        except Exception as e:
            error = str(e)
            time.sleep(4)
    if result is None:
        return jsonify({"error": f"Gemini is busy or failed, please try again in a minute. ({error[:150]})"}), 500

    # step:5 decide if the person can apply, from the score
    score = max(0, min(100, int(result.get("score", 0))))
    if score >= 70:
        verdict = {"decision": "apply", "text": "Good to go. You can apply for this job."}
    elif score >= 50:
        verdict = {"decision": "almost", "text": "Almost there. Make the changes below, then apply."}
    else:
        verdict = {"decision": "not_yet", "text": "Not yet. There are big gaps for this job."}

    # step:6 send the answer back to the web page
    return jsonify({
        "job_title": str(result.get("job_title", "")),
        "score": score,
        "verdict": verdict,
        "summary": str(result.get("summary", "")),
        "matched": result.get("matched", []),
        "partial": result.get("partial", []),
        "missing": result.get("missing", []),
        "suggestions": result.get("suggestions", []),
        "similar_jobs": similar_jobs
    })


if __name__ == '__main__':
    app.run()