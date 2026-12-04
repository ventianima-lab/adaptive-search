import importlib.util
import unittest
from pathlib import Path


MODULE_PATH = Path(__file__).resolve().parents[1] / "scripts" / "flights.py"
SPEC = importlib.util.spec_from_file_location("adaptive_search_flights", MODULE_PATH)
flights = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(flights)


def search(**changes):
    value = {
        "origin": "icn",
        "destination": "kix",
        "departure_date": "2027-04-14",
        "return_date": "2027-04-18",
        "passengers": [{"type": "adult"}, {"type": "child", "age": 8}],
        "cabin": "economy",
        "baggage": {
            "per_passenger": True, "cabin_pieces": 1, "cabin_weight_kg_per_piece": 10,
            "checked_pieces": 1, "checked_weight_kg_per_piece": 23,
        },
        "payment_method": "visa_credit",
        "currency": "KRW",
        "timezone": "Asia/Seoul",
        "airport_scope": "exact",
        "included_airports": ["ICN", "KIX"],
    }
    value.update(changes)
    return value


def offer(source, amount, **changes):
    value = {
        "source": source,
        "observed_at": "2026-12-05T09:30:00+09:00",
        "price_state": "displayed",
        "search": search(),
        "currency": "KRW",
        "total_amount": amount,
        "total_covers_search_conditions": True,
        "baggage_state": "included",
        "payment_fee_state": "included",
        "self_transfer": False,
    }
    value.update(changes)
    return value


