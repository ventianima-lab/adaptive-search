from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from engine import Replay,run
from engine_routes import link_cards

CATALOG="https://example.org/shop/"
ITEM=CATALOG+"item.php?it_id=1745209893"
Q="교토 버스투어"
NAME="여행 한 그릇"


class RouteTest(unittest.TestCase):
    def test_track_operators_and_follow_real_catalog_link_within_open_budget(self):
        operator=NAME+" 공식몰"
        raw=dict(searches=[
            dict(provider="google",scope="web",query=Q,status="empty"),
            dict(provider="google",scope="web",query=operator,status="applied",results=[
                dict(url=CATALOG,title=operator,rank=1)])],
            opens={CATALOG:dict(url=CATALOG,status="body-read",body="예약 상품 목록",links=[
                dict(title="교토 4곳",url=ITEM),
                dict(title="교토 2곳",url="https://unrelated.example.net/shop/item.php?it_id=12")]),
                ITEM:dict(url=ITEM,status="body-read",body="교토 4곳 상품")})
        out=run(Q,Replay(raw),operators=[NAME,"확인 전"],intent="booking",searches=2,opens=2)
        self.assertEqual([r["url"] for r in out["opens"]],[CATALOG,ITEM])
        self.assertEqual(out["budget"]["searches_used"],2)
        self.assertEqual(out["catalog_links"][0]["scope"],CATALOG)
        self.assertEqual([o["status"] for o in out["operators"]],["needs-authority-check","unattempted"])

    def test_never_guess_checkout_or_other_operators(self):
        links=[{"title":"교토","url":u} for u in [ITEM,CATALOG+"cart/",CATALOG+"item?delete=1",
            CATALOG+"item?redirect=1",CATALOG+"checkout/item/12","https://example.org.evil.example.net/shop/"]]
        self.assertEqual([x["url"] for x in link_cards(CATALOG,links,Q,(),())],[ITEM])

    def test_no_automatic_widening_of_user_scope(self):
        out=run("지방 출발",Replay({}),routes=["naver:cafe"],intent="vehicle",searches=2,opens=0)
        self.assertEqual([r["provider"] for r in out["searches"]],["naver","naver"])
        self.assertTrue(all("site:" not in r["query"] for r in out["searches"]))

    def test_specialty_routes_branch_on_intent(self):
        for intent,phrase,route in [("vehicle","site:encar.com","google"),("booking","공식몰","naver"),
                                    ("flight","항공권","naver"),("product","교토","shopping")]:
            with self.subTest(intent=intent):
                second=run(Q,Replay({}),intent=intent,searches=2,opens=0)["searches"][1]
                self.assertIn(phrase,second["query"])
                self.assertEqual(second["provider"],route)
        code=run("library",Replay({}),intent="code",searches=3,opens=0)
        self.assertEqual(code["searches"][2]["scope"],"issues")


