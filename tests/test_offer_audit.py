import json
from pathlib import Path
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
import offer_audit
from engine import public_url,scrub


class OfferTest(unittest.TestCase):
    def setUp(self):
        self.data=json.loads((ROOT/"benchmarks/official-store/ledger.json").read_text(encoding="utf-8"))

    def test_example_distinguishes_unknowns_from_missing_followthrough(self):
        report=offer_audit.audit(self.data)
        self.assertEqual(report["status"],"limited")
        self.assertFalse(report["issues"])
        self.assertIn("check-departure",report["pending"]["A2"])
        self.assertEqual(report["official"]["B1"]["detail"],"not-found")
        self.assertEqual(report["official"]["A2"]["detail"],"read")

    def test_no_cross_seller_price_or_dates(self):
        self.data["decisions"][0]["claims"]["price"]="B1-price"
        self.data["observations"][0]["date"]="2026-12-18"
        report=offer_audit.audit(self.data)
        self.assertIn("price-source-mismatch",report["issues"]["A2"])
        self.assertIn("availability-source-mismatch",report["issues"]["A2"])

    def test_omitted_candidate_and_official_product(self):
        self.data["decisions"].pop(0)
        self.data["official"][0]["products"].pop(0)
        report=offer_audit.audit(self.data)
        self.assertIn("missing-decision",report["issues"]["A2"])
        self.assertIn("official-product-missing",report["issues"]["A2"])

    def test_no_coupon_as_regular_or_selection_as_departure(self):
        self.data["observations"][1].pop("eligibility")
        self.data["observations"][1]["conditional"]=True
        self.data["observations"][0]["departure"]="selectable"
        self.data["decisions"][0]["claims"]["departure"]="A2-price"
        report=offer_audit.audit(self.data)
        self.assertIn("discount-without-conditions",report["issues"]["B1"])
        self.assertIn("conditional-as-regular",report["issues"]["B1"])
        self.assertIn("departure-not-established",report["issues"]["A2"])

    def test_product_identifiers_are_not_phones(self):
        item=self.data["discovered"][0]["url"]
        self.assertEqual(public_url(item),item)
        self.assertNotEqual(public_url(item),public_url(item.replace("893","894")))
        for number in ("010-1234-5678","+82 10 1234 5678","02-123-4567"):
            self.assertEqual(scrub(number),"[phone]")
        self.assertNotIn("private-ref",scrub("https://example.org/?art=private-ref&next=2"))


    def test_price_and_discount_reject_non_numeric_nonfinite_boolean_and_negative(self):
        from copy import deepcopy
        for field in ("price","discount"):
            for value in (True,False,float("nan"),float("inf"),float("-inf"),-1,"119400"):
                with self.subTest(field=field,value=value):
                    data=deepcopy(self.data)
                    data["observations"][1][field]=value
                    self.assertIn(field+"-invalid-amount",offer_audit.audit(data)["issues"]["B1"])
        for result in ({"price":0,"discount":0},{"price":0.75,"discount":0.2},{"price":10**400,"discount":1}):
            data=deepcopy(self.data)
            data["observations"][1].update(result)
            self.assertNotIn("B1",offer_audit.audit(data)["issues"])

    def test_conditional_final_price_is_checked_only_with_same_offer_and_currency(self):
        from copy import deepcopy
        for change,issue in (({"discount":200000},"discount-above-regular"),
                             ({"currency":"USD"},"discount-currency-mismatch"),
                             ({"currency":"₩"},"currency-unverified")):
            with self.subTest(change=change):
                data=deepcopy(self.data)
                conditional={**data["observations"][1],**change,"id":"coupon","conditional":True}
                data["observations"].append(conditional)
                data["decisions"][1]["claims"]["discount"]="coupon"
                self.assertIn(issue,offer_audit.audit(data)["issues"]["B1"])
                conditional["seller"]="다른 판매자"
                issues=offer_audit.audit(data)["issues"]["B1"]
                self.assertIn("discount-source-mismatch",issues)
                self.assertNotIn(issue,issues)

    def test_currency_casing_and_mathematically_equal_prices_do_not_imply_fx(self):
        data=self.data
        old=data["observations"][1]
        data["observations"].append({**old,"id":"coupon","conditional":True,"currency":" krw ",
                                      "discount":old["price"]})
        data["decisions"][1]["claims"]["discount"]="coupon"
        self.assertNotIn("B1",offer_audit.audit(data)["issues"])
