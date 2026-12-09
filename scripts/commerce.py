"""Read-only commerce search paths and conservative listing normalization.

This module never fetches remote pages. Callers open public search/listing pages
under the site's normal access rules and may pass page HTML for JSON-LD parsing.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from html import unescape
from pathlib import Path
from urllib.parse import quote_plus
import argparse
import json
import re
import sys
from typing import Any, Iterable, Mapping


@dataclass(frozen=True)
class SearchPath:
    source: str
    url: str
    query: str
    note: str


def search_paths(query: str, category: str = "product") -> list[SearchPath]:
    """Return public UI routes; vehicle sites accept filtering on their page."""
    q = query.strip()
    if not q:
        raise ValueError("query must not be empty")
    encoded = quote_plus(q)
    if category == "product":
        return [
            SearchPath("네이버 가격비교", f"https://search.shopping.naver.com/search/all?query={encoded}", q,
                       "카탈로그와 판매처 오퍼를 구분하고 판매처 원문을 확인"),
            SearchPath("다나와", f"https://search.danawa.com/dsearch.php?query={encoded}", q,
                       "모델 번호·옵션이 같은 상품인지 확인"),
            SearchPath("쿠팡 공개 검색", f"https://www.coupang.com/np/search?q={encoded}", q,
                       "판매 상태와 배송/멤버십 조건을 확인"),
            SearchPath("삼성 공식몰 공개 검색", f"https://www.samsung.com/sec/search/searchresult/?searchTerm={encoded}", q,
                       "삼성 제품에만 사용하고 공식 판매 페이지를 확인"),
        ]
    if category == "vehicle":
        return [
            SearchPath("엔카 차량 검색", "https://car.encar.com/list/car", q,
                       "페이지의 제조사·모델·세대·연식 필터에 질의를 적용하고 개별 매물을 연다"),
            SearchPath("K Car 차량 검색", "https://www.kcar.com/bc/search", q,
                       "직영/직거래를 구분하고 상세의 판매 상태·이력 확인"),
            SearchPath("네이버 웹 검색", f"https://search.naver.com/search.naver?query={encoded}%20%EC%A4%91%EA%B3%A0%EC%B0%A8", q,
                       "보조 경로; 목록 요약만으로 개별 매물을 확정하지 않음"),
        ]
    raise ValueError("category must be 'product' or 'vehicle'")


def _type_names(value: Any) -> set[str]:
    if isinstance(value, str):
        return {value.rsplit("/", 1)[-1].rsplit("#", 1)[-1].casefold()}
    if isinstance(value, list):
        return set().union(*(_type_names(v) for v in value)) if value else set()
    return set()


def _script_jsonld(html_text: str) -> Iterable[Any]:
    pattern = re.compile(
        r"<script\b(?=[^>]*\btype\s*=\s*(['\"])application/ld\+json\1)[^>]*>(.*?)</script\s*>",
        re.IGNORECASE | re.DOTALL,
    )
    for match in pattern.finditer(html_text):
        raw = unescape(match.group(2)).strip()
        if not raw:
            continue
        try:
            yield json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            continue


def _objects(value: Any) -> Iterable[Mapping[str, Any]]:
    if isinstance(value, list):
        for item in value:
            yield from _objects(item)
    elif isinstance(value, Mapping):
        yield value
        graph = value.get("@graph")
        if graph is not None:
            yield from _objects(graph)


def _first(value: Any) -> Any:
    return value[0] if isinstance(value, list) and value else value


def _name(value: Any) -> Any:
    if isinstance(value, Mapping):
        return value.get("name") or value.get("value") or value.get("@id")
    value = _first(value)
    if isinstance(value, str) and ("schema.org/" in value or "schema.org#" in value):
        return value.rsplit("/", 1)[-1].rsplit("#", 1)[-1]
    return value


def _price(offer: Mapping[str, Any]) -> tuple[Any, Any]:
    amount = offer.get("price")
    currency = offer.get("priceCurrency")
    if amount is None and isinstance(offer.get("priceSpecification"), (Mapping, list)):
        spec = _first(offer["priceSpecification"])
        if isinstance(spec, Mapping):
            amount = spec.get("price")
            currency = currency or spec.get("priceCurrency")
    return amount, currency


def _offers(node: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    raw = node.get("offers", [])
    if isinstance(raw, Mapping):
        return [raw]
    if isinstance(raw, list):
        return [v for v in raw if isinstance(v, Mapping)]
    return []


def _additional(node: Mapping[str, Any]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for item in node.get("additionalProperty", []) if isinstance(node.get("additionalProperty"), list) else []:
        if isinstance(item, Mapping) and item.get("name"):
            result[str(item["name"]).strip().casefold()] = item.get("value")
    return result


def _price_specs(offer: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    raw = offer.get("priceSpecification", [])
    if isinstance(raw, Mapping):
        return [raw]
    if isinstance(raw, list):
        return [item for item in raw if isinstance(item, Mapping)]
    return []


def _eligibility(offer: Mapping[str, Any]) -> dict[str, Any]:
    keys = (
        "eligibleCustomerType", "eligibleTransactionVolume", "eligibleQuantity",
        "eligibleRegion", "validFrom", "validThrough",
    )
    result = {key: offer[key] for key in keys if offer.get(key) is not None}
    for index, spec in enumerate(_price_specs(offer)):
        conditions = {key: spec[key] for key in keys if spec.get(key) is not None}
        if conditions:
            result[f"priceSpecification[{index}]"] = conditions
    return result


def _named_additional(node: Mapping[str, Any], *names: str) -> Any:
    props = _additional(node)
    for name in names:
        if name.casefold() in props:
            return props[name.casefold()]
    return None


def _unit_price(offer: Mapping[str, Any]) -> dict[str, Any] | None:
    for spec in _price_specs(offer):
        if _type_names(spec.get("@type")) & {"unitpricespecification"}:
            quantity = spec.get("referenceQuantity")
            return {
                "price": spec.get("price"),
                "currency": spec.get("priceCurrency"),
                "reference_quantity": quantity.get("value") if isinstance(quantity, Mapping) else None,
                "unit": quantity.get("unitCode") or quantity.get("unitText") if isinstance(quantity, Mapping) else None,
            }
    return None


def _decimal_amount(raw: Any) -> Decimal:
    text = str(raw).strip()
    if not re.fullmatch(r"[+-]?(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d+)?", text):
        raise InvalidOperation("invalid numeric format")
    value = Decimal(text.replace(",", ""))
    if not value.is_finite() or abs(value.adjusted()) > 38 or len(value.as_tuple().digits) > 38:
        raise InvalidOperation("non-finite or out-of-range amount")
    return value


def listed_total(candidate: Mapping[str, Any]) -> dict[str, Any]:
    """Add only explicitly numeric, unqualified listed shipping to listed price."""
    price = candidate.get("price")
    currency = candidate.get("currency")
    shipping = candidate.get("shipping")
    if price is None or not isinstance(shipping, Mapping):
        return {"status": "unknown", "reason": "price or shipping amount missing"}
    if candidate.get("price_eligibility"):
        return {"status": "unknown", "reason": "price eligibility or validity is conditional"}
    if shipping.get("shippingDestination") or shipping.get("eligibleRegion"):
        return {"status": "unknown", "reason": "shipping region is conditional"}
    if shipping.get("eligibleCustomerType") or shipping.get("eligibleTransactionVolume"):
        return {"status": "unknown", "reason": "shipping eligibility is conditional"}
    rate = shipping.get("shippingRate")
    if isinstance(rate, list):
        if len(rate) != 1:
            return {"status": "unknown", "reason": "multiple shipping rates"}
        rate = rate[0]
    if isinstance(rate, Mapping):
        rate_currency = rate.get("currency") or rate.get("priceCurrency")
        if rate_currency and str(rate_currency).strip().upper() != str(currency).strip().upper():
            return {"status": "unknown", "reason": "shipping and listing use different currencies"}
        rate = rate.get("value")
    if rate is None:
        return {"status": "unknown", "reason": "shipping amount missing"}
    try:
        price_value = _decimal_amount(price)
        shipping_value = _decimal_amount(rate)
    except (InvalidOperation, TypeError, ValueError):
        return {"status": "unknown", "reason": "price or shipping amount is not numeric"}
    if (not price_value.is_finite() or not shipping_value.is_finite()
            or price_value < 0 or shipping_value < 0):
        return {"status": "unknown", "reason": "price or shipping amount is non-finite or negative"}
    if not isinstance(currency, str) or not re.fullmatch(r"[A-Za-z]{3}", currency.strip()):
        return {"status": "unknown", "reason": "missing or invalid ISO currency"}
    total = price_value + shipping_value
    return {"status": "listed_total", "amount": format(total.normalize(), "f"), "currency": currency.upper()}


def extract_listings(html_text: str, page_url: str = "") -> list[dict[str, Any]]:
    """Extract Product/Car JSON-LD only; absent values remain None."""
    results: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for document in _script_jsonld(html_text):
        for node in _objects(document):
            types = _type_names(node.get("@type"))
            is_product = "product" in types
            is_vehicle = bool(types & {"car", "vehicle"})
            if not (is_product or is_vehicle):
                continue
            offers = _offers(node)
            if not offers:
                offers = [{}]
            product_key = json.dumps(
                {field: value for field, value in node.items() if field != "offers"},
                sort_keys=True,
            )
            for offer in offers:
                # A listing page can have multiple variants with identical headline fields.
                key = (product_key, json.dumps(offer, sort_keys=True))
                if key in seen:
                    continue
                seen.add(key)
                amount, currency = _price(offer)
                common = {
                    "kind": "product" if is_product else "vehicle",
                    "title": node.get("name"),
                    "url": node.get("url") or offer.get("url") or page_url,
                    "price": amount,
                    "currency": currency,
                    "availability": _name(offer.get("availability")),
                    "condition": _name(offer.get("itemCondition")),
                    "seller": _name(offer.get("seller")),
                    "shipping": offer.get("shippingDetails"),
                    "price_eligibility": _eligibility(offer),
                }
                for field, output_field in (
                    ("url", "offer_url"),
                    ("@id", "offer_id"),
                    ("name", "offer_name"),
                    ("sku", "offer_sku"),
                    ("availabilityStarts", "offer_availability_starts"),
                    ("availabilityEnds", "offer_availability_ends"),
                ):
                    value = offer.get(field)
                    if isinstance(value, str) and value.strip():
                        common[output_field] = value
                if is_product:
                    specs = _price_specs(offer)
                    common.update({
                        "sku": node.get("sku"), "mpn": node.get("mpn"),
                        "model": _name(node.get("model")), "brand": _name(node.get("brand")),
                        "color": node.get("color"), "size": node.get("size"),
                        "options": _named_additional(node, "option", "options", "configuration"),
                        "capacity": _named_additional(node, "capacity", "storage", "volume"),
                        "unit_price": _unit_price(offer),
                        "price_conditions": [
                            {key: spec.get(key) for key in (
                                "price", "priceCurrency", "priceType", "eligibleCustomerType",
                                "eligibleTransactionVolume", "eligibleQuantity", "validFrom", "validThrough",
                            ) if key in spec}
                            for spec in specs
                        ],
                        "offers_count": len(offers),
                    })
                else:
                    mileage = node.get("mileageFromOdometer")
                    if isinstance(mileage, Mapping):
                        mileage = mileage.get("value")
                    extra = _additional(node)
                    common.update({
                        "make": _name(node.get("brand") or node.get("manufacturer")),
                        "model": _name(node.get("model")),
                        "model_year": node.get("vehicleModelDate"),
                        "registered": node.get("dateVehicleFirstRegistered"),
                        "trim": node.get("vehicleConfiguration") or extra.get("trim"),
                        "mileage": mileage,
                        "fuel": _name(node.get("fuelType")),
                        "accident_history": extra.get("accident history"),
                        "insurance_history": extra.get("insurance history"),
                        "listing_status": _name(offer.get("availability")),
                        "registration_transfer_fees": extra.get("registration/transfer fees"),
                    })
                if is_product:
                    common["listed_total"] = listed_total(common)
                results.append(common)
    return results


def classify_candidate(candidate: Mapping[str, Any], required: Mapping[str, Any]) -> dict[str, Any]:
    """Classify only explicit field matches; never infer missing fields."""
    matched, mismatched, unknown = [], [], []
    for field, wanted in required.items():
        actual = candidate.get(field)
        if actual is None or actual == "":
            unknown.append(field)
        elif str(actual).strip().casefold() == str(wanted).strip().casefold():
            matched.append(field)
        else:
            mismatched.append(field)
    if mismatched:
        status = "mismatch"
    elif unknown:
        status = "unknown"
    else:
        status = "direct_match"
    return {"status": status, "matched": matched, "mismatched": mismatched, "unknown": unknown}


def observed_price_range(
    candidates: Iterable[Mapping[str, Any]],
    identity_fields: tuple[str, ...],
) -> dict[str, Any]:
    """Summarize only explicitly active, comparable rows with valid amounts/currency.

    Invalid, ended, pending, or unknown-status rows are excluded and reported.
    The result is an observed sample, never a market-wide estimate.
    """
    rows = list(candidates)
    if not identity_fields:
        return {"status": "unknown", "reason": "identity fields required", "count": 0}
    if not rows:
        return {"status": "unknown", "reason": "empty sample", "count": 0}

    active_rows: list[Mapping[str, Any]] = []
    excluded: list[dict[str, Any]] = []
    for index, row in enumerate(rows):
        raw_statuses = [row.get(key) for key in ("availability", "listing_status", "sale_status", "status")
                        if row.get(key) not in (None, "")]
        if not raw_statuses:
            excluded.append({"row": index, "reason": "missing sale status"})
            continue
        statuses = [_name(value) for value in raw_statuses]
        normalized_statuses = [re.sub(r"[\s_-]+", "", str(value).casefold()) for value in statuses]
        ended_statuses = {
                "outofstock", "soldout", "sold", "discontinued", "inactive", "closed",
                "expired", "deleted", "판매완료", "거래완료", "판매종료", "매물삭제",
        }
        active_statuses = {"instock", "limitedavailability", "available", "active", "판매중", "판매가능"}
        if any(value in ended_statuses for value in normalized_statuses):
            excluded.append({"row": index, "reason": "sale ended", "status": [str(v) for v in statuses]})
            continue
        if not all(value in active_statuses for value in normalized_statuses):
            excluded.append({"row": index, "reason": "sale status pending, conflicting, or unrecognized",
                             "status": [str(v) for v in statuses]})
            continue

        try:
            amount = _decimal_amount(row.get("price"))
        except (InvalidOperation, TypeError, ValueError):
            excluded.append({"row": index, "reason": "invalid price"})
            continue
        if amount < 0:
            excluded.append({"row": index, "reason": "negative price"})
            continue
        currency = row.get("currency")
        if not isinstance(currency, str) or not re.fullmatch(r"[A-Za-z]{3}", currency.strip()):
            excluded.append({"row": index, "reason": "missing or invalid ISO currency"})
            continue
        active_rows.append(row)

    if not active_rows:
        return {
            "status": "unknown", "reason": "no rows passed price, currency, and active-status checks",
            "count": 0, "excluded_count": len(excluded), "excluded": excluded,
        }

    identity: list[Any] = []
    for field in identity_fields:
        values = {str(row.get(field)).strip().casefold() for row in active_rows if row.get(field) not in (None, "")}
        if len(values) != 1 or any(row.get(field) in (None, "") for row in active_rows):
            return {"status": "unknown", "reason": f"non-comparable or missing {field}", "count": 0,
                    "excluded_count": len(excluded), "excluded": excluded}
        identity.append(next(iter(values)))
    currencies = {str(row["currency"]).strip().upper() for row in active_rows}
    if len(currencies) != 1:
        return {"status": "unknown", "reason": "mixed currency", "count": 0,
                "excluded_count": len(excluded), "excluded": excluded}
    parsed = [_decimal_amount(row["price"]) for row in active_rows]
    decimal_text = lambda value: format(value.normalize(), "f")
    return {
        "status": "observed_sample_only", "identity": dict(zip(identity_fields, identity)),
        "currency": next(iter(currencies)), "minimum": decimal_text(min(parsed)),
        "maximum": decimal_text(max(parsed)), "count": len(parsed),
        "excluded_count": len(excluded), "excluded": excluded,
    }


def listing_dict(candidate: Mapping[str, Any]) -> dict[str, Any]:
    """Return a plain JSON-serializable shallow copy for reports."""
    return dict(candidate)


def main(argv: list[str] | None = None) -> int:
    """Print search paths or parse a local HTML file; never makes network calls."""
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Read-only product and used-car search helper")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--query", help="search phrase for public site links")
    source.add_argument("--html", type=Path, help="local HTML file to parse; no page is fetched")
    source.add_argument("--range", type=Path, help="JSON list of comparable offers with explicit sale status")
    parser.add_argument("--identity", nargs="+", help="fields required to match across active offers")
    parser.add_argument("--category", choices=("product", "vehicle"), default="product")
    parser.add_argument("--page-url", default="", help="source URL to attach to extracted records")
    args = parser.parse_args(argv)
    if args.query is not None:
        result: Any = [
            {"source": path.source, "url": path.url, "query": path.query, "note": path.note}
            for path in search_paths(args.query, args.category)
        ]
    elif args.range is not None:
        if not args.identity:
            parser.error("--range requires --identity, e.g. model trim year")
        rows = json.loads(args.range.read_text(encoding="utf-8-sig"))
        if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
            parser.error("--range input must be a JSON array of objects")
        result = observed_price_range(rows, tuple(args.identity))
    else:
        result = extract_listings(args.html.read_text(encoding="utf-8"), args.page_url)
    json.dump(result, sys.stdout, ensure_ascii=False, indent=2)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
