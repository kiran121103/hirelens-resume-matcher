
import csv
import sys

from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_community.vectorstores import FAISS

csv.field_size_limit(10**9)
csv_path = sys.argv[1] if len(sys.argv) > 1 else "data.csv"

# step:1 read every job (skip empty / very short ones and exact repeats)
documents = []
seen = set()
with open(csv_path, newline="", encoding="utf-8-sig", errors="replace") as f:
    for number, row in enumerate(csv.DictReader(f)):
        text = (row.get("Description") or "").strip()
        if len(text) < 200 or text in seen:
            continue
        seen.add(text)
        documents.append(Document(page_content=text, metadata={"job_id": number, "title": row.get("Job Title", "")}))
print(f"{len(documents)} job descriptions loaded")

# step:2 split every job into chunks (each chunk keeps the job_id and title)
splitter = RecursiveCharacterTextSplitter(chunk_size=1000, chunk_overlap=150)
chunks = splitter.split_documents(documents)
print(f"{len(chunks)} chunks created")

# step:3 convert chunks to vectors and store them in faiss (takes a few minutes the first time)
embeddings = HuggingFaceEmbeddings(model_name='sentence-transformers/all-mpnet-base-v2')
vector_store = FAISS.from_documents(chunks, embeddings)

# step:4 save the faiss index on disk
vector_store.save_local("jobs_index")
print("Saved the index in the folder: jobs_index")
