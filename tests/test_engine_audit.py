import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from engine import Live, Replay, brief, parse_document, public_url, run
from engine_audit import prioritize, profile, summarize

A = "https://gall.dcinside.com/mgallery/board/view/?id=board&no=9"
AM = "https://m.dcinside.com/board/board/9"
B = "https://blog.naver.com/author/22"
C = "https://example.org/list/1"
D = "https://example.org/given/2"


def sample():
    raw = {"searches": [{"provider":"google","scope":"web","status":"applied","query":"검색 개선",
                         "results":[dict(url=url,title="검색 개선 사례",rank=i) for i,url in enumerate([A,B,C],1)]}],
           "opens": {A:dict(url=AM,status="body-read",body="검색 개선 방법을 직접 적용해서 성공했다."),
                     B:dict(status="blocked"),
                     D:dict(url=D,status="body-read",body="제공된 글을 직접 열어봤다.")}}
    return run("검색 개선", Replay(raw), searches=1, opens=3, seed_urls=[D])


class CheckAudit(unittest.TestCase):
    def test_provided_and_discovered_have_different_credit(self):
        report=sample()
        out=summarize(report,{"targets":[A,B,C,D],"direct":[AM,D]},len)
        self.assertEqual(out["unique_confirmed"],1)
        self.assertEqual(out["provided_confirmed"],1)
        self.assertEqual([r["stage"] for r in out["targets"]],[
            "confirmed","read-failed","not-opened","provided-read-only"])
        self.assertEqual(out["targets"][0]["first_path"],[1,1])
        self.assertEqual(out["context_tokens"],out["tokens_per_hit"])
        self.assertNotIn("ranked",brief(report))
        self.assertEqual(brief(report)["remaining"][0]["url"],C)
        with self.assertRaises(ValueError):
            summarize(report,{"direct":[B]})

    def test_learning_has_no_queries_or_hosts_and_cannot_enable_paid_routes(self):
        stats=profile([summarize(sample(),{"direct":[A]})])
        self.assertNotIn("검색",json.dumps(stats,ensure_ascii=False))
        self.assertNotIn("dcinside",json.dumps(stats))
        stats["intents"]["general"].update({"tavily:web":{"confirmed":100,"read":100},
                                            "naver:cafe":{"confirmed":3,"read":3}})
        allowed = ("google:web","naver:blog","naver:cafe")
        self.assertEqual(prioritize(allowed,"general",stats), ("google:web","naver:cafe","naver:blog"))
        self.assertEqual(prioritize(allowed,"other",stats),allowed)

    def test_referral_can_only_travel_by_stdin(self):
        url="https://cafe.naver.com/sample/345"
        live=Live()
        live.referrals[url]=url+"?art=unique-referral"
        response='ADAPTIVE_JSON:'+json.dumps({"status":"body-read","url":url,"body":"abc\u2028def"},ensure_ascii=False)
        with patch("engine.subprocess.run",return_value=subprocess.CompletedProcess([],0,response,"")) as proc:
            result=live.open(url,10)
        self.assertEqual(result["body"],"abc\u2028def")
        self.assertNotIn("unique-referral",str(proc.call_args.args))
        self.assertIn("unique-referral",proc.call_args.kwargs["input"])
        self.assertNotIn("TAVILY_API_KEY",proc.call_args.kwargs["env"])
        self.assertEqual(public_url(live.referrals[url]),url)

    def test_verified_numeric_cafe_and_slug_binding(self):
        url="https://cafe.naver.com/slug/998"
        frame="https://cafe.naver.com/ca-fe/cafes/4312/articles/998"
        doc=dict(url=url,frame_url=frame,body="body",status="body-read")
        self.assertEqual(parse_document(doc,url)["status"],"frame-identity-unverified")
        doc["cafe_id"]="4312"
        self.assertEqual(parse_document(doc,url)["status"],"body-read")
        doc["frame_url"]=frame.replace("998","996")
        self.assertEqual(parse_document(doc,url)["status"],"frame-identity-unverified")


