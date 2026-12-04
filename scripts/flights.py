#!/usr/bin/env python3
"""Conservative comparison of observed airfare offers; performs no booking."""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections import defaultdict
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any


PRICE_STATES = {"cached", "displayed", "reconfirmed"}
EXTRA_STATES = {"included", "added", "unknown"}
PASSENGER_TYPES = {"adult", "child", "infant"}


class InputError(ValueError):
    """Input is malformed or does not provide enough evidence to compare."""


def _date(value: Any, field: str, *, optional: bool = False) -> str | None:
    if value is None and optional:
        return None
    if not isinstance(value, str):
        raise InputError(f"{field} must be an ISO date (YYYY-MM-DD)")
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError as exc:
        raise InputError(f"{field} must be an ISO date (YYYY-MM-DD)") from exc


def _money(value: Any, field: str) -> Decimal:
    if isinstance(value, bool) or value is None:
        raise InputError(f"{field} must be a non-negative decimal amount")
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise InputError(f"{field} must be a non-negative decimal amount") from exc
    if not amount.is_finite() or amount < 0:
        raise InputError(f"{field} must be a non-negative decimal amount")
    return amount


def _canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _require_timezone(value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise InputError("search.timezone must be an IANA timezone such as Asia/Seoul")
    # Validate through the standard library without making the timezone affect
    # route/date identity: scheduled local times are rendered by each source.
    try:
        from zoneinfo import ZoneInfo

        ZoneInfo(value)
    except (KeyError, ValueError) as exc:
        raise InputError(f"unknown IANA timezone: {value}") from exc
    return value


def normalize_search(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise InputError("search must be an object")
    origin = str(raw.get("origin", "")).upper()
    destination = str(raw.get("destination", "")).upper()
    if not re.fullmatch(r"[A-Z]{3}", origin) or not re.fullmatch(r"[A-Z]{3}", destination):
        raise InputError("origin and destination must be three-letter airport codes")
    depart = _date(raw.get("departure_date"), "search.departure_date")
    ret = _date(raw.get("return_date"), "search.return_date", optional=True)
    if ret is not None and ret < depart:
        raise InputError("return_date must be on or after departure_date")
    passengers = raw.get("passengers")
    if not isinstance(passengers, list) or not passengers:
        raise InputError("search.passengers must be a non-empty list of passenger objects")
    normalized_passengers = []
    for i, passenger in enumerate(passengers):
        if not isinstance(passenger, dict) or passenger.get("type") not in PASSENGER_TYPES:
            raise InputError(f"search.passengers[{i}].type must be adult, child, or infant")
        age = passenger.get("age")
        if age is not None and (isinstance(age, bool) or not isinstance(age, int) or not 0 <= age <= 120):
            raise InputError(f"search.passengers[{i}].age must be an integer from 0 to 120")
        if passenger["type"] != "adult" and age is None:
            raise InputError(f"search.passengers[{i}].age is required for a child or infant")
        # Adult exact age is normally irrelevant to search; child/infant age is material.
        normalized_passengers.append({"type": passenger["type"], "age": None if passenger["type"] == "adult" else age})
    currency = str(raw.get("currency", "KRW")).upper()
    if not re.fullmatch(r"[A-Z]{3}", currency):
        raise InputError("search.currency must be an ISO 4217 three-letter code")
    baggage = raw.get("baggage")
    if baggage is not None and not isinstance(baggage, dict):
        raise InputError("search.baggage must be an object when specified")
    baggage = baggage or {}
    per_passenger = baggage.get("per_passenger")
    if per_passenger is not None and type(per_passenger) is not bool:
        raise InputError("search.baggage.per_passenger must be a JSON boolean")
    normalized_baggage: dict[str, Any] = {"per_passenger": per_passenger}
    for name in ("cabin_pieces", "checked_pieces"):
        count = baggage.get(name)
        if count is not None and (isinstance(count, bool) or not isinstance(count, int) or count < 0):
            raise InputError(f"search.baggage.{name} must be a non-negative integer")
        normalized_baggage[name] = count
        weight_name = f"{name.removesuffix('_pieces')}_weight_kg_per_piece"
        weight = baggage.get(weight_name)
        if weight is not None:
            weight = _money(weight, f"search.baggage.{weight_name}")
            if weight == 0:
                raise InputError(f"search.baggage.{weight_name} must be greater than zero")
            weight = format(weight.normalize(), "f")
        normalized_baggage[weight_name] = weight
    payment_method = str(raw.get("payment_method", "unspecified")).strip().lower() or "unspecified"
    cabin = str(raw.get("cabin", "economy")).strip().lower() or "economy"
    airport_scope = raw.get("airport_scope", "exact")
    if airport_scope not in {"exact", "nearby"}:
        raise InputError("search.airport_scope must be exact or nearby")
    included_airports = raw.get("included_airports", [origin, destination])
    if not isinstance(included_airports, list) or not included_airports or any(
        not isinstance(a, str) or not re.fullmatch(r"[A-Za-z]{3}", a) for a in included_airports
    ):
        raise InputError("search.included_airports must be a non-empty list of three-letter codes")
    return {
        "origin": origin,
        "destination": destination,
        "departure_date": depart,
        "return_date": ret,
        "passengers": sorted(normalized_passengers, key=lambda p: (p["type"], p["age"] or -1)),
        "cabin": cabin,
        "baggage": normalized_baggage,
        "payment_method": payment_method,
        "currency": currency,
        "timezone": _require_timezone(raw.get("timezone", "Asia/Seoul")),
        "airport_scope": airport_scope,
        "included_airports": sorted({a.upper() for a in included_airports}),
        "constraints": raw.get("constraints", {}),
    }


def compare_observations(document: Any, mode: str = "total") -> dict[str, Any]:
    """Return the minimum complete total inside each identical quote cohort.

    Cohorts never combine different route/date/passenger/baggage/payment/currency
    requests, price freshness states, fee knowledge, or self-transfer status.
    Missing evidence is listed as unrankable rather than treated as free.
    """
    if mode not in {"total", "displayed"}:
        raise InputError("mode must be total or displayed")
    if not isinstance(document, dict) or not isinstance(document.get("observations"), list):
        raise InputError("input must contain an observations list")
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    unrankable: list[dict[str, Any]] = []
    total_unrankable: list[dict[str, Any]] = []
    for index, raw in enumerate(document["observations"]):
        where = f"observations[{index}]"
        if not isinstance(raw, dict):
            raise InputError(f"{where} must be an object")
        source = str(raw.get("source", "")).strip()
        if not source:
            raise InputError(f"{where}.source is required")
        observed_at = raw.get("observed_at")
        if not isinstance(observed_at, str):
            raise InputError(f"{where}.observed_at must be an ISO-8601 timestamp")
        try:
            timestamp = datetime.fromisoformat(observed_at.replace("Z", "+00:00"))
        except ValueError as exc:
            raise InputError(f"{where}.observed_at must be an ISO-8601 timestamp") from exc
        if timestamp.tzinfo is None:
            raise InputError(f"{where}.observed_at must include a UTC offset")
        state = raw.get("price_state")
        if state not in PRICE_STATES:
            raise InputError(f"{where}.price_state must be cached, displayed, or reconfirmed")
        search = normalize_search(raw.get("search"))
        baggage_state = raw.get("baggage_state", "unknown")
        payment_fee_state = raw.get("payment_fee_state", "unknown")
        self_transfer = raw.get("self_transfer")
        payment_eligibility = str(raw.get("payment_eligibility", "unknown")).strip().lower() or "unknown"
        missing = []
        baggage = search["baggage"]
        total_missing = []
        if baggage_state not in EXTRA_STATES or baggage_state == "unknown":
            total_missing.append("required baggage cost/inclusion is unknown")
        if baggage["per_passenger"] is not True:
            total_missing.append("requested baggage per-passenger basis is unknown")
        for bag_kind in ("cabin", "checked"):
            pieces = baggage[f"{bag_kind}_pieces"]
            weight = baggage[f"{bag_kind}_weight_kg_per_piece"]
            if pieces is None:
                total_missing.append(f"requested {bag_kind} bag count is unknown")
            elif pieces > 0 and weight is None:
                total_missing.append(f"requested {bag_kind} bag weight per piece is unknown")
        if search["payment_method"] == "unspecified":
            total_missing.append("intended payment method is unknown")
        if payment_fee_state not in EXTRA_STATES or payment_fee_state == "unknown":
            total_missing.append("payment fee/inclusion is unknown")
        if type(self_transfer) is not bool:
            total_missing.append("self-transfer status is unknown")
        covers_total = raw.get("total_covers_search_conditions") is True
        if not covers_total:
            total_missing.append("fare total is not confirmed to cover the requested conditions")
        total_missing = list(dict.fromkeys(total_missing))
        if total_missing:
            total_unrankable.append({"source": source, "reason": "; ".join(total_missing)})
        if mode == "total":
            missing.extend(total_missing)
        if type(self_transfer) is not bool:
            missing.append("self-transfer status must be a JSON boolean")
        if mode == "displayed" and state != "displayed":
            missing.append("displayed mode only compares current search-display prices")
        if mode == "displayed" and payment_eligibility == "unknown":
            missing.append("payment eligibility of displayed price is unknown")
        amount = None
        try:
            amount = _money(raw.get("total_amount"), f"{where}.total_amount")
        except InputError:
            missing.append("total amount is missing or invalid")
        currency = str(raw.get("currency", "")).upper()
        if currency != search["currency"]:
            missing.append("offer currency differs from the requested currency")
        if missing:
            unrankable.append({"source": source, "reason": "; ".join(dict.fromkeys(missing))})
            continue
        item = {
            "source": source,
            "observed_at": timestamp.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
            "price_state": state,
            "search": search,
            "currency": currency,
            "total_amount": format(amount.normalize(), "f"),
            "baggage_state": baggage_state,
            "payment_fee_state": payment_fee_state,
            "payment_eligibility": payment_eligibility,
            "self_transfer": self_transfer,
            "candidate_url": raw.get("candidate_url"),
            "seller_url": raw.get("seller_url"),
            "itinerary": raw.get("itinerary", {}),
        }
        cohort = _canonical({
            "search": search,
            "price_state": state,
            "baggage_state": baggage_state,
            "payment_fee_state": payment_fee_state,
            "payment_eligibility": payment_eligibility,
            "self_transfer": self_transfer,
        })
        groups[cohort].append(item)

    winners = []
    for cohort, items in sorted(groups.items()):
        minimum = min(Decimal(item["total_amount"]) for item in items)
        minima = [item for item in items if Decimal(item["total_amount"]) == minimum]
        winners.append({
            "conditions": json.loads(cohort),
            "lowest_total": format(minimum.normalize(), "f"),
            "currency": minima[0]["currency"],
            "offers": minima,
        })
    result = {"mode": mode, "winners": winners, "unrankable": unrankable}
    if mode == "displayed":
        result["not_condition_confirmed_totals"] = total_unrankable
        result["interpretation"] = "Lowest currently displayed amount per matching discovery cohort; this is not a confirmed all-in ticket total."
    return result


def _search_links(raw: dict[str, Any]) -> dict[str, Any]:
    search = normalize_search(raw)
    passenger_counts = {kind: sum(p["type"] == kind for p in search["passengers"]) for kind in PASSENGER_TYPES}
    has_adult = passenger_counts["adult"] > 0
    exact_airports = search["airport_scope"] == "exact" and search["included_airports"] == sorted(
        {search["origin"], search["destination"]}
    )
    naver_route_supported = has_adult and exact_airports
    if naver_route_supported:
        route = f"{search['origin']}:airport-{search['destination']}:airport-{search['departure_date'].replace('-', '')}"
        if search["return_date"]:
            route += (
                f"/{search['destination']}:airport-{search['origin']}:airport-"
                f"{search['return_date'].replace('-', '')}"
            )
        naver_url = (
            "https://flight.naver.com/flights/international/"
            f"{route}?adult={passenger_counts['adult']}&isDirect=false&fareType=Y"
        )
    else:
        naver_url = "https://flight.naver.com/"
    naver_unsupported = [
        "baggage count/weight and whether bag fees are included",
        "payment method and card eligibility/fees",
    ]
    if passenger_counts["child"] or passenger_counts["infant"]:
        naver_unsupported.append("child/infant counts and ages; Codex search agent must apply and verify them in the public UI")
    if not exact_airports:
        naver_unsupported.append("nearby-airport set; Codex search agent must apply and verify it in the public UI")
    if search["cabin"] != "economy":
        naver_unsupported.append("requested cabin class")
    return {
        "search": search,
        "link_mode": "quick_discovery_only",
        "public_search_links": [
            {
                "source": "Google Flights",
                "url": "https://www.google.com/travel/flights?hl=ko",
                "applied_conditions": [],
                "unsupported_conditions": ["all; tested public fragment did not apply route/date"],
            },
            {
                "source": "네이버 항공권",
                "url": naver_url,
                "applied_conditions": (
                    ["origin", "destination", "departure_date", "return_date", "adult_count"]
                    if naver_route_supported else []
                ),
                "unsupported_conditions": naver_unsupported,
            },
            {
                "source": "대한항공 공식 판매",
                "url": "https://www.koreanair.com/flights/ko-kr/",
                "applied_conditions": [],
                "unsupported_conditions": ["all; enter search conditions on the airline site"],
            },
        ],
        "instruction": "Codex search agent: open these public links, search with the supplied conditions, inspect candidate and seller pages, and write observed evidence to the comparison input. Do not ask the user to search or collect prices. These links start discovery, not condition-confirmed total comparison.",
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    compare_parser = sub.add_parser("compare", help="compare recorded fare observations")
    compare_parser.add_argument("input", type=Path)
    compare_parser.add_argument("--mode", choices=("displayed", "total"), default="total")
    links_parser = sub.add_parser("links", help="print public provider entry points for one search")
    links_parser.add_argument("input", type=Path, help="JSON file containing one search object")
    args = parser.parse_args(argv)
    try:
        document = json.loads(args.input.read_text(encoding="utf-8"))
        result = compare_observations(document, mode=args.mode) if args.command == "compare" else _search_links(document)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (OSError, json.JSONDecodeError, InputError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
