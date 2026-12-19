"""Capture prospective search comparisons. Private files belong outside the public report."""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
import secrets
import shutil
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PROTOCOL = Path(__file__).with_name("protocol.md")
BASE = "3a227cecad1b60220e95a18538d183b8dd0d657e"
ENGINES = ("google", "naver", "tavily", "previous", "engine")
DEPENDENCIES = (
    "engine.py",
    "engine_audit.py",
    "engine_comments.mjs",
    "engine_korea.mjs",
    "engine_portals.mjs",
    "engine_routes.py",
    "engine_sites.mjs",
    "image_text.py",
    "korean_portals.mjs",
    "search_run.py",
    "read_article.py",
    "search_quality.py",
    "tavily_search.py",
    "windows_ocr.ps1",
)
LIMIT = 10
N = 2
SECONDS = 120


def digest(content):
    return hashlib.sha256(
        content if isinstance(content, bytes) else content.encode()
    ).hexdigest()


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".writing")
    tmp.write_text(
        json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    tmp.replace(path)


def freeze(folder, casefile):
    # Capture exactly what runs here, including unstaged integration code.
    fixture = folder / "frozen"
    spec = folder / "manifest.json"
    if not spec.exists():
        fixture.mkdir(parents=True, exist_ok=True)
        for filename in DEPENDENCIES:
            shutil.copyfile(ROOT / "scripts" / filename, fixture / filename)
        shutil.copyfile(__file__, fixture / "run.py")
        previous = subprocess.check_output(
            ["git", "show", BASE + ":scripts/search_run.py"], cwd=ROOT
        )
        (fixture / "previous.py").write_bytes(previous)
        save(
            spec,
            {
                "started_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "base": BASE,
                "cases": digest(casefile.read_bytes()),
                "protocol": digest(PROTOCOL.read_bytes()),
                "files": {
                    p.name: digest(p.read_bytes())
                    for p in sorted(fixture.iterdir())
                    if p.is_file()
                },
            },
        )
    manifest = load(spec)
    assert manifest["cases"] == digest(casefile.read_bytes())
    assert manifest["protocol"] == digest(PROTOCOL.read_bytes())
    assert manifest["files"]["run.py"] == digest(Path(__file__).read_bytes())
    for name, expected in manifest["files"].items():
        if digest((fixture / name).read_bytes()) != expected:
            raise ValueError("the frozen runtime changed")
    return fixture


def clean_card(row, api):
    url = api.public_url(row.get("url"))
    if not url:
        return None
    return {
        "rank": row["rank"],
        "url": url,
        "title": api.scrub(row.get("title"))[:300],
        "snippet": api.scrub(row.get("snippet"))[:500],
    }


def clean_body(text, api):
    value = re.sub(r"""https?://[^\s<>]+""", "[link]", api.scrub(text))
    value = re.sub(
        r"(?i)\b(?:art|rvid|session|token|auth|sig|key)=[^&\s]+", "[private]", value
    )
    return re.sub(r"\n[ \t\n]*\n", "\n\n", value).strip()


class Session:
    """One observation per query and access path. Per-arm navigation state is isolated."""

    def __init__(self, api, live, restricted):
        self.api = api
        self.live = live
        self.live.blocked.update(restricted)
        self.cache = {}
        self.bodies = {}
        self.routes = Counter()
        self.credits = 0

    def ask(self, key, call):
        if key not in self.cache:
            start = time.monotonic()
            response, refs = call()
            elapsed = time.monotonic() - start
            self.cache[key] = (response, refs, elapsed)
            self.routes[key[0]] += 1
            if key[0] == "tavily":
                self.credits += (response.get("usage") or {}).get("credits") or 0
        return self.cache[key]

    def packet(self, identity, text):
        body = clean_body(text, self.api)
        # Repeated opens of the same article in the same question get one verdict.
        key = (identity, digest(body))
        if key not in self.bodies:
            self.bodies[key] = {"id": secrets.token_hex(8), "body": body}
        return self.bodies[key]["id"]


class Arm:
    def __init__(self, session):
        self.s = session
        self.blocked = set()
        self.refs = {}
        self.queries = []
        self.reads = []
        self.elapsed = 0

    def allowance(self, timeout):
        return max(0, min(timeout, SECONDS - self.elapsed, 25))

    def charge(self, delay, timeout):
        left = self.allowance(timeout)
        self.elapsed += min(delay, left)
        return delay <= left

    def search(self, provider, scope, query, limit=LIMIT, timeout=25):
        assert len(self.queries) < N and limit == LIMIT
        s = self.s
        left = self.allowance(timeout)

        def request():
            s.live.referrals = {}
            if left <= 0:
                return {"status": "timeout"}, {}
            raw = s.live.search(provider, scope, query, limit, left)
            return raw, s.live.referrals.copy()

        raw, refs, delay = s.ask((provider, scope, query, limit), request)
        if not self.charge(delay, timeout):
            raw, refs = {"status": "timeout"}, {}
        if raw["status"] == "blocked" or provider in s.live.blocked:
            self.blocked.add(provider)
        cards = []
        seen = set()
        for row in raw.get("results", [])[:limit]:
            card = clean_card(row, s.api)
            if not card or s.api.identity(card["url"]) in seen:
                continue
            seen.add(s.api.identity(card["url"]))
            cards.append(card)
            if card["url"] in refs:
                self.refs.setdefault(card["url"], refs[card["url"]])
        status = raw["status"]
        if status == "applied" and not cards:
            status = "results-unverified"
        data = {
            "provider": provider,
            "scope": scope,
            "query": query,
            "results": cards,
            "status": status,
            "elapsed_s": round(min(delay, left), 4),
            "credits": (raw.get("usage") or {}).get("credits"),
        }
        if raw.get("http_status"):
            data["http_status"] = raw["http_status"]
        self.queries.append(data)
        return data

    def open(self, url, timeout=25):
        assert len(self.reads) < N
        s = self.s
        identity = s.api.identity(url)
        left = self.allowance(timeout)

        def request():
            s.live.referrals = self.refs.copy()
            if left <= 0:
                return {"status": "timeout"}, {}
            return s.live.open(url, left), {}

        raw, _, delay = s.ask(("open", identity, self.refs.get(url, url)), request)
        if not self.charge(delay, timeout):
            raw = {"status": "timeout"}
        doc = s.api.parse_document(raw, url)
        rec = {
            "url": url,
            "status": doc["status"],
            "elapsed_s": round(min(delay, left), 4),
        }
        if rec["status"] == "body-read":
            rec["packet"] = s.packet(identity, doc["body"])
            rec["body_chars"] = len(doc["body"])
        self.reads.append(rec)
        return raw

    def close(self):
        pass

    def report(self):
        return {
            "searches": self.queries,
            "opens": self.reads,
            "elapsed_s": round(self.elapsed, 4),
        }


def old_next(previous, case, first):
    q = case["query"]
    rows = first["results"]
    if first["status"] == "applied":
        decision = previous.plan_followup(
            {
                "query": q,
                "results": rows,
                "topic_terms": case["terms"],
                "subject_terms": case["subject"],
            }
        )
        if decision["use_broad_google"]:
            base = q.removesuffix("후기").rstrip()
            return "google", "web", base + (" 후기" if base == q else " 경험담")
    pivot = next(
        (t for r in rows for t in case["pivots"] if t in r["title"] and t not in q), ""
    )
    base = q.removesuffix(" 후기").rstrip()
    suffix = "경험담" if base != q and not pivot else "후기"
    return "naver", case["channel"], " ".join(x for x in (base, pivot, suffix) if x)


def run_arm(name, c, arm, previous):
    q = c["query"]
    if name == "engine":
        result = arm.s.api.run(
            q,
            arm,
            intent="firsthand",
            searches=N,
            opens=N,
            result_limit=LIMIT,
            seconds=SECONDS,
        )
        return dict(
            **arm.report(),
            context_chars=result["budget"]["context_chars"],
            stop=result["stop"],
            ranked=[
                {k: row.get(k) for k in ("url", "reasons", "score")}
                for row in result["ranked"]
            ],
        )
    if name == "previous":
        first = arm.search("google", "web", q)
        arm.search(*old_next(previous, c, first))
        traces = [r for r in arm.queries if r["status"] == "applied"]
        ranked = previous.analyze(
            {
                "searches": traces,
                "intent": "firsthand",
                "topic_terms": c["terms"],
                "subject_terms": c["subject"],
            }
        )["read_order"]
        selected = []
        seen = set()
        for item in ranked:
            key = arm.s.api.identity(item["url"])
            if key not in seen:
                selected.append(item["url"])
                seen.add(key)
    else:
        selected = []
        seen = set()
        for query in (q, q + " 후기"):
            r = arm.search(name, "integrated" if name == "naver" else "web", query)
            for row in r["results"]:
                key = arm.s.api.identity(row["url"])
                if key not in seen:
                    selected.append(row["url"])
                    seen.add(key)
                    break
    for url in selected[:N]:
        arm.open(url)
    return arm.report()


def capture(case, api, previous, restricted):
    session = Session(api, api.Live(), restricted)
    order = list(ENGINES)
    random.Random(case["id"]).shuffle(order)
    arms = {}
    try:
        for name in order:
            arms[name] = run_arm(name, case, Arm(session), previous)
            if session.live.failure == "user-control":
                raise RuntimeError("user took over browser")
    finally:
        result = session.live.close()
        if result.get("status") not in {"finished", "not-used"}:
            raise RuntimeError("browser cleanup needs attention: " + session.live.space)
    restricted.update(session.live.blocked)
    return {
        "case": case,
        "arms": arms,
        "physical_calls": session.routes,
        "credits": session.credits,
        "blocked": sorted(restricted),
        "bodies": list(session.bodies.values()),
    }


def seal(folder, rows):
    packets = []
    selections = []
    for row in rows:
        q = row["case"]["question"]
        packets.extend(dict(question=q, **p) for p in row["bodies"])
        selections.append({k: v for k, v in row.items() if k != "bodies"})
    random.SystemRandom().shuffle(packets)
    if len({p["id"] for p in packets}) != len(packets):
        raise ValueError("blind IDs must be unique")
    save(folder / "selection.json", selections)
    blind = folder / "blind"
    files = {}
    # Separate small reading batches. Body, question and random ID only.
    for start in range(0, len(packets), 20):
        path = blind / f"{start // 20 + 1:03d}.json"
        save(path, packets[start : start + 20])
        files[path.name] = digest(path.read_bytes())
    save(
        folder / "seal.json",
        {
            "created_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "selection": digest((folder / "selection.json").read_bytes()),
            "manifest": digest((folder / "manifest.json").read_bytes()),
            "packets": files,
        },
    )
    print(
        "sealed",
        digest((folder / "seal.json").read_bytes()),
        len(packets),
        "articles",
        len(files),
        "batches",
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("casefile", type=Path)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--sha256", required=True)
    parser.add_argument(
        "--through", type=int, help="stop after this many questions for a health check"
    )
    args = parser.parse_args()
    casefile = args.casefile.resolve()
    folder = args.folder.resolve()
    if (folder / "seal.json").exists():
        parser.error("this trial has already been sealed")
    if args.sha256 != digest(casefile.read_bytes()):
        parser.error("unrecognized input digest")
    cases = load(casefile)
    assert len({c["id"] for c in cases}) == len(cases)
    frozen = freeze(folder, casefile)
    sys.path.insert(0, str(frozen))
    import engine
    import previous

    for c in cases:
        assert c["query"] == engine.scrub(c["query"]) and c["channel"] in {
            "blog",
            "cafe",
        }
        old_next(previous, c, {"results": [], "status": "applied"})
    restricted = set()
    records = []
    for index, case in enumerate(cases, 1):
        if args.through and index > args.through:
            break
        path = folder / "private" / f"{index:03d}.json"
        if path.exists():
            rec = load(path)
            assert rec["case"] == case
            restricted.update(rec["blocked"])
        else:
            rec = capture(case, engine, previous, restricted)
            save(path, rec)
            aggregate = Counter(
                q["status"] for arm in rec["arms"].values() for q in arm["searches"]
            )
            access = Counter(
                o["status"] for arm in rec["arms"].values() for o in arm["opens"]
            )
            print(
                index,
                "of",
                len(cases),
                dict(aggregate),
                dict(access),
                "credits",
                rec["credits"],
                "paused providers",
                sorted(restricted),
                flush=True,
            )
            if "browser-unavailable" in aggregate or "user-control" in aggregate:
                raise RuntimeError("browser unavailable")
        records.append(rec)
    if len(records) == len(cases):
        seal(folder, records)


if __name__ == "__main__":
    main()
