import unittest
from scripts.search_run import analyze, source_key

MOBILE = "https://m.dcinside.com/board/example/14"
DESKTOP = "https://gall.dcinside.com/mgallery/board/view/?id=example&no=14"


class SearchRunTest(unittest.TestCase):
    def test_aliases_preserve_provenance_without_extra_vote(self):
        rows = [{"url": MOBILE, "rank": 1}, {"url": DESKTOP, "rank": 3}]
        search = dict(provider="google", query="짧은 말", status="applied", results=rows)
        run = analyze({"searches": [search, search, dict(search, provider="naver")]})
        item, = run["ranked"]
        self.assertEqual(4, len(item["paths"]))
        self.assertAlmostEqual(2/61, item["score"])

    def test_query_not_applied(self):
        run = analyze({"searches": [dict(provider="cafe", query="포함", status="unverified",
                                         results=[dict(url=MOBILE, rank=1)])]})
        self.assertFalse(run["ranked"])
        self.assertEqual("unverified", run["search_notes"][0]["status"])

    def test_lead_and_unseen_scope(self):
        run = {"conditions": ["세대"], "searches": [],
               "evidence": [dict(url=MOBILE, kind="lead", read="comment", observation="신형 전용 별칭",
                                 conditions=["세대"])],
               "terms": [dict(url=DESKTOP, phrase="별칭", query="기종 별칭", provider="naver")]}
        result = analyze(run)
        self.assertEqual(["세대"], result["unverified_conditions"])
        self.assertEqual("기종 별칭", result["pending_queries"][0]["query"])
        run["terms"][0]["phrase"] = "추측"
        with self.assertRaises(ValueError):
            analyze(run)

    def test_summary_is_not_direct_evidence(self):
        with self.assertRaises(ValueError):
            analyze({"searches": [], "evidence": [dict(url=MOBILE, kind="direct", read="snippet",
                                                       observation="일부 설명")]})

    def test_unrelated_urls_keep_identity(self):
        self.assertNotEqual(source_key(MOBILE), source_key(MOBILE.replace("example","else")))
        self.assertNotEqual(source_key("https://example.org/products?variant=1"),
                            source_key("https://example.org/products?variant=2"))

    def test_legacy_blog_route_matches_the_same_public_post(self):
        self.assertEqual(source_key("https://blog.naver.com/PostView.naver?blogId=ax&logNo=15"),
                         source_key("https://m.blog.naver.com/ax/15"))