class CatalogAudit(unittest.TestCase):
    CATALOG="https://example.org/shop/"
    DETAIL="https://example.org/shop/item.php?it_id=1745209893"
    OTHER="https://example.org/shop/item.php?it_id=1745209894"
    ALIAS=DETAIL+"&utm_source=sample"
    Q="교토 버스투어"
    NAME="여행 한 그릇"

    def source_report(self,provided=False):
        raw=dict(searches=[
            dict(provider="google",scope="web",query=self.Q,status="empty"),
            dict(provider="google",scope="web",query=self.NAME+" 공식몰",status="applied",results=[
                dict(url=self.CATALOG,title=self.NAME,rank=1)])],
            opens={self.CATALOG:dict(url=self.CATALOG,status="body-read",body="예약 상품 목록",links=[
                dict(title="교토 4곳",url=self.DETAIL)]),
                self.DETAIL:dict(url=self.DETAIL,status="body-read",body="교토 4곳 상품의 당일 원문 안내")})
        return run(self.Q,Replay(raw),operators=[self.NAME],intent="booking",searches=2,opens=2,
                   seed_urls=[self.DETAIL] if provided else ())

    def test_followed_catalog_detail_is_confirmed_and_does_not_enter_search_counters(self):
        report=self.source_report()
        # Another listing of the same product must not create another witness.
        report["catalog_links"][0]["results"].append(dict(rank=2,url=self.ALIAS))
        out=summarize(report,dict(targets=[self.DETAIL,self.ALIAS,self.CATALOG],direct=[self.DETAIL,self.ALIAS]))
        self.assertEqual(out["unique_confirmed"],1)
        self.assertEqual(out["provided_confirmed"],0)
        self.assertEqual(out["by_route"]["google:web"]["attempts"],2)
        self.assertEqual(out["by_route"]["google:web"]["new"],1)
        self.assertEqual(out["by_route"]["google:web"]["confirmed"],0)
        self.assertEqual(out["catalog"],dict(new=1,also_in_search=0,read=1,confirmed=1))
        self.assertEqual(out["by_site"]["example.org"]["unique"],2)
        detail,catalog=out["targets"]
        self.assertEqual(detail["stage"],"confirmed")
        self.assertIsNone(detail["first_path"])
        self.assertEqual(detail["first_catalog_path"],dict(parent_open=1,parent_url=self.CATALOG,rank=1))
        self.assertEqual(catalog["first_path"],[2,1])
        aggregate=json.dumps(profile([out]),ensure_ascii=False)
        for private in ("example.org","it_id","parent_url",self.Q,self.NAME):
            self.assertNotIn(private,aggregate)

    def test_supplied_detail_is_not_a_discovery_even_if_catalog_later_links_it(self):
        report=self.source_report(provided=True)
        out=summarize(report,dict(targets=[self.DETAIL],direct=[self.DETAIL]))
        self.assertEqual((out["unique_confirmed"],out["provided_confirmed"]),(0,1))
        self.assertEqual(out["targets"][0]["stage"],"provided-read-only")
        self.assertEqual(out["targets"][0]["first_catalog_path"]["parent_open"],2)
        self.assertEqual(out["catalog"],dict(new=1,also_in_search=0,read=0,confirmed=0))

    def test_search_and_catalog_history_coexist_without_double_credit(self):
        report=self.source_report()
        report["searches"][1]["results"].append(dict(rank=2,url=self.ALIAS))
        out=summarize(report,dict(targets=[self.DETAIL],direct=[self.DETAIL]))
        self.assertEqual(out["unique_confirmed"],1)
        self.assertEqual(out["catalog"],dict(new=0,also_in_search=1,read=0,confirmed=0))
        self.assertEqual(out["by_route"]["google:web"]["confirmed"],1)
        self.assertEqual(out["targets"][0]["first_path"],[2,2])
        self.assertEqual(out["targets"][0]["first_catalog_path"]["parent_url"],self.CATALOG)
        self.assertEqual(out["by_site"]["example.org"]["unique"],2)

    def test_parent_must_be_read_and_non_applied_catalog_and_external_links_are_not_credited(self):
        for reason in ("unread parent","blocked catalog","off-origin child"):
            with self.subTest(reason=reason):
                report=self.source_report()
                child=self.DETAIL
                if reason=="unread parent":
                    report["opens"][0]["status"]="blocked"
                if reason=="blocked catalog":
                    report["catalog_links"][0]["status"]="blocked"
                if reason=="off-origin child":
                    child=self.DETAIL.replace("example.org","elsewhere.example.org")
                    report["opens"][1]["url"]=child
                    report["catalog_links"][0]["results"][0]["url"]=child
                out=summarize(report,dict(targets=[child],direct=[child]))
                self.assertEqual(out["targets"][0]["stage"],"absent-from-observed-results")
                self.assertEqual(out["unique_confirmed"],0)
                self.assertIsNone(out["targets"][0]["first_catalog_path"])

    def test_catalog_status_distinguishes_not_opened_read_failed_and_copied(self):
        for status, stage in [(None,"not-opened"),("blocked","read-failed"),("body-read","possible-copy")]:
            with self.subTest(status=status):
                report=self.source_report()
                direct=[self.CATALOG]
                if status is None:
                    report["opens"].pop()
                elif status=="blocked":
                    report["opens"][1]["status"]=status
                else:
                    report["opens"][1]["near_duplicate_of"]=self.CATALOG
                    direct.append(self.DETAIL)
                out=summarize(report,dict(targets=[self.DETAIL],direct=direct))
                self.assertEqual(out["targets"][0]["stage"],stage)
                self.assertEqual(out["catalog"]["confirmed"],0)

    def test_profile_rejects_nonaggregate_fields(self):
        for change in ({"intent":"https://example.org/"},
                       {"by_route":{"google:web":{"read":"https://example.org/"}}}):
            out=summarize(self.source_report(),{"direct":[self.DETAIL]})
            out.update(change)
            with self.assertRaises(ValueError):
                profile([out])



    def test_cli_produces_catalog_receipt_from_synthetic_run_without_leaking_it_in_profile(self):
        import tempfile
        tool=Path(__file__).resolve().parents[1]/"scripts"/"engine_audit.py"
        with tempfile.TemporaryDirectory() as temp:
            run_path,review_path,audit_path=(Path(temp)/f"{name}.json" for name in ("run","review","audit"))
            run_path.write_text(json.dumps(self.source_report()),encoding="utf-8")
            review_path.write_text(json.dumps(dict(targets=[self.DETAIL],direct=[self.DETAIL])),encoding="utf-8")
            data=subprocess.check_output([sys.executable,"-B",str(tool),str(run_path),str(review_path)],timeout=15)
            out=json.loads(data)
            self.assertEqual(out["targets"][0]["stage"],"confirmed")
            self.assertEqual(out["catalog"]["confirmed"],1)
            audit_path.write_bytes(data)
            aggregate=subprocess.check_output([sys.executable,"-B",str(tool),"--profile",str(audit_path)],timeout=15)
            self.assertNotIn(b"example.org",aggregate)
            self.assertNotIn(b"catalog",aggregate)
