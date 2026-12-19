"""Reconcile comparison rows with discovered offers and official catalog checks."""
from __future__ import annotations

import argparse
from collections import defaultdict
import json
import math
from pathlib import Path
import re
import sys

if __package__:
    from .engine import public_url, scrub
else:
    from engine import public_url, scrub

AXES = ("operator", "product", "seller", "date", "option", "party")
FIELDS = ("price","discount","availability","departure","inclusions")


def nonempty(value):
    return isinstance(value,str) and bool(value.strip())


def valid_amount(value):
    return (type(value) is int and value>=0) or (type(value) is float and math.isfinite(value) and value>=0)


def currency_code(value):
    """Recognize three-letter currency syntax, not eligibility or exchange value."""
    if isinstance(value,str) and re.fullmatch(r"[A-Za-z]{3}",value.strip()):
        return value.strip().upper()
    return None


def public(value):
    return nonempty(value) and public_url(value) is not None


def indexed(rows, key):
    table={}
    for row in rows:
        if not isinstance(row,dict) or not nonempty(row.get(key)) or row[key] in table:
            raise ValueError(f"each {key} must be unique and nonempty")
        table[row[key]]=row
    return table


def identity_matches(offer,source):
    # Unknown date, option or party cannot link two different observations.
    return all(nonempty(offer.get(k)) and offer[k]==source.get(k) for k in AXES)


def official_check(item,product=None):
    if not isinstance(item,dict):
        return "missing"
    if item.get("status") in {"blocked","not-found"} and nonempty(item.get("attempt")):
        return item["status"]
    if item.get("status")!="read" or not public(item.get("url")) or not nonempty(item.get("evidence")):
        return "missing"
    if product is not None and item.get("product")!=product:
        return "different-product"
    return "read"


def audit(data):
    """Diagnosis only. Verified observations must be supplied by the caller after reading."""
    offers=indexed(data["discovered"],"id")
    decisions=indexed(data.get("decisions",[]),"id")
    official=indexed(data.get("official",[]),"operator")
    observed=indexed(data.get("observations",[]),"id")
    issues=defaultdict(list)
    pending=defaultdict(list)
    plans=[]
    statuses={}
    for extra in decisions.keys()-offers.keys():
        issues[extra].append("undiscovered-row")
    if not offers:
        issues["*"].append("no-discoveries")
    for key,row in offers.items():
        problems=issues[key]
        if not public(row.get("url")):
            problems.append("missing-source")
        operator, product=row.get("operator"), row.get("product")
        if not nonempty(operator) or not nonempty(product):
            pending[key].append("identify-operator-and-product")
        else:
            record=official.get(operator,{})
            collection=record.get("catalog")
            catalog=official_check(collection)
            matches=[p for p in record.get("products",[]) if p.get("product")==product]
            detail=official_check(matches[0],product) if len(matches)==1 else "missing"
            if catalog=="read" and not nonempty(record.get("authority")):
                problems.append("operator-identity-not-supported")
            statuses[key]={"catalog":catalog,"detail":detail}
            for step,status,phrase in (("catalog",catalog,operator+" 공식몰"),
                                      ("product",detail,operator+" "+product)):
                if status!="read":
                    target=problems if status=="missing" else pending[key]
                    target.append("official-"+step+"-"+status)
                    if phrase==scrub(phrase) and phrase not in plans:
                        plans.append(phrase)
            if row.get("direct_store") and (detail!="read" or public_url(row.get("url"))!=public_url(matches[0]["url"])):
                problems.append("official-product-link-unconfirmed")
        decision=decisions.get(key,{})
        disposition=decision.get("state")
        if disposition not in {"include","exclude","unverified"}:
            problems.append("missing-decision")
            continue
        if disposition!="include" and not nonempty(decision.get("reason")):
            problems.append("missing-reason")
        if disposition=="include" and not nonempty(decision.get("row")):
            problems.append("missing-table-row")
        if any(k in decision and decision[k]!=row.get(k) for k in AXES):
            problems.append("changed-comparison-key")
        if disposition=="include" and not all(nonempty(row.get(k)) for k in AXES):
            problems.append("incomplete-comparison-key")
        claims=decision.get("claims",{})
        if not isinstance(claims,dict):
            raise ValueError("claims must be an object")
        prices={}
        for field,ref in claims.items():
            if field not in FIELDS or not isinstance(ref,str):
                problems.append("unknown-claim")
                continue
            source=observed.get(ref,{})
            if not identity_matches(row,source) or public_url(source.get("url"))!=public_url(row.get("url")):
                problems.append(field+"-source-mismatch")
                continue
            if not nonempty(source.get("evidence")) or not nonempty(source.get("checked_at")) or source.get(field) in (None,"","unknown"):
                problems.append(field+"-unverified")
                continue
            if field in {"price","discount"}:
                code=currency_code(source.get("currency"))
                amount=source[field]
                if code is None:
                    problems.append("currency-unverified")
                if not valid_amount(amount):
                    problems.append(field+"-invalid-amount")
                if code and valid_amount(amount):
                    if field=="price" and source.get("conditional") is not True:
                        prices[field]=(amount,code)
                    elif field=="discount" and nonempty(source.get("eligibility")):
                        prices[field]=(amount,code)
            if field=="discount" and not nonempty(source.get("eligibility")):
                problems.append("discount-without-conditions")
            if field=="price" and source.get("conditional") is True:
                problems.append("conditional-as-regular")
            if field=="departure" and source[field] not in ("confirmed","unconfirmed","cancelled"):
                problems.append("departure-not-established")
            if field=="availability" and source[field] not in ("sold-out","selectable","seats-verified","unavailable"):
                problems.append("availability-not-established")
        if {"price","discount"}<=prices.keys():
            regular,regular_code=prices["price"]
            final,final_code=prices["discount"]
            if regular_code!=final_code:
                problems.append("discount-currency-mismatch")
            elif final>regular:
                problems.append("discount-above-regular")
        if disposition=="include":
            for field in data.get("required_fields",[]):
                if field not in FIELDS:
                    raise ValueError("unknown required field")
                if field not in claims:
                    pending[key].append("check-"+field)
    issues={k:sorted(set(v)) for k,v in issues.items() if v}
    pending={k:sorted(set(v)) for k,v in pending.items() if v}
    return dict(status="needs-correction" if issues else "limited" if pending else "reconciled",
                issues=issues, pending=pending, official=statuses, follow_up=plans)


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("ledger",type=Path)
    args=ap.parse_args()
    try:
        report=audit(json.loads(args.ledger.read_text(encoding="utf-8-sig")))
    except (ValueError,KeyError,TypeError,AttributeError,OSError) as err:
        ap.error(f"invalid ledger ({type(err).__name__})")
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(report,ensure_ascii=False,indent=2))


if __name__=="__main__":
    main()
