import json
import io
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from scripts.commerce import (
    classify_candidate,
    extract_listings,
    listed_total,
    main,
    observed_price_range,
    search_paths,
)


class SearchPathTests(unittest.TestCase):
    def test_product_routes_encode_query(self):
        paths = search_paths("갤럭시 버즈3 프로", "product")
        self.assertEqual(len(paths), 4)
        self.assertIn("search.shopping.naver.com", paths[0].url)
        self.assertIn("%EA%B0%A4%EB%9F%AD%EC%8B%9C", paths[0].url)

    def test_vehicle_routes_are_public_listing_pages(self):
        paths = search_paths("그랜저 GN7", "vehicle")
        self.assertEqual([p.source for p in paths[:2]], ["엔카 차량 검색", "K Car 차량 검색"])
        self.assertEqual(paths[0].url, "https://car.encar.com/list/car")
        self.assertEqual(paths[1].url, "https://www.kcar.com/bc/search")

    def test_empty_query_or_invalid_category_rejected(self):
        with self.assertRaises(ValueError):
            search_paths("   ")
        with self.assertRaises(ValueError):
            search_paths("x", "other")


class StructuredListingTests(unittest.TestCase):
    def test_product_offer_variants_are_kept_separate(self):
        data = {
            "@context": "https://schema.org", "@type": "Product", "name": "Buds 3 Pro",
            "sku": "SM-R630N", "brand": {"@type": "Brand", "name": "Samsung"},
            "color": "Silver", "offers": [
                {"@type": "Offer", "price": "142600", "priceCurrency": "KRW",
                 "availability": "https://schema.org/InStock", "seller": {"name": "Shop A"},
                 "shippingDetails": {"shippingRate": {"value": "2900"}},
                 "priceSpecification": [
                     {"@type": "UnitPriceSpecification", "price": "142600", "priceCurrency": "KRW",
                      "referenceQuantity": {"value": "1", "unitCode": "C62"}},
                     {"@type": "PriceSpecification", "price": "135000", "priceCurrency": "KRW",
                      "priceType": "https://schema.org/Discount"},
                 ]},
                {"@type": "Offer", "price": "233000", "priceCurrency": "KRW",
                 "availability": "https://schema.org/OutOfStock", "seller": {"name": "Shop B"}},
            ],
        }
        html = '<script type="application/ld+json">' + json.dumps(data) + "</script>"
        listings = extract_listings(html, "https://shop.example/item")
        self.assertEqual(len(listings), 2)
        self.assertEqual(listings[0]["sku"], "SM-R630N")
        self.assertEqual(listings[0]["price"], "142600")
        self.assertEqual(listings[0]["seller"], "Shop A")
        self.assertIsNone(listings[0]["size"])
        self.assertEqual(listings[0]["unit_price"]["reference_quantity"], "1")
        self.assertEqual(listings[0]["listed_total"], {"status": "listed_total", "amount": "145500", "currency": "KRW"})
        self.assertEqual(listings[0]["price_conditions"][1]["priceType"], "https://schema.org/Discount")
        self.assertEqual(listings[1]["availability"], "OutOfStock")

    def test_equal_price_and_status_do_not_merge_dated_offers(self):
        product_url = "https://operator.example/tour"
        offer = {
            "@type": "Offer", "price": "49000", "priceCurrency": "KRW",
            "availability": "InStock", "seller": {"name": "Tour operator"},
        }
        dec18 = {**offer, "@id": "dec18", "url": f"{product_url}?date=2026-12-18"}
        dec27 = {**offer, "@id": "dec27", "url": f"{product_url}?date=2026-12-27"}
        product = {
            "@type": "Product", "name": "Kyoto bus tour", "url": product_url,
            "offers": [dec18, dec27, dict(reversed(dec18.items()))],
        }
        html = '<script type="application/ld+json">' + json.dumps(product) + "</script>"

        rows = extract_listings(html)

        self.assertEqual([row["url"] for row in rows], [product_url, product_url])
        self.assertEqual([row["offer_id"] for row in rows], ["dec18", "dec27"])
        self.assertEqual([row["offer_url"] for row in rows], [dec18["url"], dec27["url"]])

    def test_four_stop_and_two_stop_offers_keep_independent_date_states(self):
        # Synthetic JSON-LD for the documented Kyoto comparison, with no live lookup.
        four_stop = "https://operator.example/four-stop"
        two_stop = "https://marketplace.example/two-stop"
        observations = [
            ("4 stops", four_stop, "Tour operator", "2026-12-18", "SoldOut", None),
            ("4 stops", four_stop, "Tour operator", "2026-12-27", "InStock", "147000"),
            ("2 stops, admission included", two_stop, "Marketplace seller", "2026-12-18", "InStock", "119400"),
            ("2 stops, admission included", two_stop, "Marketplace seller", "2026-12-27", "SoldOut", None),
        ]
        products = [
            {
                "@type": "Product", "name": "Kyoto bus tour", "url": url,
                "additionalProperty": [{"name": "option", "value": option}],
                "offers": {
                    "url": f"{url}?date={date}&party=3", "seller": {"name": seller},
                    "availability": availability, "price": price, "priceCurrency": "KRW",
                },
            }
            for option, url, seller, date, availability, price in observations
        ]
        html = '<script type="application/ld+json">' + json.dumps(products) + "</script>"

        rows = extract_listings(html)

        actual = [
            (row["options"], row["url"], row["seller"], row["offer_url"], row["availability"], row["price"])
            for row in rows
        ]
        expected = [
            (option, url, seller, f"{url}?date={date}&party=3", availability, price)
            for option, url, seller, date, availability, price in observations
        ]
        self.assertEqual(actual, expected)

    def test_conditional_shipping_does_not_produce_total(self):
        result = listed_total({"price": "100", "currency": "KRW", "shipping": {
            "shippingDestination": {"addressCountry": "KR"},
            "shippingRate": {"value": "0"},
        }})
        self.assertEqual(result["status"], "unknown")
        self.assertIn("conditional", result["reason"])

    def test_eligibility_discount_does_not_produce_unconditional_total(self):
        result = listed_total({"price": "100", "currency": "KRW", "shipping": {
            "shippingRate": {"value": "0"},
        }, "price_eligibility": {"eligibleCustomerType": "Membership"}})
        self.assertEqual(result["status"], "unknown")
        self.assertIn("eligibility", result["reason"])

    def test_car_absent_history_stays_unknown(self):
        data = {
            "@context": "https://schema.org", "@type": "Car", "name": "Grandeur GN7",
            "brand": {"name": "Hyundai"}, "model": "Grandeur", "vehicleModelDate": "2023",
            "vehicleConfiguration": "2.5 gasoline Exclusive",
            "mileageFromOdometer": {"@type": "QuantitativeValue", "value": 44800,
                                      "unitCode": "KMT"},
            "fuelType": "Gasoline",
            "offers": {"@type": "Offer", "price": "31000000", "priceCurrency": "KRW",
                       "availability": "https://schema.org/InStock"},
        }
        html = '<script type="application/ld+json">' + json.dumps(data) + "</script>"
        car = extract_listings(html, "https://cars.example/1")[0]
        self.assertEqual(car["model_year"], "2023")
        self.assertEqual(car["mileage"], 44800)
        self.assertEqual(car["trim"], "2.5 gasoline Exclusive")
        self.assertIsNone(car["registered"])
        self.assertIsNone(car["accident_history"])
        self.assertIsNone(car["insurance_history"])
        self.assertIsNone(car["registration_transfer_fees"])

    def test_graph_and_malformed_markup(self):
        graph = {"@context": "https://schema.org", "@graph": [
            {"@type": "Product", "name": "Sample", "offers": {"price": "12", "priceCurrency": "KRW"}}
        ]}
        html = '<script type="application/ld+json">bad</script>' + \
               '<script type="application/ld+json">' + json.dumps(graph) + "</script>"
        self.assertEqual(len(extract_listings(html)), 1)


