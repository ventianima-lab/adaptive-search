"""Optional Tavily Search adapter. Writes a search_run-compatible JSON record."""
import argparse
import json
import os
import sys
import urllib.error
import urllib.request


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("query")
    parser.add_argument("--depth", choices=["basic", "advanced"], default="basic")
    parser.add_argument("--domain", action="append", default=[])
    parser.add_argument("--limit", type=int, choices=range(1, 21), default=10)
    args = parser.parse_args()
    token = os.getenv("TAVILY_API_KEY")
    if not token:
        parser.exit(2, "set TAVILY_API_KEY in the calling environment\n")
    if not args.query.strip():
        parser.error("empty query")
    payload = dict(query=args.query, search_depth=args.depth, max_results=args.limit,
                   include_usage=True, include_answer=False, include_domains=args.domain)
    req = urllib.request.Request("https://api.tavily.com/search", json.dumps(payload).encode(),
                                 headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.load(resp)
        rows = [dict(rank=i, url=r["url"], title=r.get("title", ""))
                for i, r in enumerate(data["results"], 1)]
    except urllib.error.HTTPError as err:
        parser.exit(1, f"Tavily returned HTTP {err.code}\n")
    except (OSError, ValueError, KeyError, TypeError) as err:
        parser.exit(1, f"Tavily response unavailable ({type(err).__name__})\n")
    search = dict(provider="tavily", query=args.query, scope=",".join(sorted(args.domain)) + "/" + args.depth,
                  status="applied" if rows else "empty", results=rows, usage=data.get("usage"))
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(dict(searches=[search]), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
