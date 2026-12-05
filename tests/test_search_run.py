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


    def test_firsthand_read_order_does_not_promote_unrelated_review_or_change_evidence(self):
        rows = [dict(rank=1, url=MOBILE, title="기기 설정 안내"),
                dict(rank=2, url="https://example.org/wheel", title="바퀴 교체 후기"),
                dict(rank=3, url="https://example.org/part", title="버튼 교환 후기"),
                dict(rank=4, url="https://example.org/guide", title="바퀴 일반 안내")]
        search = dict(provider="google", query="바퀴 고장", status="applied", results=rows)
        basic = analyze(dict(searches=[search]))
        self.assertNotIn("read_order", basic)
        run = dict(intent="firsthand", searches=[search], topic_terms=["바퀴"], conditions=["결과"])
        review = analyze(run)
        choice = review["read_order"][0]
        self.assertEqual(("reported_event", 2), (choice["reason"], choice["path"]["rank"]))
        self.assertEqual(basic["ranked"], review["ranked"])
        self.assertEqual(["결과"], review["unverified_conditions"])
        self.assertEqual({}, review["evidence"])
        run["evidence"] = [dict(url=choice["url"], kind="lead", read="body", observation="원문 확인")]
        self.assertEqual(MOBILE, analyze(run)["read_order"][0]["url"])

    def test_firsthand_with_missing_titles_preserves_single_list_order(self):
        rows = [dict(rank=2, url=MOBILE), dict(rank=3, url="https://example.org/post")]
        search = dict(provider="cafe", query="후기", status="applied", results=rows)
        run = analyze(dict(intent="firsthand", searches=[search]))
        self.assertEqual([2, 3], [r["path"]["rank"] for r in run["read_order"]])

    def test_subject_can_distinguish_similar_symptoms_on_different_objects(self):
        search = dict(provider="google", query="가방 지퍼", status="applied", results=[
            dict(rank=1, url=MOBILE, title="점퍼 지퍼 교체 후기"),
            dict(rank=2, url="https://example.org/bag", title="백팩 지퍼가 벌어져요")])
        result = analyze(dict(intent="firsthand", searches=[search], topic_terms=["지퍼"],
                              subject_terms=["가방", "백팩"]))
        self.assertEqual([2, 1], [item["path"]["rank"] for item in result["read_order"]])

    def test_service_guide_and_a_firsthand_service_review(self):
        rows = [dict(rank=1, url=MOBILE, title="도서관 대출 신청 안내"),
                dict(rank=6, url="https://example.org/loan", title="도서관 대출 이용 후기")]
        search = dict(provider="naver", query="도서관 대출", status="applied", results=rows)
        ranked = analyze(dict(intent="firsthand", topic_terms=["대출"], subject_terms=["도서관"],
                              searches=[search]))["read_order"]
        self.assertEqual(["reported_event", "service_guidance"], [r["reason"] for r in ranked])

    def test_generic_advice_does_not_outrank_a_first_person_account(self):
        search = dict(provider="google", query="배송 지연", status="applied", results=[
            dict(rank=1, url=MOBILE, title="배송 지연 보상받는 법"),
            dict(rank=4, url="https://example.org/parcel", title="배송 지연 겪었어요, 보상받는 법")])
        rows = analyze(dict(intent="firsthand", searches=[search], subject_terms=["배송"],
                            topic_terms=["지연"]))["read_order"]
        self.assertEqual(["personal_wording", "service_guidance"], [r["reason"] for r in rows])