class EvidenceClassificationTests(unittest.TestCase):
    def test_same_keyword_but_spare_part_is_not_direct_match(self):
        result = classify_candidate(
            {"model": "Galaxy Buds3 Pro", "included_parts": "charging_case_only"},
            {"model": "Galaxy Buds3 Pro", "included_parts": "complete_set"},
        )
        self.assertEqual(result["status"], "mismatch")
        self.assertEqual(result["mismatched"], ["included_parts"])

    def test_missing_fields_do_not_become_matches(self):
        result = classify_candidate({"trim": "Exclusive"}, {"trim": "Exclusive", "accident_history": "clear"})
        self.assertEqual(result["status"], "unknown")
        self.assertEqual(result["unknown"], ["accident_history"])

    def test_price_range_requires_comparable_identity(self):
        rows = [
            {"generation": "GN7", "trim": "Exclusive", "price": "31000000", "currency": "KRW", "listing_status": "판매중"},
            {"generation": "GN7", "trim": "Exclusive", "price": "32000000", "currency": "KRW", "listing_status": "InStock"},
        ]
        result = observed_price_range(rows, ("generation", "trim"))
        self.assertEqual(result["status"], "observed_sample_only")
        self.assertEqual(result["minimum"], "31000000")
        rows[1]["trim"] = "Premium"
        self.assertEqual(observed_price_range(rows, ("generation", "trim"))["status"], "unknown")

    def test_bad_prices_missing_currency_and_ended_rows_are_excluded(self):
        base = {"generation": "GN7", "trim": "Exclusive", "currency": "KRW", "availability": "InStock"}
        rows = [
            {**base, "price": "100"},
            {**base, "price": "NaN"},
            {**base, "price": "Infinity"},
            {**base, "price": "-4"},
            {**base, "price": "1,2"},
            {**base, "price": "80", "currency": None},
            {**base, "price": "70", "availability": "https://schema.org/OutOfStock"},
            {**base, "price": "60", "listing_status": "계약중", "availability": None},
            {**base, "price": "50", "status": "Sold"},
        ]
        result = observed_price_range(rows, ("generation", "trim"))
        self.assertEqual(result["status"], "observed_sample_only")
        self.assertEqual(result["count"], 1)
        self.assertEqual(result["minimum"], "100")
        self.assertEqual(result["excluded_count"], 8)
        self.assertEqual(observed_price_range(rows[1:6], ("generation", "trim"))["status"], "unknown")

    def test_mixed_currency_or_unknown_status_cannot_be_normal_price_sample(self):
        rows = [
            {"model": "x", "price": "100", "currency": "KRW", "availability": "InStock"},
            {"model": "x", "price": "2", "currency": "USD", "availability": "InStock"},
        ]
        self.assertEqual(observed_price_range(rows, ("model",))["status"], "unknown")
        rows[1]["currency"] = "KRW"
        rows[1]["availability"] = "계약중"
        result = observed_price_range(rows, ("model",))
        self.assertEqual(result["status"], "observed_sample_only")
        self.assertEqual(result["count"], 1)
        self.assertEqual(result["excluded"][0]["reason"], "sale status pending, conflicting, or unrecognized")


