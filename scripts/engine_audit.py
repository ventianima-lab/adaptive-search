"""Offline diagnosis of a search result against human-checked original articles."""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import sys
from urllib.parse import urlsplit


def summarize(report, review, counter=None):
    """A target can be known without being a valid answer. Only direct reads earn credit."""
    if __package__:
        from .engine import identity, public_url
    else:
        from engine import identity, public_url

    def key(url):
        if not public_url(url):
            raise ValueError("invalid public evidence URL")
        return identity(public_url(url))

    targets={}
    for url in review.get("targets", []):
        targets.setdefault(key(url),public_url(url))
    direct = {key(url) for url in review.get("direct", [])}
    reads = {}
    failures = Counter()
    duplicates = set()
    passages = []
    for row in report["opens"]:
        article = key(row["url"])
        reads.setdefault(article, []).append(row)
        if row["status"] != "body-read":
            failures[row["status"]] += 1
        if "near_duplicate_of" in row:
            duplicates.add(article)
        passages.extend(p["text"] for p in row.get("passages", []))
    success = {article for article,rows in reads.items() if any(r["status"]=="body-read" for r in rows)}
    if direct-success:
        raise ValueError("a confirmation must have a successful body read in this run")
    provided = {k for k,rows in reads.items() if any(r.get("origin")=="provided" and
                r["status"]=="body-read" for r in rows)}
    copies = {doc for doc in duplicates & direct if any(r.get("near_duplicate_of") and
              key(r["near_duplicate_of"]) in direct for r in reads[doc])}
    direct -= copies

    paths, catalog_paths, first_urls = {}, {}, {}
    search_rows = []
    for index,row in enumerate(report["searches"],1):
        candidates = row["results"] if row["status"]=="applied" else []
        listed = {key(r["url"]) for r in candidates}
        fresh = listed-paths.keys()
        for r in candidates:
            article=key(r["url"])
            if article in paths:
                continue
            paths[article]=[index,r["rank"]]
            first_urls[article]=public_url(r["url"])
        search_rows.append((index,row,listed,fresh))

    # An observed outbound catalog link is neither a search attempt nor a
    # user-provided detail URL. Require a successfully read parent in this run.
    parent_reads = {}
    for index,row in enumerate(report["opens"],1):
        if row["status"]=="body-read":
            parent_reads.setdefault(key(row["url"]),index)
    for row in report.get("catalog_links",[]):
        if row.get("provider")!="catalog-link" or row.get("status")!="applied":
            continue
        parent=public_url(row.get("scope"))
        read_index=parent_reads.get(key(parent)) if parent else None
        if read_index is None:
            continue
        source=urlsplit(parent)
        for r in row["results"]:
            detail=public_url(r["url"])
            if not detail:
                continue
            target=urlsplit(detail)
            if (source.scheme,source.netloc)!=(target.scheme,target.netloc) or target.scheme!="https":
                continue
            article=key(detail)
            if article==key(parent):
                continue
            catalog_paths.setdefault(article,dict(parent_open=read_index,parent_url=parent,rank=r["rank"]))
            first_urls.setdefault(article,detail)

    observed=set(first_urls)
    discovered={k for k in observed if any(r.get("origin")=="discovered" and
                r["status"]=="body-read" for r in reads.get(k, []))}
    hits=direct & discovered
    catalog_only=catalog_paths.keys()-paths.keys()
    catalog=dict(new=len(catalog_only),also_in_search=len(catalog_paths.keys() & paths.keys()),
                 read=len(catalog_only & discovered),confirmed=len(catalog_only & hits))
    routes,hosts,steps={},{},[]
    for index,row,listed,fresh in search_rows:
        provider=row["provider"]
        route=provider+":"+row["scope"] if provider not in ("dcinside","naver-cafe") else provider
        signal=routes.setdefault(route,Counter())
        signal["attempts"]+=1
        signal["applied"]+=int(row["status"]=="applied")
        signal["new"]+=len(fresh)
        signal["read"]+=len(fresh & discovered)
        signal["confirmed"]+=len(fresh & hits)
        steps.append(dict(search=index,route=route,new=len(fresh),repeated=len(listed)-len(fresh),
                          first_credit=len(fresh & hits),status=row["status"]))
    for article,url in first_urls.items():
        # Private report only. Learning state deliberately keeps no domains.
        website=hosts.setdefault(urlsplit(url).hostname,Counter())
        website["unique"]+=1
        website["read"]+=int(article in success)
        website["confirmed"]+=int(article in hits)
    reasons=[]
    for article in targets:
        records=reads.get(article,[])
        if article in provided and article not in discovered:
            stage="provided-read-only"
        elif article not in observed:
            stage="absent-from-observed-results"
        elif not records:
            stage="not-opened"
        elif article not in success:
            stage="read-failed"
        elif article in copies or (article in duplicates and article not in direct):
            stage="possible-copy"
        elif article not in hits:
            stage="relevance-unconfirmed"
        else:
            stage="confirmed"
        reasons.append(dict(url=targets[article],first_path=paths.get(article),
                            first_catalog_path=catalog_paths.get(article),stage=stage,
                            opened=[r["status"] for r in records]))
    cost = report["budget"]
    evidence = "\n".join(passages)
    unit = len(hits)
    tokens=counter(evidence) if counter else None
    return dict(schema=1,intent=report["intent"],by_search=steps,by_route=routes,by_site=hosts,catalog=catalog,
                failures=failures,targets=reasons,unique_confirmed=unit,provided_confirmed=len((direct & provided)-hits),
                missing_together=report.get("missing_together",[]),context_chars=cost["context_chars"],
                context_tokens=tokens,seconds_per_hit=round(cost["elapsed_s"]/unit,3) if unit else None,
                tokens_per_hit=round(tokens/unit) if unit and tokens is not None else None,
                credits=sum(x.get("credits") or 0 for x in report["searches"]))


