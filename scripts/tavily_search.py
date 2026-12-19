"""Optional Tavily Search adapter. Writes a search_run-compatible JSON record."""
import argparse
import json
import os
import sys
import urllib.error
import urllib.request


def search(query, *, depth="basic", domains=(), limit=10, timeout=30, snippets=False):
    token = os.getenv("TAVILY_API_KEY")
    if not token:
        raise ValueError("set TAVILY_API_KEY in the calling environment")
    if not query.strip():
        raise ValueError("empty query")
    payload = dict(query=query, search_depth=depth, max_results=limit, include_usage=True,
                   include_answer=False, include_domains=list(domains))
    req = urllib.request.Request("https://api.tavily.com/search", json.dumps(payload).encode(),
                                 headers={"Authorization": "Bearer " + token, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.load(resp)
    rows = []
    for i, result in enumerate(data["results"][:limit], 1):
        row = dict(rank=i, url=result["url"], title=result.get("title", ""))
        if snippets:
            row["snippet"] = (result.get("content") or "")[:500]
        rows.append(row)
    return dict(provider="tavily", query=query, scope=",".join(sorted(domains)) + "/" + depth,
                status="applied" if rows else "empty", results=rows, usage=data.get("usage"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("query")
    parser.add_argument("--depth", choices=["basic", "advanced"], default="basic")
    parser.add_argument("--domain", action="append", default=[])
    parser.add_argument("--limit", type=int, choices=range(1, 21), default=10)
    args = parser.parse_args()
    try:
        result = search(args.query, depth=args.depth, domains=args.domain, limit=args.limit)
    except ValueError as err:
        parser.exit(2, str(err) + "\n")
    except urllib.error.HTTPError as err:
        parser.exit(1, f"Tavily returned HTTP {err.code}\n")
    except (OSError, ValueError, KeyError, TypeError) as err:
        parser.exit(1, f"Tavily response unavailable ({type(err).__name__})\n")
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(dict(searches=[result]), ensure_ascii=False))


if __name__ == "__main__":
    main()