class KoreaRouteIntegrationTest(unittest.TestCase):
    def test_blocked_shopping_surface_does_not_block_other_provider(self):
        from unittest.mock import patch
        from engine import Live
        live=Live()
        with patch.object(live,"call",side_effect=[{"status":"blocked"},{"status":"empty"}]) as call:
            self.assertEqual(live.search("shopping","naver",Q,5,2)["status"],"blocked")
            self.assertEqual(live.search("shopping","naver",Q,5,2)["status"],"provider-blocked-earlier")
            self.assertEqual(live.search("shopping","danawa",Q,5,2)["status"],"empty")
        self.assertEqual(call.call_count,2)
        self.assertEqual(call.call_args_list[0].args[0],"korea")
        self.assertEqual(call.call_args_list[1].kwargs["scope"],"danawa")

    def test_replay_cli_preserves_actual_vs_requested_scope_and_search_limit(self):
        import json, subprocess, tempfile
        with tempfile.TemporaryDirectory() as tmp:
            data=Path(tmp)/"synthetic.json"
            data.write_text(json.dumps(dict(searches=[dict(provider="daum",scope="cafe",query=Q,
                actual_scope="integrated",status="scope-or-query-unverified",results=[])])),encoding="utf-8")
            cli=Path(__file__).resolve().parents[1]/"scripts"/"engine.py"
            cmd=[sys.executable,"-B",str(cli),Q,"--route","daum:cafe","--replay",str(data),
                 "--opens","0","--searches","1","--brief"]
            out=json.loads(subprocess.check_output(cmd,timeout=15))
            row,=out["searches"]
            self.assertEqual((row["scope"],row["actual_scope"],row["status"],row["count"]),
                  ("cafe","integrated","scope-or-query-unverified",0))
            self.assertEqual(out["budget"]["opens_used"],0)



    def test_shopping_card_only_state_and_candidate_count_reach_full_and_brief_cli(self):
        import json, subprocess, tempfile
        for limit in (2,0,-1,151,True):
            with self.subTest(limit=limit), tempfile.TemporaryDirectory() as tmp:
                data=Path(tmp)/"synthetic.json"
                data.write_text(json.dumps(dict(searches=[dict(provider="shopping",scope="naver",query=Q,
                    actual_scope="naver",status="cards-without-direct-results",results=[],candidate_count=limit)])),encoding="utf-8")
                cli=Path(__file__).resolve().parents[1]/"scripts"/"engine.py"
                cmd=[sys.executable,"-B",str(cli),Q,"--route","shopping:naver","--replay",str(data),
                     "--opens","0","--searches","1"]
                raw=json.loads(subprocess.check_output(cmd,timeout=15))
                brief=json.loads(subprocess.check_output(cmd+["--brief"],timeout=15))
                self.assertEqual(brief["searches"][0]["count"],0)
                self.assertEqual(raw["searches"][0]["results"],[])
                for report in (raw,brief):
                    row,=report["searches"]
                    self.assertEqual(row["status"],"cards-without-direct-results")
                    if type(limit) is int and 0<=limit<=150:
                        self.assertEqual(row["candidate_count"],limit)
                    else:
                        self.assertNotIn("candidate_count",row)



