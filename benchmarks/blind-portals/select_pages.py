"""Select two distinct pages from each arm, preserving rankings for the audit."""
import argparse
import hashlib
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
ARMS = ("google", "naver", "adaptive")


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def select(rows, case):
    from scripts.search_run import analyze, source_key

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
    from scripts.search_run import source_key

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


def verified_bytes(path, expected):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError(f"Snapshot integrity check failed for {path.name}")
    return data


def prospective_select(capture):
    """Use an explicit, completed capture and its own immutable ranking source."""
    capture = Path(capture).resolve()
    work = capture.parent
    run_root = ROOT / "runs" / "blind-portals"
    if work.parent != run_root or not work.name.startswith("prospective-") or capture.name != "prospective.json":
        raise ValueError("Expected a prospective capture in runs/blind-portals/prospective-<run>/")
    meta = load(work / "prospective-manifest.json")
    if meta["schema"] != 1 or meta["stage"] != "prospective" or meta["run"] != work.name:
        raise ValueError("Invalid prospective capture manifest")
    if (work / "open.lock").exists():
        raise ValueError("Prospective opening has already started")
    rows = json.loads(verified_bytes(capture, meta["captureSha256"]))
    cases = json.loads(verified_bytes(work / "cases.snapshot.json", meta["casesSha256"]).decode("utf-8-sig"))
    ranker = verified_bytes(work / "search_run.snapshot.py", meta["ranker"]["sha256"])
    paths = {}
    valid_states = {"applied", "empty", "blocked", "unverified"}
    for row in rows:
        key = (row["case"], row["arm"], row["step"])
        status = row["status"]
        results = row["results"]
        if (key in paths or status not in valid_states or row["verified"] != (status in {"applied", "empty"})
                or bool(results) != (status == "applied") or len(results) > 10):
            raise ValueError("Invalid prospective search observation")
        paths[key] = row
    expected = {(c["id"], arm, step) for c in cases for arm in ARMS for step in range(2)}
    if len(expected) != len(cases) * 6 or set(paths) != expected:
        raise ValueError("Incomplete prospective capture")

    frozen = {"__name__": "prospective_ranker", "__file__": str(work / "search_run.snapshot.py")}
    exec(compile(ranker, frozen["__file__"], "exec"), frozen)
    frozen_key = frozen["source_key"]
    selections, opens = {}, []
    for c in cases:
        case_id = c["id"]
        selections[case_id] = {}
        for arm in ARMS:
            lists = [paths[case_id, arm, step] for step in range(2)]
            seen, chosen = set(), []
            if arm == "adaptive":
                searches = [dict(provider=r["portal"], scope=r["channel"], query=r["query"],
                                 status=r["status"], results=r["results"]) for r in lists]
                order = frozen["analyze"](dict(intent="firsthand", searches=searches,
                                                subject_terms=c["subject"], topic_terms=c["terms"]))["read_order"]
                for item in order:
                    path = item["path"]
                    row = next(r for r in lists if (r["portal"], r["channel"], r["query"]) ==
                               (path["provider"], path["scope"], path["query"]) and
                               any(hit["url"] == item["url"] and hit["rank"] == path["rank"] for hit in r["results"]))
                    chosen.append((item["url"], row["step"]))
                    if len(chosen) == 2:
                        break
            else:
                for row in lists:
                    for hit in row["results"]:
                        url = hit["url"]
                        key = frozen_key(url)
                        if key not in seen:
                            seen.add(key)
                            chosen.append((url, row["step"]))
                            break
            selections[case_id][arm] = []
            for slot, (url, step) in enumerate(chosen):
                # Distinct blind IDs preserve arm-specific access, even when a URL repeats across arms.
                identity = json.dumps([case_id, arm, frozen_key(url)], ensure_ascii=False)
                doc_id = hashlib.sha256(identity.encode()).hexdigest()[:14]
                selections[case_id][arm].append(doc_id)
                opens.append(dict(id=doc_id, question=c["question"], url=url, arm=arm,
                                  case=case_id, step=step, slot=slot))
    digests = {"captureSha256": meta["captureSha256"]}
    for suffix, value in [("opens", opens), ("selections", selections)]:
        content = (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode()
        (work / f"prospective-{suffix}.json").write_bytes(content)
        digests[suffix] = hashlib.sha256(content).hexdigest()
    (work / "selection-checkpoint.json").write_text(json.dumps(digests) + "\n", encoding="utf8")


if __name__=="__main__":
    ap=argparse.ArgumentParser()
    ap.add_argument("stage", choices=["initial","corrected","reserve","additional","live","prospective"])
    ap.add_argument("name")
    ap.add_argument("--capture")
    ap.add_argument("--output-dir", type=Path, default=HERE)
    a=ap.parse_args()
    if a.stage == "prospective":
        if not a.capture or a.name != "prospective":
            ap.error("prospective selection requires name 'prospective' and --capture")
        prospective_select(a.capture)
    else:
        prepare(a.stage,a.name,a.capture,a.output_dir)
