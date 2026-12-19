import unittest
from scripts.search_run import analyze, plan_followup, source_key

MOBILE = "https://m.dcinside.com/board/example/14"
DESKTOP = "https://gall.dcinside.com/mgallery/board/view/?id=example&no=14"


def first_experience_run():
    return dict(intent="firsthand", topic_terms=["조립", "보정"], subject_terms=["의자"], searches=[
        dict(provider="google", scope="web", query="의자 첫조립 보정 후기", status="applied", results=[
            dict(rank=1, url=MOBILE, title="의자 처음 조립했다"),
            dict(rank=2, url="https://example.org/brief", title="첫 의자 조립/보정 ..."),
            dict(rank=3, url="https://m.blog.naver.com/example/31", title="첫 의자 조립/보정후기"),
            dict(rank=4, url="https://example.org/lower", title="처음 의자 보정 후기"),
        ]),
        dict(provider="naver", scope="blog", query="의자 조립 보정 결과 후기", status="applied", results=[
            dict(rank=3, url="https://example.org/outcome", title="의자 보정 결과 받아본 후기"),
        ]),
    ])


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

    def test_rich_seed_prefers_a_qualified_review_within_two_reads(self):
        run = first_experience_run()
        seed, followup = run["searches"]
        result = analyze(run)
        first, second = result["read_order"][:2]
        self.assertEqual([MOBILE, seed["results"][2]["url"]], [first["url"], second["url"]])
        self.assertEqual((3, "first_experience_match"), (second["path"]["rank"], second["reason"]))
        self.assertAlmostEqual(2.05, second["priority"])
        self.assertEqual(result["ranked"], analyze(dict(run, intent=None))["ranked"])
        reasons = {row["url"]: row["reason"] for row in result["read_order"]}
        self.assertEqual("subject_match", reasons[seed["results"][1]["url"]])
        self.assertEqual("topic_review", reasons[seed["results"][3]["url"]])
        self.assertEqual("personal_wording", reasons[followup["results"][0]["url"]])
        self.assertEqual("rich_firsthand", plan_followup(dict(
            seed, topic_terms=run["topic_terms"], subject_terms=run["subject_terms"]))["reason"])

    def test_first_experience_bonus_requires_a_qualified_rich_seed(self):
        for case in ("unqualified_query", "newness_query", "unqualified_review", "guide_review",
                     "commercial_review", "unrelated_review", "weak_first", "advice_majority",
                     "missing_topic_terms", "required_channel"):
            with self.subTest(case=case):
                run = first_experience_run()
                seed = run["searches"][0]
                first, second, review, fourth = seed["results"]
                if case == "unqualified_query":
                    seed["query"] = "의자 조립 보정 후기"
                elif case == "newness_query":
                    seed["query"] = "새 의자 조립 보정 후기"
                elif case == "unqualified_review":
                    review["title"] = "의자 조립/보정후기"
                elif case == "guide_review":
                    review["title"] = "첫 의자 보정 가이드, 직접 해보니"
                elif case == "commercial_review":
                    review["title"] = "첫 의자 보정 후기, 지금 예약"
                elif case == "unrelated_review":
                    review["title"] = "첫 책상 조립/보정후기"
                elif case == "weak_first":
                    first["title"] = "처음 의자 보정 후기"
                elif case == "advice_majority":
                    guide = "처음 의자 보정하는 법"
                    second["title"] = fourth["title"] = guide
                    seed["results"].append(dict(rank=5, url="https://example.org/guide", title=guide))
                elif case == "missing_topic_terms":
                    run["topic_terms"] = []
                elif case == "required_channel":
                    run["required_channel"] = "지정 채널"
                reasons = {row["url"]: row["reason"] for row in analyze(run)["read_order"]}
                self.assertNotIn("first_experience_match", reasons.values())
                if case == "guide_review":
                    self.assertEqual("personal_wording", reasons[review["url"]])

    def test_alias_does_not_activate_first_experience_bonus(self):
        run = first_experience_run()
        review = run["searches"][0]["results"][2]
        review["url"] = DESKTOP
        order = analyze(run)["read_order"]
        self.assertNotIn("first_experience_match", [row["reason"] for row in order])
        self.assertEqual([MOBILE, run["searches"][1]["results"][0]["url"]],
                         [row["url"] for row in order[:2]])

    def test_first_experience_queue_excludes_opened_articles_and_their_aliases(self):
        run = first_experience_run()
        run["evidence"] = [dict(url=DESKTOP, kind="lead", read="body")]
        review = run["searches"][0]["results"][2]["url"]
        self.assertEqual(review, analyze(run)["read_order"][0]["url"])
        run["evidence"].append(dict(url="https://blog.naver.com/example/31?viewType=pc",
                                    kind="lead", read="body"))
        self.assertEqual(run["searches"][1]["results"][0]["url"], analyze(run)["read_order"][0]["url"])

    def test_stronger_followup_can_win_with_or_without_the_first_qualifier(self):
        for title, rank, expected_position, reason in [
            ("처음 의자 보정 결과 받아봤어요", 4, 1, "first_experience_match"),
            ("의자 보정 수리 후기", 1, 0, "reported_event"),
        ]:
            with self.subTest(title=title):
                run = first_experience_run()
                followup = run["searches"][1]["results"][0]
                followup.update(title=title, rank=rank)
                order = analyze(run)["read_order"]
                self.assertEqual(followup["url"], order[expected_position]["url"])
                self.assertEqual(reason, order[expected_position]["reason"])

    def test_mixed_guide_in_a_followup_keeps_only_its_base_personal_score(self):
        run = first_experience_run()
        followup = run["searches"][1]["results"][0]
        followup["title"] = "처음 의자 보정 가이드, 결과물을 받아봤어요"
        order = analyze(run)["read_order"]
        self.assertEqual("first_experience_match", order[1]["reason"])
        guide = next(row for row in order if row["url"] == followup["url"])
        self.assertEqual("personal_wording", guide["reason"])
        self.assertAlmostEqual(1.95, guide["priority"])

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


