import csv
import random
import sys

import requests

csv.field_size_limit(10**9)
URL = "http://127.0.0.1:5000/api/analyze"
RANK = {"missing": 0, "partial": 1, "matched": 2}


def pick_jobs(csv_path, n=10):
    # pick n different jobs (same pick every time), not too short and not too long
    with open(csv_path, newline="", encoding="utf-8-sig", errors="replace") as f:
        rows = [r for r in csv.DictReader(f) if 1500 <= len(r["Description"]) <= 7500]
    random.Random(42).shuffle(rows)
    jobs, titles = [], set()
    for r in rows:
        if r["Job Title"] not in titles:
            titles.add(r["Job Title"])
            jobs.append(r)
        if len(jobs) == n:
            break
    return jobs


def generate(csv_path, resume_path):
    rows = []
    for number, job in enumerate(pick_jobs(csv_path), 1):
        print(f"job {number}: {job['Job Title']}")
        with open(resume_path, "rb") as f:
            reply = requests.post(URL, files={"resume": f}, data={"job_description": job["Description"]})
        if reply.status_code != 200:
            print("   failed:", reply.text[:200])
            continue
        result = reply.json()
        for status in ("matched", "partial", "missing"):
            for item in result[status]:
                rows.append({"job": number, "skill": item["skill"], "category": item["category"], "app_status": status})

    # predictions.csv keeps the app's answers, to_label.csv has no answers so your labels stay honest
    rows.sort(key=lambda r: (r["job"], r["skill"].lower()))
    with open("eval/predictions.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["job", "skill", "category", "app_status"])
        w.writeheader()
        w.writerows(rows)
    with open("eval/to_label.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["job", "skill", "category", "human_status"])
        for r in rows:
            w.writerow([r["job"], r["skill"], r["category"], ""])
    print(f"\n{len(rows)} skills saved. Now fill human_status in eval/to_label.csv")


def score():
    with open("eval/predictions.csv", newline="", encoding="utf-8") as f:
        app = {(r["job"], r["skill"]): r["app_status"] for r in csv.DictReader(f)}
    same = false_credit = missed_credit = total = 0
    with open("eval/to_label.csv", newline="", encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            human = r["human_status"].strip().lower()
            if human not in RANK:
                continue                                     # row not labelled yet
            predicted = app[(r["job"], r["skill"])]
            total += 1
            if RANK[predicted] == RANK[human]:
                same += 1
            elif RANK[predicted] > RANK[human]:
                false_credit += 1                            # app gave you more credit than you deserve
            else:
                missed_credit += 1                           # app gave you less credit than you deserve
    if total == 0:
        sys.exit("No labelled rows found. Fill human_status in eval/to_label.csv first.")
    print(f"skills labelled : {total}")
    print(f"agreement       : {same}/{total} = {100 * same / total:.0f}%")
    print(f"false credit    : {false_credit}/{total} = {100 * false_credit / total:.0f}%  (app said you have a skill you do not)")
    print(f"missed credit   : {missed_credit}/{total} = {100 * missed_credit / total:.0f}%  (app missed a skill you do have)")


if len(sys.argv) >= 4 and sys.argv[1] == "generate":
    generate(sys.argv[2], sys.argv[3])
elif len(sys.argv) == 2 and sys.argv[1] == "score":
    score()
else:
    print("usage:  python evaluate.py generate data.csv eval\\kiran.pdf     or     python evaluate.py score")