class FlightComparisonTests(unittest.TestCase):
    def test_returns_only_lowest_within_identical_search_and_quote_state(self):
        result = flights.compare_observations({"observations": [
            offer("Naver", "210000"), offer("Google Flights", "205000"),
            offer("Airline", "199000", price_state="reconfirmed"),
        ]})
        self.assertEqual(len(result["winners"]), 2)
        displayed = next(group for group in result["winners"] if group["conditions"]["price_state"] == "displayed")
        self.assertEqual(displayed["lowest_total"], "205000")
        self.assertEqual([o["source"] for o in displayed["offers"]], ["Google Flights"])

    def test_missing_bag_or_payment_fee_evidence_is_not_free(self):
        result = flights.compare_observations({"observations": [
            offer("Known", "210000"), offer("Unknown extras", "180000", baggage_state="unknown")
        ]})
        self.assertEqual(result["winners"][0]["lowest_total"], "210000")
        self.assertEqual(result["unrankable"][0]["source"], "Unknown extras")

    def test_dates_nearby_airports_and_currency_remain_separate(self):
        result = flights.compare_observations({"observations": [
            offer("Exact", "200000"),
            offer("Nearby", "170000", search=search(airport_scope="nearby", included_airports=["ICN", "GMP", "KIX", "UKB"])),
            offer("Other date", "160000", search=search(departure_date="2027-04-15")),
        ]})
        self.assertEqual(len(result["winners"]), 3)

    def test_unknown_self_transfer_is_excluded(self):
        result = flights.compare_observations({"observations": [offer("Unclear", "100000", self_transfer=None)]})
        self.assertEqual(result["winners"], [])
        self.assertIn("self-transfer", result["unrankable"][0]["reason"])

    def test_children_are_compared_by_age_and_passenger_count(self):
        left = flights.normalize_search(search())
        right = flights.normalize_search(search(passengers=[{"type": "adult", "age": 35}, {"type": "child", "age": 9}]))
        self.assertNotEqual(left, right)

    def test_round_trip_and_one_way_are_distinct_and_invalid_dates_fail(self):
        self.assertNotEqual(
            flights.normalize_search(search()),
            flights.normalize_search(search(return_date=None)),
        )
        with self.assertRaises(flights.InputError):
            flights.normalize_search(search(return_date="2027-04-13"))

    def test_cached_displayed_and_reconfirmed_are_separate(self):
        result = flights.compare_observations({"observations": [
            offer("Cached", "10", price_state="cached"),
            offer("Displayed", "20", price_state="displayed"),
            offer("Reconfirmed", "30", price_state="reconfirmed"),
        ]})
        self.assertEqual({g["conditions"]["price_state"] for g in result["winners"]}, {"cached", "displayed", "reconfirmed"})

    def test_ties_are_all_reported(self):
        result = flights.compare_observations({"observations": [offer("A", "199000"), offer("B", "199000.00")]})
        self.assertEqual(len(result["winners"][0]["offers"]), 2)
        self.assertEqual(result["winners"][0]["lowest_total"], "199000")

    def test_quick_search_needs_no_adult_age_payment_or_baggage(self):
        quick = {
            "origin": "ICN", "destination": "KIX", "departure_date": "2027-04-14",
            "passengers": [{"type": "adult"}],
        }
        result = flights._search_links(quick)
        self.assertEqual(result["search"]["payment_method"], "unspecified")
        self.assertIsNone(result["search"]["passengers"][0]["age"])
        self.assertEqual(len(result["public_search_links"]), 3)
        self.assertIn("Do not ask the user", result["instruction"])
        naver = next(link for link in result["public_search_links"] if link["source"] == "네이버 항공권")
        self.assertIn("ICN:airport-KIX:airport-20270414", naver["url"])
        self.assertIn("adult=1", naver["url"])
        self.assertTrue(naver["unsupported_conditions"])

    def test_round_trip_deep_link_keeps_return_date(self):
        links = flights._search_links(search())
        naver = next(link for link in links["public_search_links"] if link["source"] == "네이버 항공권")
        self.assertTrue(naver["url"].startswith("https://flight.naver.com/flights/international/"))
        self.assertIn("KIX:airport-ICN:airport-20270418", naver["url"])
        self.assertIn("return_date", naver["applied_conditions"])
        self.assertIn("Codex search agent must apply", " ".join(naver["unsupported_conditions"]))

    def test_displayed_prices_rank_separately_from_confirmed_totals(self):
        quick = {"origin": "ICN", "destination": "KIX", "departure_date": "2026-12-10", "passengers": [{"type": "adult"}]}
        common = {
            "search": quick, "baggage_state": "unknown", "payment_fee_state": "unknown",
            "total_covers_search_conditions": False, "payment_eligibility": "all payment methods",
            "candidate_url": "https://flight.naver.com/flights/international/ICN:airport-KIX:airport-20261210?adult=1&isDirect=false&fareType=Y",
        }
        observations = [
            offer("Air Busan", "166348", **common,
                  itinerary={"airline": "Air Busan", "depart": "15:05 Asia/Seoul", "arrive": "17:00 Asia/Tokyo", "direct": True}),
            offer("Jeju Air", "175802", **common,
                  itinerary={"airline": "Jeju Air", "depart": "08:05 Asia/Seoul", "arrive": "09:50 Asia/Tokyo", "direct": True}),
        ]
        result = flights.compare_observations({"observations": observations}, mode="displayed")
        self.assertEqual(result["winners"][0]["lowest_total"], "166348")
        self.assertEqual(result["winners"][0]["offers"][0]["source"], "Air Busan")
        self.assertEqual(len(result["not_condition_confirmed_totals"]), 2)
        strict = flights.compare_observations({"observations": observations}, mode="total")
        self.assertEqual(strict["winners"], [])

    def test_displayed_prices_with_different_payment_eligibility_do_not_mix(self):
        quick = {"origin": "ICN", "destination": "KIX", "departure_date": "2026-12-10", "passengers": [{"type": "adult"}]}
        result = flights.compare_observations({"observations": [
            offer("All cards", "160000", search=quick, payment_eligibility="all payment methods"),
            offer("Card promo", "140000", search=quick, payment_eligibility="specific card required"),
        ]}, mode="displayed")
        self.assertEqual({g["lowest_total"] for g in result["winners"]}, {"160000", "140000"})

    def test_adult_exact_age_does_not_split_comparison_cohort(self):
        a = flights.normalize_search(search(passengers=[{"type": "adult"}]))
        b = flights.normalize_search(search(passengers=[{"type": "adult", "age": 54}]))
        self.assertEqual(a, b)

    def test_child_age_is_required(self):
        with self.assertRaisesRegex(flights.InputError, "required for a child"):
            flights.normalize_search(search(passengers=[{"type": "adult"}, {"type": "child"}]))

    def test_self_transfer_requires_json_boolean_not_integer(self):
        for value in (0, 1, "false", None):
            with self.subTest(value=value):
                result = flights.compare_observations({"observations": [offer("Unclear", "100000", self_transfer=value)]})
                self.assertEqual(result["winners"], [])

    def test_baggage_weight_and_per_passenger_basis_are_required_for_comparison(self):
        request = search(baggage={"per_passenger": True, "cabin_pieces": 1, "checked_pieces": 1})
        result = flights.compare_observations({"observations": [offer("Unknown bag weight", "100000", search=request)]})
        self.assertEqual(result["winners"], [])
        self.assertIn("checked bag weight per piece", result["unrankable"][0]["reason"])


if __name__ == "__main__":
    unittest.main()