class QueryFeedbackTest(unittest.TestCase):
    def setUp(self):
        self.second = "https://example.org/post/2"
        self.third = "https://example.org/post/3"
        self.search = dict(provider="dcinside", scope="galaxy", query="KT 올갈이", status="applied",
                           results=[dict(rank=1, url=MOBILE), dict(rank=2, url=self.second),
                                    dict(rank=3, url=self.third)])
        self.config = dict(seed="KT 올갈이", provider="dcinside", scope="galaxy")
        self.run = dict(searches=[self.search], query_feedback=self.config,
                        conditions=["Fold7 coverage"], evidence=[])

    def evidence(self, url, observation, *, kind="lead", read="body"):
        self.run["evidence"].append(dict(url=url, kind=kind, read=read, observation=observation))

    def test_korean_feedback_counts_canonical_sources_without_changing_the_audit(self):
        self.run["intent"] = "firsthand"
        self.config["seed"] = "  KT  올갈이  "
        self.evidence(MOBILE, "올갈이 자기부담금 자기부담금")
        self.evidence(DESKTOP, "자기부담금 폰체인지폴드8", read="comment")
        self.evidence(DESKTOP, "폰체인지폴드8", read="attachment")
        self.assertEqual([], analyze(self.run)["suggested_queries"])
        self.evidence(self.second, "자기부담금", read="attachment")

        before = analyze({k: v for k, v in self.run.items() if k != "query_feedback"})
        after = analyze(self.run)
        self.assertEqual([dict(provider="dcinside", scope="galaxy", query="KT  올갈이 자기부담금",
                               term="자기부담금", source_count=2, source_urls=[MOBILE, self.second])],
                         after.pop("suggested_queries"))
        self.assertEqual(before, after)
        self.assertEqual(["Fold7 coverage"], after["unverified_conditions"])

    def test_only_short_positive_observations_from_applied_in_scope_sources_vote(self):
        self.config["source"] = dict(provider="dcinside", scope="galaxy")
        for row in self.search["results"]:
            row["title"] = "clickbait clickbait sponsored"
        self.evidence(MOBILE, "갈라짐 the and click here 후기 확인", kind="direct")
        self.evidence(self.second, "갈라짐 the and click here 후기 확인", read="comment")
        for url in (MOBILE, self.second):
            self.evidence(url, "추측용어", kind="unknown")
            self.evidence(url, "불일치용어", kind="conflict", read="comment")
            self.evidence(url, "검색미리보기", read="snippet")
            self.evidence(url, "덤프용어 " * 101)
        for provider, scope, status in (("google", "galaxy", "applied"),
                                        ("dcinside", "other", "applied"),
                                        ("dcinside", "galaxy", "unverified"),
                                        ("dcinside", "galaxy", "blocked")):
            url = f"https://example.org/{provider}/{scope}/{status}"
            self.run["searches"].append(dict(provider=provider, scope=scope, status=status, query="별도 질의",
                                             results=[dict(rank=1, url=url)]))
            self.evidence(url, "범위밖용어 갈라짐")
        self.evidence("https://example.org/unlisted", "범위밖용어 갈라짐")

        result = analyze(self.run)["suggested_queries"]
        self.assertEqual([("갈라짐", 2)], [(row["term"], row["source_count"]) for row in result])
        self.run["required_channel"] = "other"
        self.assertEqual([], analyze(self.run)["suggested_queries"])
        self.run["required_channel"] = "galaxy"
        self.assertEqual(result, analyze(self.run)["suggested_queries"])

        self.search["scope"] = self.config["source"]["scope"] = "boards/galaxy"
        self.assertEqual(result, analyze(self.run)["suggested_queries"])

    def test_identifiers_and_english_keep_observed_spelling_and_distinct_counts(self):
        self.config.update(seed="Router disconnect", max_suggestions=10)
        self.evidence(MOBILE, "ROUTER watchdog SM-F966N ERR_CONN_RESET v1.2.3 0x80070005 12345")
        self.evidence(self.second, "watchdog sm-f966n err_conn_reset V1.2.3 0X80070005 12345")
        self.evidence(self.third, "watchdog")

        result = analyze(self.run)["suggested_queries"]
        self.assertEqual(("watchdog", 3), (result[0]["term"], result[0]["source_count"]))
        self.assertEqual({"SM-F966N", "ERR_CONN_RESET", "v1.2.3", "0x80070005"},
                         {row["term"] for row in result[1:]})
        self.assertTrue(all(row["query"] == f"Router disconnect {row['term']}" for row in result))
        self.config.update(min_sources=3, max_suggestions=1)
        self.assertEqual(result[:1], analyze(self.run)["suggested_queries"])

    def test_same_route_attempted_and_manual_queries_are_suppressed_before_the_limit(self):
        self.config.update(seed="router", max_suggestions=1)
        for url in (MOBILE, self.second, self.third):
            self.evidence(url, "watchdog recovery")
        for url in (MOBILE, self.second):
            self.evidence(url, "telemetry checksum")
        self.run["searches"].extend([
            dict(self.search, status="empty", query=" ROUTER  Watchdog ", results=[]),
            dict(self.search, status="empty", scope="other", query="router checksum", results=[]),
        ])
        self.run["terms"] = [dict(url=MOBILE, phrase="recovery", query="router  Recovery",
                                  provider="dcinside", scope="galaxy")]

        result = analyze(self.run)
        self.assertEqual([dict(query="router  Recovery", provider="dcinside", scope="galaxy")],
                         result["pending_queries"])
        self.assertEqual(["router checksum"], [row["query"] for row in result["suggested_queries"]])

    def test_invalid_feedback_config_is_rejected(self):
        for changes in (None, [], {}, dict(self.config, seed=" \t "), dict(self.config, seed="a\nb"),
                        dict(self.config, provider=""), dict(self.config, scope=None),
                        dict(self.config, min_sources=True), dict(self.config, min_sources=1),
                        dict(self.config, max_suggestions=0), dict(self.config, max_suggestions=11),
                        dict(self.config, source=None), dict(self.config, source={"provider": "google"}),
                        dict(self.config, source={"provider": "google", "scope": "", "unexpected": True}),
                        dict(self.config, unexpected=True)):
            with self.subTest(config=changes), self.assertRaises(ValueError):
                analyze(dict(self.run, query_feedback=changes))

    def test_urls_addresses_paths_and_credential_shapes_do_not_supply_terms(self):
        observation = (r"checksum https://host.example/trackingCode supportBox@host.example "
                       r"C:\builds\artifactName /tmp/pipelineName site:restricted.example "
                       r"ghp_fakeToken github_pat_fakeToken GHS_fakeToken tvly-fakeToken "
                       r"sk-proj-fakeToken sk-svcacct-fakeToken")
        for url in (MOBILE, self.second):
            self.evidence(url, observation)
        result = analyze(self.run)["suggested_queries"]
        self.assertEqual(["checksum"], [row["term"] for row in result])

    def test_read_web_docs_can_inform_github_without_ranked_document_urls(self):
        self.config.update(seed="query expansion", provider="github", scope="repositories")
        self.run["searches"] = []
        self.evidence("https://example.org/pyserini/docs", "Pyserini RM3 query expansion", read="attachment")
        self.evidence("https://example.org/pyterrier/docs", "PyTerrier RM3 query expansion", read="body")
        self.run["terms"] = [dict(url="https://example.org/pyterrier/docs", phrase="RM3",
                                  query="RM3 examples", provider="github", scope="repositories")]

        output = analyze(self.run)
        self.assertEqual([], output["ranked"])
        self.assertEqual([dict(provider="github", scope="repositories", query="query expansion RM3", term="RM3",
                               source_count=2, source_urls=["https://example.org/pyserini/docs",
                                                            "https://example.org/pyterrier/docs"])],
                         output["suggested_queries"])
        self.assertEqual(["RM3 examples"], [row["query"] for row in output["pending_queries"]])

        seed = "query expansion for short technical documentation searches"
        self.config["seed"] = seed
        self.assertEqual([f"{seed} RM3"], [row["query"] for row in analyze(self.run)["suggested_queries"]])
        self.config["source"] = dict(provider="google", scope="")
        self.assertEqual([], analyze(self.run)["suggested_queries"])

    def test_scoped_github_docs_can_inherit_an_applied_parent_in_the_same_repo(self):
        repo = "https://github.com/example/tools"
        self.config.update(seed="query expansion", provider="github", scope="code",
                           source=dict(provider="google", scope="repo:example/tools"))
        self.run["searches"] = [dict(provider="google", scope="repo:example/tools", query="tools",
                                     status="applied", results=[dict(rank=1, url=repo)]),
                                dict(provider="google", scope="repo:example/tools", query="other",
                                     status="unverified", results=[dict(rank=1, url=f"{repo}/tree/dev")])]
        for url, parent in ((f"{repo}/blob/main/docs/one.md", repo),
                            (f"{repo}/blob/main/docs/one.md#heading", repo),
                            (f"{repo}/blob/main/docs/two.md", repo),
                            (f"{repo}/blob/dev/docs/unverified.md", f"{repo}/tree/dev"),
                            (f"{repo}/blob/main/docs/orphan.md", f"{repo}/blob/main/README.md"),
                            ("https://github.com/example/tools-other/blob/main/docs/one.md", repo),
                            ("https://example.org/tools/docs/one", repo)):
            self.evidence(url, "RM3")
            self.run["evidence"][-1]["discovered_from"] = parent

        output = analyze(self.run)
        self.assertEqual([repo], [row["url"] for row in output["ranked"]])
        self.assertEqual([dict(provider="github", scope="code", query="query expansion RM3",
                               term="RM3", source_count=2,
                               source_urls=[f"{repo}/blob/main/docs/one.md", f"{repo}/blob/main/docs/two.md"])],
                         output["suggested_queries"])

        self.config["source"]["scope"] = "repository documentation"
        self.run["searches"][0]["scope"] = "repository documentation"
        self.assertEqual([], analyze(self.run)["suggested_queries"])