class CliTests(unittest.TestCase):
    def test_query_cli_emits_public_routes_as_json(self):
        output = io.StringIO()
        with redirect_stdout(output):
            exit_code = main(["--query", "그랜저 GN7", "--category", "vehicle"])
        self.assertEqual(exit_code, 0)
        routes = json.loads(output.getvalue())
        self.assertEqual(routes[0]["source"], "엔카 차량 검색")

    def test_html_cli_reads_local_file_only(self):
        html = '<script type="application/ld+json">' + json.dumps({
            "@type": "Product", "name": "sample", "sku": "S1",
            "offers": {"@type": "Offer", "price": "10", "priceCurrency": "KRW",
                       "availability": "https://schema.org/InStock"},
        }) + "</script>"
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "page.html"
            path.write_text(html, encoding="utf-8")
            output = io.StringIO()
            with redirect_stdout(output):
                exit_code = main(["--html", str(path), "--page-url", "https://example.test/item"])
        self.assertEqual(exit_code, 0)
        rows = json.loads(output.getvalue())
        self.assertEqual(rows[0]["url"], "https://example.test/item")

    def test_html_cli_exposes_each_offer_discriminator_when_present(self):
        offer = {
            "@type": "Offer", "price": "49000", "priceCurrency": "KRW",
            "availability": "InStock", "seller": {"name": "Tour operator"},
            "description": "Offer details",
        }
        discriminators = (
            ("name", "offer_name", ("Two stops", "Four stops")),
            ("sku", "offer_sku", ("TOUR-2", "TOUR-4")),
            ("availabilityStarts", "offer_availability_starts", ("2026-12-10", "2026-12-12")),
            ("availabilityEnds", "offer_availability_ends", ("2026-12-18", "2026-12-27")),
        )
        script = Path(__file__).resolve().parents[1] / "scripts" / "commerce.py"
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "page.html"
            for source, output, values in discriminators:
                with self.subTest(source=source):
                    product = {
                        "@type": "Product", "name": "Kyoto bus tour", "sku": "TOUR",
                        "offers": [offer, *({**offer, source: value} for value in values)],
                    }
                    html = '<script type="application/ld+json">' + json.dumps(product) + "</script>"
                    path.write_text(html, encoding="utf-8")
                    result = subprocess.run(
                        [sys.executable, "-B", str(script), "--html", str(path)],
                        check=True, capture_output=True, encoding="utf-8",
                    )
                    rows = json.loads(result.stdout)

                    self.assertEqual(len(rows), 3)
                    self.assertEqual([row[output] for row in rows[1:]], list(values))
                    self.assertEqual([row["sku"] for row in rows], ["TOUR"] * 3)
                    for index, row in enumerate(rows):
                        offer_keys = {key for key in row if key.startswith("offer_")}
                        self.assertEqual(offer_keys, {output} if index else set())


if __name__ == "__main__":
    unittest.main()