class FlightSourceDiversityTest(unittest.TestCase):
    trip="가온공항 나래공항 왕복"
    market="https://search.faremarket.example.org/compare/flights"
    same_market="https://m.faremarket.example.org/booking/gaonnarae"
    carrier="https://windroute.example.net/flight/schedule"
    other_carrier="https://res.windroute.example.net/flight/return"
    other_site="https://aurora-route.example.com/schedule"

    @staticmethod
    def row(url,title,rank,snippet=""):
        return dict(url=url,title=title,rank=rank,snippet=snippet)

    def payload(self, *, direct_status="body-read", include_alternative_carrier=False):
        row=self.row
        carrier_queries=[row(self.same_market,"별바람항공 항공권 가격비교",1),
            row(self.carrier,"별바람항공 공식 운항 스케줄",2,"여행사를 통해 구입한 표의 안내도 확인하세요.")]
        if include_alternative_carrier:
            carrier_queries.extend([row(self.other_carrier,"별바람항공 공식 귀국편",3),
                                    row(self.other_site,"새벽항공 운항 스케줄",4)])
        return dict(searches=[
            dict(provider="google",scope="web",query=self.trip,status="applied",results=[
                row(self.market,self.trip+" 항공권 가격 비교",1),
                row(self.same_market,self.trip+" 최저가 보기",2),
                row(self.carrier,"별바람항공 / 순항편 안내",3)]),
            dict(provider="naver",scope="integrated",query=self.trip+" 항공권",status="applied",results=[
                row(self.same_market,self.trip+" 항공권 비교",1),
                row(self.market,self.trip+" 항공권 비교 예약",2)]),
            dict(provider="google",scope="web",query=self.trip+" 항공사 공식 운임",status="applied",results=carrier_queries)],
            opens={self.market:dict(url=self.market,status="body-read",body="왕복 항공권 비교 목록"),
                   self.same_market:dict(url=self.same_market,status="body-read",body="다른 모바일 화면의 가격비교"),
                   self.carrier:dict(url=self.carrier,status=direct_status,body="별바람항공 공개 운항 스케줄"),
                   self.other_carrier:dict(url=self.other_carrier,status="body-read",body="별바람항공 귀국편 시간"),
                   self.other_site:dict(url=self.other_site,status="body-read",body="새벽항공 공개 운항 시간")})

    def test_three_searches_two_reads_choose_qualified_carrier_and_different_source(self):
        from engine import brief
        from engine_routes import source_group
        out=run(self.trip,Replay(self.payload()),intent="flight",searches=3,opens=2)
        self.assertEqual(out["budget"]["searches_used"],3)
        self.assertEqual(out["budget"]["opens_used"],2)
        self.assertEqual(out["searches"][-1]["purpose"],"carrier")
        self.assertEqual(out["opens"][0]["url"],self.carrier)
        self.assertEqual(brief(out)["opens"][0]["selection"],"carrier-lead")
        self.assertIn(out["opens"][1]["url"],(self.market,self.same_market))
        self.assertEqual(len({source_group(r["url"]) for r in out["opens"]}),2)
        self.assertEqual(out["finding_status"],"insufficient")
        self.assertEqual(out["operators"],[])

    def test_one_remaining_slot_after_supplied_market_link_is_for_carrier(self):
        out=run(self.trip,Replay(self.payload()),intent="flight",searches=3,opens=2,seed_urls=[self.market])
        self.assertEqual([(x["url"],x["origin"]) for x in out["opens"]],
                         [(self.market,"provided"),(self.carrier,"discovered")])
        self.assertEqual(out["opens"][1]["selection"],"carrier-lead")

    def test_blocked_carrier_does_not_redirect_to_same_source_or_consume_an_extra_open(self):
        out=run(self.trip,Replay(self.payload(direct_status="blocked",include_alternative_carrier=True)),
                intent="flight",searches=3,opens=2)
        self.assertEqual([r["url"] for r in out["opens"]],[self.carrier,self.other_site])
        self.assertEqual([r["status"] for r in out["opens"]],["blocked","body-read"])
        self.assertEqual(out["budget"]["opens_used"],2)

    def test_explicit_route_and_site_still_hold_and_missing_carrier_falls_back(self):
        sites=["faremarket.example.org"]
        scoped=self.trip+" site:"+sites[0]
        data=self.payload()
        data["searches"][0]["query"]=scoped
        data["searches"][0]["provider"]="naver"
        data["searches"][0]["scope"]="integrated"
        out=run(self.trip,Replay(data),intent="flight",routes=["naver:integrated"],sites=sites,searches=3,opens=2)
        self.assertTrue(all(r["provider"]=="naver" and r["scope"]=="integrated" for r in out["searches"]))
        self.assertTrue(all("site:faremarket.example.org" in r["query"] for r in out["searches"]))
        self.assertTrue(out["opens"])
        self.assertTrue(all("faremarket.example.org/" in r["url"] and r.get("selection")!="carrier-lead"
                            for r in out["opens"]))

    def test_cli_replay_reports_selection_without_claiming_official_confirmation(self):
        import json, subprocess, tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"replay.json"
            path.write_text(json.dumps(self.payload()),encoding="utf-8")
            script=Path(__file__).resolve().parents[1]/"scripts"/"engine.py"
            result=subprocess.check_output([sys.executable,"-B",str(script),self.trip,"--replay",str(path),
                "--intent","flight","--searches","3","--opens","2","--brief"],timeout=15)
            out=json.loads(result)
            self.assertEqual((out["opens"][0]["url"],out["opens"][0]["selection"]),(self.carrier,"carrier-lead"))
            self.assertEqual(out["budget"]["opens_used"],2)
            self.assertNotIn("official",out["opens"][0])



    def test_english_carrier_brand_is_a_lead_and_generic_ticket_caption_is_not(self):
        from engine_routes import flight_carrier_leads
        rows=[self.row(self.carrier,"Northern Air | Flight schedule",1),
              self.row(self.market,"Air Tickets: compare flights",2)]
        got=flight_carrier_leads([dict(status="applied",purpose="carrier",results=rows)],())
        self.assertIn(self.carrier,got)
        self.assertNotIn(self.market,got)

    def test_same_origin_product_catalog_detail_remains_eligible(self):
        rows=[dict(provider="google",scope="web",query=Q,status="applied",results=[
            dict(url=CATALOG,title="교토 공식 상품 모음",rank=1)])]
        payload=dict(searches=rows,opens={CATALOG:dict(url=CATALOG,status="body-read",body="공개 상품 목록",
            links=[dict(title="교토 버스투어 상세",url=ITEM)]),
            ITEM:dict(url=ITEM,status="body-read",body="공개 상품 상세와 구성")})
        out=run(Q,Replay(payload),intent="product",searches=1,opens=2)
        self.assertEqual([row["url"] for row in out["opens"]],[CATALOG,ITEM])
        self.assertNotIn("selection",out["opens"][1])