class ConditionGroupRegression(unittest.TestCase):
    def check(self, entries, groups=None):
        import search_run
        run={"searches":[],"conditions":["course","date"],"evidence":entries}
        if groups is not None:
            run["condition_groups"]=groups
        return search_run.analyze(run)

    def evidence(self, suffix, cond, case=None, kind="direct"):
        row=dict(url="https://example.org/"+suffix,kind=kind,read="body",observation="Verified excerpt",conditions=cond)
        if case is not None:
            row["case_id"]=case
        return row

    def test_different_documents_unkeyed_do_not_join(self):
        g=[dict(id="booking",conditions=["course","date"])]
        result=self.check([self.evidence("a",["course"]),self.evidence("b",["date"])],g)
        self.assertEqual(result["unverified_conditions"],[])
        self.assertEqual(result["unverified_groups"],["booking"])

    def test_verified_case_id_can_join_across_sources(self):
        g=[dict(id="booking",conditions=["course","date"])]
        result=self.check([self.evidence("a",["course"],"A"),self.evidence("b",["date"],"A")],g)
        self.assertEqual(result["group_checks"][0]["state"],"satisfied")

    def test_conflict_does_not_poison_other_case_or_disappear(self):
        g=[dict(id="booking",conditions=["course","date"])]
        entries=[self.evidence("a",["course","date"],"A"),self.evidence("b",["date"],"A","conflict")]
        self.assertEqual(self.check(entries,g)["group_checks"][0]["state"],"conflict")
        entries.append(self.evidence("c",["course","date"],"B"))
        out=self.check(entries,g)
        self.assertEqual(out["group_checks"][0]["state"],"satisfied")
        self.assertEqual(out["condition_conflicts"],["date"])
        self.assertEqual(self.check(entries)["condition_conflicts"],["date"])

    def test_group_schema_and_case_id_validation(self):
        for groups in ({},[dict(id="bad",conditions=["course","unknown"])],
                       [dict(id="bad",conditions=["course","course"])],
                       [dict(id="",conditions=["course","date"])]):
            with self.subTest(groups=groups),self.assertRaises(ValueError):
                self.check([],groups)
        with self.assertRaises(ValueError):
            self.check([self.evidence("a",["course"]," ")])