def profile(audits):
    """Aggregate reviewed runs only. Never store query strings, site names, URLs or articles."""
    if __package__:
        from .engine_routes import INTENTS
    else:
        from engine_routes import INTENTS
    totals = {}
    for report in audits:
        key=report["intent"]
        if key not in INTENTS:
            raise ValueError("invalid audit intent")
        for route,stats in report["by_route"].items():
            if route not in {"google:web","naver:blog","naver:cafe","naver:integrated","daum:web","daum:cafe",
                             "github:repos","tavily:web"}:
                continue
            counts={k:stats.get(k,0) for k in ("attempts","read","confirmed","new","applied")}
            if any(type(v) is not int or v<0 for v in counts.values()):
                raise ValueError("invalid audit route counter")
            group=totals.setdefault(key,{}).setdefault(route,Counter())
            group.update(counts)
    return dict(schema=1,intents=totals)


def prioritize(routes, intent, stats):
    """Reorder only already allowed alternatives after the primary source."""
    if not stats or stats.get("schema")!=1:
        return routes
    by_route=stats.get("intents",{}).get(intent,{})
    def score(route):
        r=by_route.get(route,{})
        n,hits=r.get("read",0),r.get("confirmed",0)
        if type(n) is not int or type(hits) is not int or not 0<=hits<=n:
            raise ValueError("invalid route profile")
        # Beta prior tempers the signal from a handful of judgments.
        return (hits+2)/(n+4)
    return (*routes[:1],*sorted(routes[1:],key=score,reverse=True))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("files",type=Path,nargs="+")
    p.add_argument("--profile",action="store_true",help="only anonymous aggregate route counters from audits")
    p.add_argument("--tokens",action="store_true",help="use optional tiktoken o200k_base, may fetch vocabulary")
    args=p.parse_args()
    try:
        files=[json.loads(path.read_text(encoding="utf-8-sig")) for path in args.files]
        if args.profile:
            result=profile(files)
        else:
            if len(files)!=2:
                p.error("expected an engine run and a review with targets/direct arrays")
            count=None
            if args.tokens:
                import tiktoken
                encoding=tiktoken.get_encoding("o200k_base")
                def count(value):
                    return len(encoding.encode_ordinary(value))
            result=summarize(*files,counter=count)
        sys.stdout.reconfigure(encoding="utf-8")
        print(json.dumps(result,ensure_ascii=False,indent=2))
    except (OSError,ValueError,TypeError,KeyError,ImportError,AttributeError) as e:
        p.error("invalid or unavailable input: "+type(e).__name__)


if __name__=="__main__":
    main()
