"""Reproduce the paired first-open comparison from the recorded, identical result lists."""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from scripts.search_run import analyze

TOPICS = {
    "earbuds": ["배터리", "방전", "빨리 닳"],
    "keyboard": ["채터링", "중복입력", "중복 입력", "두번", "두 번"],
    "boots": ["밑창", "창갈이", "아웃솔"],
    "luggage": ["바퀴", "휠"],
    "zipper": ["지퍼", "자크", "슬라이더"],
    "washer": ["탈수", "소음", "소리"],
}


def load_cases():
    cases = {}
    for file, archived in [(HERE.parent / "followup/earbuds.capture.json", True),
                           (HERE / "capture.json", False), (HERE / "forward.json", False)]:
        for row in json.loads(file.read_text(encoding="utf-8-sig"))["results"]:
            if archived and row["arm"] != "adaptive_breadth":
                continue
            case = "earbuds" if archived else row["arm"]
            candidates = [dict(item, rank=item.get("rank", i)) for i, item in enumerate(row["results"], 1)]
            cases.setdefault(case, []).append(dict(provider=row["engine"], query=row["query"],
                status="applied" if row["result_status"] == "parsed" else "unverified", results=candidates))
    return cases


def compare():
    samples = []
    for case, searches in load_cases().items():
        for search in searches:
            if search["status"] != "applied":
                samples.append(dict(case=case, query=search["query"], status=search["status"]))
                continue
            ranked = analyze(dict(intent="firsthand", topic_terms=TOPICS[case], searches=[search]))
            choice = ranked["read_order"][0]
            samples.append(dict(case=case, query=search["query"], provider=search["provider"],
                                first=search["results"][0], selected=choice["path"], reason=choice["reason"]))
    return samples


def pooled():
    samples = {}
    for case, searches in load_cases().items():
        ranked = analyze(dict(intent="firsthand", topic_terms=TOPICS[case], searches=searches))
        samples[case] = {key: [row["url"] for row in ranked[key][:3]] for key in ("ranked", "read_order")}
    return samples


def score():
    judgments = json.loads((HERE / "judgments.json").read_text(encoding="utf8"))

    def count(urls):
        return sum(judgments[url]["verdict"] == "direct" for url in urls)

    result = {}
    for case, arms in pooled().items():
        selections = [row for row in compare() if row["case"] == case and "selected" in row]
        result[case] = {
            "verified_lists": len(selections),
            "per_query": {key: count([row[key]["url"] for row in selections]) for key in ("first", "selected")},
            "pool": {key: count(urls) for key, urls in arms.items()},
        }
    subject_run = dict(intent="firsthand", searches=load_cases()["zipper"],
                       topic_terms=TOPICS["zipper"], subject_terms=["가방", "백팩", "배낭"])
    bag_urls = [row["url"] for row in analyze(subject_run)["read_order"][:3]]
    return {"cases": result, "zipper_with_subject": {"verified": count(bag_urls), "urls": bag_urls}}


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf8")
    print(json.dumps(score(), ensure_ascii=False, indent=2))
