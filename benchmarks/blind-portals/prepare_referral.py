"""Recover original search routes for the Cafe access control, without storing transport links."""
import json
from urllib.parse import urlsplit
from select_pages import HERE, ROOT, load, page_id

targets = {}
questions = {c["id"]: c["question"] for file in ["cases.json", "additional-cases.json"]
             for c in load(HERE / file)}
for name, stage in [("original","initial"), ("corrected","corrected"), ("reserve","reserve"),
                    ("additional","additional")]:
    unread = {r["id"] for r in load(HERE / f"{name}-judgments.json") if r["verdict"] == "unread"}
    manifest = load(HERE / f"{name}-selections.json")
    for row in load(HERE / f"{stage}.json"):
        case, arm = row["case"], row["arm"]
        for item in row["results"]:
            url = item["url"]
            key = page_id(case,url)
            if key not in unread or key not in manifest[case][arm]:
                continue
            if urlsplit(url).hostname not in {"cafe.naver.com", "m.cafe.naver.com"}:
                continue
            targets.setdefault(key, dict(id=key, question=questions[case], query=row["query"],
                                         portal=row["portal"], channel=row["channel"], url=url))
work = ROOT / "runs" / "blind-portals"
work.mkdir(parents=True, exist_ok=True)
(work / "referral-opens.json").write_text(json.dumps(list(targets.values()), ensure_ascii=False), encoding="utf8")
