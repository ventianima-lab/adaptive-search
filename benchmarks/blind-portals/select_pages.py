"""Select two distinct pages from each arm, preserving rankings for the audit."""
import argparse
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
from scripts.search_run import analyze, source_key


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def select(rows, case):
    selected = {}
    for arm in ("google", "naver", "adaptive"):
        lists = [r for r in rows if r["arm"] == arm and r["case"] == case["id"]]
        if len(lists) != 2 or not all(r["verified"] for r in lists):
            raise ValueError(f"Incomplete {case['id']} {arm}")
        if arm == "adaptive":
            searches = [dict(provider=r["portal"], scope=r["channel"], query=r["query"],
                             status="applied" if r["results"] else "unverified", results=r["results"]) for r in lists]
            order = analyze(dict(intent="firsthand", searches=searches, subject_terms=case["subject"],
                                 topic_terms=case["terms"]))["read_order"]
            selected[arm] = [r["url"] for r in order[:2]]
        else:
            urls = {}
            for r in lists:
                for result in r["results"]:
                    key = source_key(result["url"])
                    if key not in urls:
                        urls[key] = result["url"]
                        break
            selected[arm] = list(urls.values())
    return selected


def page_id(case, url):
    return hashlib.sha256((case+"|"+source_key(url)).encode()).hexdigest()[:14]


def prepare(stage, name, capture=None, archive=HERE):
    cases = load(HERE / ({"additional":"additional-cases.json","live":"live-cases.json"}.get(stage,"cases.json")))
    rows = load(Path(capture) if capture else HERE / (stage+".json"))
    manifest, pages = {}, {}
    for c in cases:
        if not any(r["case"] == c["id"] for r in rows):
            continue
        arms = select(rows,c)
        manifest[c["id"]] = {arm:[page_id(c["id"],u) for u in urls] for arm,urls in arms.items()}
        for arm,urls in arms.items():
            for u in urls:
                key = page_id(c["id"],u)
                # Separate arm-specific navigation contexts on live trials.
                doc_key = (key, arm) if stage=="live" else key
                pages[doc_key] = dict(id=key,question=c["question"],url=u,arm=arm,case=c["id"])
    (archive/(name+"-selections.json")).write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    work = ROOT/"runs"/"blind-portals"
    work.mkdir(parents=True,exist_ok=True)
    (work/(name+"-opens.json")).write_text(json.dumps([pages[k] for k in sorted(pages)],ensure_ascii=False),encoding="utf8")


if __name__=="__main__":
    ap=argparse.ArgumentParser()
    ap.add_argument("stage", choices=["initial","corrected","reserve","additional","live"])
    ap.add_argument("name")
    ap.add_argument("--capture")
    ap.add_argument("--output-dir", type=Path, default=HERE)
    a=ap.parse_args()
    prepare(a.stage,a.name,a.capture,a.output_dir)
