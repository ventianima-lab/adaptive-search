import unittest
from scripts.search_run import analyze, plan_followup, source_key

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

    def test_compact_topic_review_and_completed_action_take_priority_over_a_guide(self):
        rows = [dict(rank=1, url=MOBILE, title="의자 조립, 보정 전 3곳 확인"),
                dict(rank=3, url="https://example.org/review", title="의자 조립/보정후기"),
                dict(rank=4, url="https://example.org/outcome", title="의자 조립해서 받아봤어요")]
        search = dict(provider="google", scope="web", query="의자 조립 조건", status="applied", results=rows)
        record = dict(intent="firsthand", topic_terms=["조립", "보정"], subject_terms=["의자"],
                      conditions=["결과"], searches=[search])
        result = analyze(record)
        order = result["read_order"]
        self.assertEqual(["personal_wording", "topic_review", "service_guidance"],
                         [item["reason"] for item in order])
        self.assertEqual(dict(rows[1], provider="google", scope="web", query=search["query"]), order[1]["path"])
        self.assertEqual([1, 3, 4], [item["paths"][0]["rank"] for item in result["ranked"]])
        self.assertEqual(["결과"], result["unverified_conditions"])

    def test_followup_preserves_read_seed_and_skips_its_alias(self):
        seed = dict(provider="google", query="가구 교환", status="applied",
                    results=[dict(rank=1, url=MOBILE, title="가구 교환하고 재설치하기")])
        followup = dict(seed, query="가구 교환 후기", results=[
            dict(rank=1, url="https://example.org/followup", title="가구 교환 후기"),
            dict(rank=2, url=DESKTOP, title="가구 교환 후기"),
            dict(rank=3, url="https://example.org/other", title="가구 교환 후기")])
        run = dict(searches=[seed, followup], intent="firsthand", topic_terms=["교환"], subject_terms=["가구"])
        order = analyze(run)["read_order"]
        self.assertEqual((MOBILE, seed["query"], 1, "planned_seed"),
                         (order[0]["url"], order[0]["path"]["query"], order[0]["path"]["rank"], order[0]["reason"]))
        self.assertEqual(followup["results"][0]["url"], order[1]["url"])
        self.assertEqual(followup["results"][0]["url"],
                         analyze(dict(run, required_channel="지정 채널"))["read_order"][0]["url"])
        unrelated = dict(run, searches=[seed, dict(followup, query="가구 교환 비용")])
        self.assertEqual(followup["results"][0]["url"], analyze(unrelated)["read_order"][0]["url"])
        evidence = dict(url=MOBILE, kind="direct", read="body", observation="직접 교환함", conditions=["교환"])
        output = analyze(dict(run, evidence=[evidence], conditions=["교환"]))
        self.assertEqual([r["url"] for r in followup["results"][::2]], [r["url"] for r in output["read_order"]])
        self.assertEqual([evidence], output["evidence"][source_key(MOBILE)])
        self.assertEqual([], output["unverified_conditions"])
        self.assertEqual([MOBILE, DESKTOP], [path["url"] for path in output["ranked"][0]["paths"]])

    def test_sales_language_alone_is_weak_but_explicit_outcomes_still_count(self):
        titles = ["그릇 복원 / 지금 예약", "그릇 복원 / 지금 예약 가능, 결과물을 받아봤어요",
                  "그릇 복원 후기"]
        results = [dict(rank=i, url=f"https://example.org/{i}", title=title)
                   for i, title in enumerate(titles, 1)]
        record = dict(query="그릇 복원", topic_terms=["복원"], subject_terms=["그릇"], results=results)
        output = analyze(dict(intent="firsthand", topic_terms=record["topic_terms"],
                              subject_terms=record["subject_terms"],
                              searches=[dict(provider="google", status="applied", **record)]))
        self.assertEqual(["personal_wording", "topic_review", "service_guidance"],
                         [r["reason"] for r in output["read_order"]])
        self.assertEqual("rich_firsthand", plan_followup(record)["reason"])

    def test_followup_requires_distinct_relevant_review_candidates(self):
        review = dict(url=MOBILE, title="의자 조립/보정후기")
        record = dict(query="의자 조립", topic_terms=["조립", "보정"], subject_terms=["의자"], results=[
            review, dict(review, url=DESKTOP),
            dict(url="https://example.org/unrelated", title="책상 조립 후기")])
        self.assertEqual(dict(use_broad_google=True, query="의자 조립 후기", reason="sparse_firsthand"),
                         plan_followup(record))
        record["results"].append(dict(url="https://example.org/review", title="의자 조립했다"))
        self.assertEqual(dict(use_broad_google=False, query=None, reason="rich_firsthand"),
                         plan_followup(record))

    def test_followup_favors_breadth_when_advice_is_the_majority(self):
        titles = ["가구 교환 후기", "가구 교환해봤어요", "가구 교환 방법 후기",
                  "가구 교환 전 3곳 점검", "가구 교환 순서"]
        record = dict(query="가구 교환", topic_terms=["교환"], subject_terms=["가구"], results=[
            dict(url=f"https://example.org/{i}", title=title) for i, title in enumerate(titles)])
        self.assertEqual(dict(use_broad_google=True, query="가구 교환 후기", reason="advice_dominates"),
                         plan_followup(record))

    def test_generic_review_marker_does_not_turn_a_guide_into_a_planned_seed(self):
        seed = dict(provider="google", query="가구 교환", status="applied",
                    results=[dict(rank=1, url=MOBILE, title="가구 교환 방법 후기")])
        followup = dict(seed, query="가구 교환 후기", results=[
            dict(rank=1, url="https://example.org/guide", title="가구 교환 방법 후기"),
            dict(rank=2, url="https://example.org/review", title="가구 교환했다, 받은 뒤 확인하는 법")])
        order = analyze(dict(searches=[seed, followup], intent="firsthand", topic_terms=["교환"]))["read_order"]
        self.assertEqual(["personal_wording", "service_guidance", "service_guidance"],
                         [row["reason"] for row in order])
        self.assertEqual(followup["results"][1]["url"], order[0]["url"])

    def test_followup_preserves_required_channel_even_without_candidates(self):
        self.assertEqual(dict(use_broad_google=False, query=None, reason="required_channel"),
                         plan_followup(dict(query="가구 교환", results=[], required_channel="지정 카페")))

    def test_followup_only_replaces_a_standalone_review_suffix(self):
        for query, expected in [
            ("가구 교환 후기", "가구 교환 경험담"),
            ("가구  교환 경험담 ", "가구  교환 후기"),
            ("후기", "경험담"),
            ("가구 조선후기", "가구 조선후기 후기"),
            ('가구 "후기"', '가구 "후기" 후기'),
        ]:
            with self.subTest(query=query):
                self.assertEqual(expected, plan_followup(dict(query=query, results=[]))["query"])