class MarketOpenOrderTest(unittest.TestCase):
    car="가온 루프라인 NX-25 중고차"
    car_a="https://alpha.example.org/cars/detail/a120"
    car_a2="https://m.alpha.example.org/cars/detail/a121"
    car_b="https://beta.example.net/cars/detail/b240"
    market_guide="https://reference.example.com/market/value"
    product="다온 QV-55 Pro 헤드폰 최저가"
    shop_a="https://first-shop.example.org/products/qv5510"
    shop_a2="https://m.first-shop.example.org/products/qv5520"
    compare="https://price-compare.example.net/catalog/qv5560"

    @staticmethod
    def card(url,title,rank,snippet=""):
        return dict(rank=rank,url=url,title=title,snippet=snippet)

    @staticmethod
    def row(provider,scope,query,results):
        return dict(provider=provider,scope=scope,query=query,status="applied" if results else "empty",results=results)

    @staticmethod
    def bodies(*urls):
        return {url:dict(url=url,status="body-read",body="합성 공개 본문 "+url) for url in urls}

    def vehicle_fixture(self,blocked=False):
        r,c=self.row,self.card
        sold="https://closed.example.net/cars/detail/n234"
        other="https://notsame.example.com/cars/detail/nx250"
        review="https://blog.owner.example.net/reviews/car22"
        accessory="https://cover.example.com/product/mat390"
        q=self.car
        typical="2022년식 · 주행거리 45,000km · 1,750만원"
        opens=self.bodies(self.car_a,self.car_a2,self.car_b,self.market_guide,sold,other,review,accessory)
        if blocked:
            opens[self.car_b]["status"]="blocked"
        return dict(searches=[
            r("google","web",q,[
                c(self.market_guide,"루프라인 NX-25 중고차 매매 시세표",1,typical),
                c(review,"루프라인 NX-25 시승기",2,typical),
                c(other,"가온 루프라인 NX-250 개별 매물",3,typical),
                c(sold,"가온 루프라인 NX-25 판매완료",4,typical)]),
            r("google","web",q+" site:encar.com",[
                c(self.market_guide,"루프라인 NX-25 매매 시세표",1,typical),
                c(accessory,"NX-25 전용 카매트",2,"2021년형 50,000원"),
                c(self.car_a,"가온 루프라인 NX-25 개별 매물",3,"2021년식 · 주행거리 38,000km"),
                c(self.car_a2,"가온 루프라인 NX-25 개별 매물",4,"2022년식 · 1,700만원")]),
            r("google","web",q+" site:kcar.com",[
                c(self.car_b,"가온 루프라인 NX-25 개별 매물",1,"2023년식 · 주행거리 49,000km · 1,840만원"),
                c(self.car_a,"가온 루프라인 NX-25 개별 매물",2,"2021년식 · 주행거리 38,000km")])],opens=opens)

    def test_vehicle_three_searches_two_opens_see_last_list_then_read_individual_market_leads(self):
        from engine import brief
        out=run(self.car,Replay(self.vehicle_fixture()),intent="vehicle",searches=3,opens=2)
        self.assertEqual((out["budget"]["searches_used"],out["budget"]["opens_used"]),(3,2))
        self.assertEqual([r["query"] for r in out["searches"]],
                         [self.car,self.car+" site:encar.com",self.car+" site:kcar.com"])
        self.assertEqual([x["url"] for x in out["opens"]],[self.car_b,self.car_a])
        self.assertTrue(all(x["selection"]=="vehicle-listing-lead" for x in brief(out)["opens"]))
        self.assertEqual(out["finding_status"],"insufficient")
        self.assertTrue(all("verified_price" not in x and "in_stock" not in x for x in out["opens"]))

    def test_market_blocked_origin_is_not_reopened_through_a_subdomain(self):
        data=self.vehicle_fixture(blocked=True)
        opens=data["opens"]
        alt="https://m.beta.example.net/cars/detail/b241"
        opens.update(self.bodies(alt))
        data["searches"][-1]["results"].insert(1,self.card(alt,"가온 루프라인 NX-25 상세 매물",2,
                                                         "2022년식 · 51,000km · 1,760만원"))
        data["searches"][-1]["results"][-1]["rank"]=3
        out=run(self.car,Replay(data),intent="vehicle",searches=3,opens=2)
        self.assertEqual([(x["url"],x["status"]) for x in out["opens"]],
                         [(self.car_b,"blocked"),(self.car_a,"body-read")])
        self.assertFalse(any("retry_of" in x for x in out["opens"]))

    def test_exact_purchase_and_price_comparison_beat_reviews_variants_accessories_and_closed_cards(self):
        c,r=self.card,self.row
        q=self.product
        wrong_code="https://actual.example.com/product/qv5500"
        vanilla="https://plain.example.com/products/qv55"
        different_edition="https://variants.example.com/products/qv55-promax"
        accessory="https://accessories.example.net/products/qv55c"
        past="https://archived.example.net/products/qv550"
        review="https://blog.different.example.com/post/trial"
        qv_title="다온 QV-55 Pro 헤드폰"
        data=dict(searches=[
            r("google","web",q,[c(review,qv_title+" 구매 후기",1,"159,000원 구입 경험"),
                                 c(wrong_code,"다온 QV-550 Pro 헤드폰",2,"69,000원"),
                                 c(vanilla,"다온 QV-55 헤드폰",3,"58,900원"),
                                 c(accessory,qv_title+" 전용 이어패드",4,"22,000원"),
                                 c(past,qv_title+" 판매 종료",5,"149,000원"),
                                 c(self.shop_a,qv_title+" 내장 배터리 25시간",6,"159,000원"),
                                 c(different_edition,qv_title+" Max",7,"129,000원")]),
            r("shopping","danawa",q,[c(self.shop_a,qv_title,1,"159,000원"),
                                      c(self.shop_a2,qv_title,2,"158,000원"),
                                      c(different_edition,qv_title+" Max",3,"129,000원")]),
            r("shopping","naver",q,[c(self.compare,qv_title+" 가격비교",1,"167,000원부터")])],
            opens=self.bodies(review,wrong_code,vanilla,accessory,past,self.shop_a,self.shop_a2,self.compare,different_edition))
        report=run(q,Replay(data),intent="product",searches=3,opens=2)
        self.assertEqual((report["budget"]["searches_used"],report["budget"]["opens_used"]),(3,2))
        self.assertEqual({x["url"] for x in report["opens"]},{self.shop_a,self.compare})
        self.assertEqual({x["selection"] for x in report["opens"]},{"product-purchase-lead","product-compare-lead"})
        self.assertNotIn("verified_price",str(report))

    def test_provided_catalog_and_same_origin_detail_survive_scope_without_replenishing_slots(self):
        q="다온 QV-55 Pro 헤드폰"
        catalog="https://maker.example.org/shop/"
        detail="https://maker.example.org/item.php?it_id=1190"
        outside="https://other.example.net/products/qv55"
        sold="https://maker.example.org/products/qv55-sold"
        data=dict(searches=[self.row("google","web",q+" site:maker.example.org",[
            self.card(outside,q+" 139,000원",1),
            self.card(sold,q+" 품절",2)])],
            opens=self.bodies(catalog,detail,outside,sold))
        data["opens"][catalog]["links"]=[
            {"url":detail,"title":q+" 상세"},
            {"url":outside,"title":q+" 최신"},
            {"url":"https://maker.example.org/cart/1190","title":q+" 주문"}]
        out=run(q,Replay(data),intent="product",routes=["google:web"],sites=["maker.example.org"],
                seed_urls=[catalog],searches=1,opens=2)
        self.assertEqual([(x["url"],x["origin"]) for x in out["opens"]],
                         [(catalog,"provided"),(detail,"discovered")])
        self.assertEqual((out["budget"]["searches_used"],out["budget"]["opens_used"]),(1,2))
        self.assertEqual([s["query"] for s in out["searches"]],[q+" site:maker.example.org"])

    def test_only_weak_context_does_not_fill_all_open_slots_with_guides(self):
        q="가온 루프라인 NX-25 중고차"
        guide=self.market_guide
        second="https://posts.example.net/guide/my-car"
        closed="https://sold.example.net/cars/detail/sale22"
        auto="https://third.example.net/car-info/nx25"
        data=dict(searches=[self.row("google","web",q,[
            self.card(guide,"루프라인 NX-25 시세표",1),
            self.card(second,"루프라인 NX-25 매매 방법",2),
            self.card(closed,"루프라인 NX-25 거래완료",3),
            self.card(auto,"루프라인 NX-25 구매 가이드",4)])],opens=self.bodies(guide,second,closed,auto))
        market=run(q,Replay(data),intent="vehicle",searches=1,opens=2)
        self.assertEqual(len(market["opens"]),1)
        self.assertNotIn("selection",market["opens"][0])
        # The same public pages are still eligible under an ordinary search.
        normal=run(q,Replay(data),intent="general",searches=1,opens=2)
        self.assertEqual(len(normal["opens"]),2)
        self.assertTrue(all("selection" not in x for x in normal["opens"]))

    def test_accessory_requested_by_user_is_not_treated_as_irrelevant(self):
        q="다온 QV-55 Pro 이어패드"
        pad="https://accessory.example.net/products/qv55-pad"
        base=self.shop_a
        data=dict(searches=[self.row("google","web",q,[self.card(base,"QV-55 Pro 헤드폰",1,"155,000원"),
                    self.card(pad,"QV-55 Pro 이어패드",2,"18,500원")])],opens=self.bodies(base,pad))
        out=run(q,Replay(data),intent="product",searches=1,opens=1)
        self.assertEqual([r["url"] for r in out["opens"]],[pad])



    def test_model_spacing_and_spelled_edition_still_match_exact_card(self):
        q="가온 RH 1200Z Pro 헤드폰"
        selected="https://model.example.com/products/rh1200z"
        near="https://competing.example.net/products/rh1200z9"
        data=dict(searches=[self.row("google","web",q,[
            self.card(near,"RH-1200Z9 프로 헤드폰",1,"299,000원"),
            self.card(selected,"가온 RH-1200Z 프로 헤드폰",2,"309,000원")])],
            opens=self.bodies(selected,near))
        out=run(q,Replay(data),intent="product",searches=1,opens=2)
        self.assertEqual([(x["url"],x["selection"]) for x in out["opens"]],[(selected,"product-purchase-lead")])



    def test_numbered_edition_and_generation_not_satisfied_by_previous_model(self):
        for query,desired,older in [
            ("별숲 Watch Ultra 2","별숲 Watch 울트라2","별숲 Watch Ultra 1"),
            ("별숲 A6 2세대","별숲 A6 Gen2","별숲 A6 1세대"),
        ]:
            with self.subTest(query=query):
                exact="https://shop.example.org/products/exact2"
                previous="https://other.example.net/products/previous1"
                fixture=dict(searches=[self.row("google","web",query,[
                    self.card(previous,older,1,"280,000원"),self.card(exact,desired,2,"320,000원")
                ])],opens=self.bodies(exact,previous))
                result=run(query,Replay(fixture),intent="product",searches=1,opens=2)
                self.assertEqual([x["url"] for x in result["opens"]],[exact])



    def test_catalog_chain_takes_one_detail_then_diversifies_to_another_provider(self):
        q="다온 QV-55 Pro 헤드폰"
        catalog="https://maker.example.org/shop/"
        detail1="https://maker.example.org/item.php?it_id=1100"
        detail2="https://maker.example.org/item.php?it_id=1150"
        independent="https://store.example.net/products/qv5530"
        data=dict(searches=[self.row("google","web",q,[self.card(independent,q+" 판매가",1,"149,000원")])],
                  opens=self.bodies(catalog,detail1,detail2,independent))
        data["opens"][catalog]["links"]=[{"url":detail1,"title":q+" 상세"}, {"url":detail2,"title":q+" 추가 구성"}]
        out=run(q,Replay(data),intent="product",seed_urls=[catalog],searches=1,opens=3)
        self.assertEqual([x["url"] for x in out["opens"]],[catalog,detail1,independent])
        self.assertEqual(out["budget"]["opens_used"],3)



    def test_vehicle_explicit_engine_decimal_conflicts_outrank_price_and_year_lures(self):
        for q,exact,wrong in [("DN8 2.0 중고차","DN8 2.0 가솔린 개별 매물","DN8 1.6 터보 개별 매물"),
                             ("IG 3.0 중고차","IG 3.0 LPG 개별 매물","IG 2.4 가솔린 개별 매물")]:
            with self.subTest(q=q):
                desired="https://dealer.example.org/cars/detail/r120"
                mismatch="https://other.example.net/cars/detail/r130"
                uncertain="https://wide.example.com/cars/detail/r140"
                rows=[self.card(mismatch,wrong,1,"2022년식 28,000km 800만원"),
                      self.card(uncertain,q.split()[0]+" 매물",2,"2021년식 32,000km 3.0 만원"),
                      self.card(desired,exact,3,"2020년식 38,000km 1,030만원")]
                data=dict(searches=[self.row("google","web",q,rows)],opens=self.bodies(desired,mismatch,uncertain))
                out=run(q,Replay(data),intent="vehicle",searches=1,opens=2)
                self.assertEqual(out["opens"][0]["url"],desired)
                self.assertEqual(out["opens"][0]["selection"],"vehicle-listing-lead")
                self.assertNotIn(mismatch,[r["url"] for r in out["opens"]])
                self.assertTrue(all(r.get("selection") is None for r in out["opens"][1:]))

    def test_storage_units_and_korean_spaced_series_do_not_confuse_previous_model(self):
        for q,exact,wrong in [
            ("아이폰 15 프 128gb","아이폰15 프로 128기가","아이폰 14 프로 128기가"),
            ("태블릿 9 미니 128기가","태블릿9 Mini 128GB","태블릿 8 미니 128GB"),
        ]:
            with self.subTest(q=q):
                good="https://retailer.example.org/products/exact100"
                previous="https://older.example.net/products/old100"
                other_storage="https://bigger.example.com/products/size200"
                rows=[self.card(previous,wrong,1,"599,000원"),
                      self.card(other_storage,exact.replace("128","256"),2,"700,000원"),
                      self.card(good,exact,3,"620,000원")]
                data=dict(searches=[self.row("google","web",q,rows)],opens=self.bodies(good,previous,other_storage))
                out=run(q,Replay(data),intent="product",searches=1,opens=2)
                self.assertEqual([(r["url"],r["selection"]) for r in out["opens"]],[(good,"product-purchase-lead")])

    def test_screen_size_not_satisfied_by_matching_voltage_or_different_capacity(self):
        q="가온 ZN9 10.2인치 128GB"
        good="https://exact.example.org/products/right100"
        mismatch="https://other.example.net/products/size200"
        not_screen="https://mixed.example.com/products/spec300"
        const="가온 ZN9"
        rows=[self.card(mismatch,const+" 12.9인치 128GB",1,"10.2V 379,000원"),
              self.card(not_screen,const+" 10.2V 128GB",2,"248,000원"),
              self.card(good,const+' 10.2" 128기가',3,"298,000원")]
        data=dict(searches=[self.row("google","web",q,rows)],opens=self.bodies(good,mismatch,not_screen))
        out=run(q,Replay(data),intent="product",searches=1,opens=1)
        self.assertEqual([(r["url"],r["selection"]) for r in out["opens"]],[(good,"product-purchase-lead")])

    def test_exact_keyboard_text_with_missing_category_term_beats_key_skin_or_bare_wrong_model(self):
        for q,exact,alternate in [
            ("로지텍 MX keys mini 키보드","MX Keys Mini 무선","MX Keys 일반형 키보드"),
            ("로지텍 K380 키보드","로지텍 K380 본품","로지텍 K380 키스킨"),
        ]:
            with self.subTest(q=q):
                good="https://retail.example.org/products/model399"
                bad="https://other.example.net/products/model200"
                rows=[self.card(bad,alternate,1,"21,000원"),
                      self.card(good,exact,2,"45,000원")]
                data=dict(searches=[self.row("google","web",q,rows)],opens=self.bodies(good,bad))
                out=run(q,Replay(data),intent="product",searches=1,opens=2)
                self.assertEqual([(r["url"],r["selection"]) for r in out["opens"]],[(good,"product-purchase-lead")])



    def test_cli_replay_brief_shows_vehicle_leads_and_unchanged_budget(self):
        import json, subprocess, tempfile
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"replay.json"
            path.write_text(json.dumps(self.vehicle_fixture()),encoding="utf-8")
            script=Path(__file__).resolve().parents[1]/"scripts"/"engine.py"
            result=subprocess.check_output([sys.executable,"-B",str(script),self.car,"--replay",str(path),
                "--intent","vehicle","--searches","3","--opens","2","--brief"],timeout=15)
            out=json.loads(result)
        self.assertEqual([(x["url"],x["selection"]) for x in out["opens"]],
                         [(self.car_b,"vehicle-listing-lead"),(self.car_a,"vehicle-listing-lead")])
        self.assertEqual((out["budget"]["searches_used"],out["budget"]["opens_used"]),(3,2))
