"""Convert a sealed private run and independent labels to a minimal public scorecard."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path

from score import evaluate

CODES = {
    "experience",
    "off-topic",
    "question",
    "guide",
    "promotion",
    "missing-outcome",
    "other-author",
    "unclear",
}


def sha(value):
    return hashlib.sha256(value).hexdigest()


def read(path, expected=None):
    raw = path.read_bytes()
    if expected and sha(raw) != expected:
        raise ValueError(f"digest mismatch for {path.name}")
    return json.loads(raw.decode("utf-8-sig"))


def write(path, payload):
    path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def validate(items, labels):
    """No silently missing votes or positives without a quote from the blinded body."""
    source = {i["id"]: i["body"] for i in items}
    if (
        len(source) != len(items)
        or len(labels) != len(items)
        or {x["id"] for x in labels} != set(source)
    ):
        raise ValueError("incorrect ballot IDs")
    for row in labels:
        if row["label"] not in ("direct", "other") or row["code"] not in CODES:
            raise ValueError("invalid label or reason code")
        if (row["label"] == "direct") != (row["code"] == "experience"):
            raise ValueError("inconsistent reason")
        if row["label"] == "direct":
            for name in ["action", "outcome"]:
                quote = row.get(name, "").strip()
                if len(quote) < 3 or len(quote) > 120 or quote not in source[row["id"]]:
                    raise ValueError("check private witness for " + row["id"])


def convert(folder):
    import tiktoken
    from engine import identity

    enc = tiktoken.get_encoding("o200k_base")
    seal = read(folder / "seal.json")
    selection = read(folder / "selection.json", seal["selection"])
    manifest = read(folder / "manifest.json", seal["manifest"])
    votes = {}
    tokens = {}
    for name, expected in seal["packets"].items():
        items = read(folder / "blind" / name, expected)
        labels = read(folder / "labels" / name)
        validate(items, labels)
        for item in items:
            tokens[item["id"]] = len(enc.encode_ordinary(item["body"]))
        votes.update({v["id"]: v for v in labels})
    if set(votes) != {
        r["packet"]
        for c in selection
        for a in c["arms"].values()
        for r in a["opens"]
        if "packet" in r
    }:
        raise ValueError("unmapped packet")
    calls = Counter()
    results = []
    for case in selection:
        q = case["case"]
        calls.update(case["physical_calls"])

        def key(url):
            return sha((q["id"] + "\n" + identity(url)).encode())[:20]

        arms = {}
        for arm, trace in case["arms"].items():
            searches = []
            for step in trace["searches"]:
                searches.append(
                    {
                        "route": step["provider"] + ":" + step["scope"],
                        "query": step["query"],
                        "elapsed_s": step["elapsed_s"],
                        "status": step["status"],
                        "credits": step["credits"],
                        "docs": {key(x["url"]): x["rank"] for x in step["results"]},
                    }
                )
            opens = []
            for item in trace["opens"]:
                packet = item.get("packet")
                decision = votes.get(packet, {})
                opens.append(
                    {
                        "doc": key(item["url"]),
                        "packet": packet,
                        "elapsed_s": item["elapsed_s"],
                        "status": item["status"],
                        "tokens": tokens.get(packet, 0),
                        "label": decision.get("label", "unread"),
                        "code": decision.get("code"),
                    }
                )
            out = {
                "searches": searches,
                "opens": opens,
                "elapsed_s": trace["elapsed_s"],
            }
            if arm == "engine":
                out.update(context_chars=trace["context_chars"], stop=trace["stop"])
            arms[arm] = out
        results.append({"id": q["id"], "arms": arms})
    summary = evaluate(results)
    info = {
        "started_utc": manifest["started_utc"],
        "sealed_utc": seal["created_utc"],
        "runtime": manifest["files"],
        "protocol": manifest["protocol"],
        "cases": manifest["cases"],
        "selection": seal["selection"],
        "seal": sha((folder / "seal.json").read_bytes()),
        "labels": {
            name: sha((folder / "labels" / name).read_bytes())
            for name in seal["packets"]
        },
        "requests_after_sharing": calls,
        "charged_credits": sum(c["credits"] for c in selection),
        "unique_packets": len(votes),
        "tokenizer": "tiktoken 0.12.0 o200k_base",
    }
    return results, summary, info


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("private_run", type=Path)
    p.add_argument("public_folder", type=Path)
    args = p.parse_args()
    src = args.private_run.resolve()
    dst = args.public_folder.resolve()
    sys.path.insert(0, str(src / "frozen"))
    results, summary, info = convert(src)
    source = src.parent / "sealed" / (src.name + ".json")
    read(source, info["cases"])
    if re.search(
        r"(?i)https?://|(?:session|token|auth|art)=|[a-z0-9]+@[a-z]+[.]",
        json.dumps(results),
    ):
        p.error("unexpected public fields")
    dst.mkdir(parents=True, exist_ok=True)
    (dst / "questions.json").write_bytes(source.read_bytes())
    write(dst / "records.json", results)
    write(dst / "summary.json", summary)
    write(dst / "manifest.json", info)
    print("Scored", len(results), "questions", info["unique_packets"], "unique bodies")


if __name__ == "__main__":
    main()
