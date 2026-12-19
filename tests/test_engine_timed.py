"""Only synthetic transport and temporary files; no live comparisons."""
from __future__ import annotations

from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
sys.path.insert(0,str(ROOT/"benchmarks"/"engine"))
import engine
import publish
import timed

ITEM="https://blog.naver.com/example/21"
ITEM2="https://example.org/entry/22"
QUERY="헤드폰 소음 후기"
CASE=dict(id="synthetic-a",question="Which public experience explains a noise?",query=QUERY,
          terms=["헤드폰","소음"],subject=["헤드폰"],pivots=[],channel="blog")


def raw_list(*urls):
    return dict(status="applied",results=[dict(rank=i,url=u,title="공개 일반 사례",snippet="합성 문구")
                for i,u in enumerate(urls,1)])


def raw_open(url,status="body-read"):
    return dict(url=url,status=status,body="제가 수리했어요. 소음이 사라졌어요.")


class Clock:
    def __init__(self):
        self.t=0.0
    def now(self):
        return self.t
    def elapse(self,seconds):
        self.t+=seconds


class FakeLive:
    def __init__(self,clock=None):
        self.clock=clock or Clock()
        self.referrals={}
        self.failure=None
        self.closed=0
        self.calls=[]
        self.responses=[]
    def add(self,delay,data):
        self.responses.append((delay,data))
    def _call(self,*args):
        self.calls.append(args)
        delay,raw=self.responses.pop(0)
        self.clock.elapse(delay)
        if raw["status"]=="timeout":
            self.failure="timeout"
        if raw["status"]=="user-control":
            self.failure="user-control"
        return raw
    def search(self,provider,scope,query,limit,timeout):
        return self._call("search",provider,query,limit,timeout)
    def open(self,url,timeout):
        return self._call("open",url,timeout)
    def close(self):
        self.closed+=1
        return {"status":"not-used"}


def arm_for(live,*,quota=None,tavily=timed.tavily_subprocess):
    packets=timed.BlindPackets(engine)
    arm=timed.TimedArm(engine,live,packets,quota or timed.IncludedCredits(),set(),set(),
                      clock=live.clock.now,tavily=tavily)
    return arm,packets


class Deadlines(unittest.TestCase):
    def test_passes_exact_remaining_budget_discards_late_evidence_and_never_requests_more(self):
        live=FakeLive()
        live.add(12,raw_list(ITEM))
        live.add(9,raw_open(ITEM))
        arm,packets=arm_for(live)
        self.assertEqual(arm.search("google","web",QUERY,10,25)["status"],"applied")
        self.assertEqual(arm.open(ITEM,25),{"status":"timeout"})
        self.assertEqual([call[-1] for call in live.calls],[20,8])
        self.assertEqual(arm.reads[0]["elapsed_s"],9)
        self.assertEqual(arm.report()["elapsed_s"],21)
        self.assertFalse(packets.bodies)
        self.assertNotIn("packet",arm.reads[0])
        self.assertEqual(arm.search("naver","blog",QUERY)["status"],"timeout")
        self.assertEqual(arm.open(ITEM2)["status"],"timeout")
        self.assertEqual(len(live.calls),2)

    def test_exact_exhaustion_suppresses_cards_and_unreliable_retransmission(self):
        live=FakeLive()
        live.add(20,raw_list(ITEM))
        arm,_=arm_for(live)
        rec=arm.search("google","web",QUERY,10,25)
        self.assertEqual((rec["status"],rec["results"]),("timeout",[]))
        self.assertEqual(arm.search("google","web",QUERY)["status"],"timeout")
        self.assertEqual(len(live.calls),1)
        self.assertEqual(dict(arm.physical),{"google":1})

    def test_two_searches_two_opens_and_ten_list_cards_are_hard_limits(self):
        live=FakeLive()
        live.add(1,raw_list(*(f"https://example.org/item/{i}" for i in range(15))))
        live.add(1,raw_list(ITEM))
        live.add(1,raw_open(ITEM))
        live.add(1,raw_open(ITEM2))
        arm,packets=arm_for(live)
        self.assertEqual(len(arm.search("google","web",QUERY)["results"]),10)
        self.assertEqual(arm.search("google","web",QUERY)["status"],"not-retried")
        self.assertEqual(arm.search("naver","blog",QUERY)["status"],"applied")
        self.assertEqual(arm.search("google","web",QUERY+" 추가")["status"],"search-budget")
        arm.open(ITEM)
        arm.open(ITEM2)
        self.assertEqual(arm.open("https://example.org/1")["status"],"open-budget")
        self.assertEqual(len(live.calls),4)
        self.assertEqual(len(packets.bodies),2)

    def test_native_browser_subprocess_gets_actual_20_second_cap_without_executing(self):
        live=engine.Live(images=0,comment_pages=0)
        arm=timed.TimedArm(engine,live,timed.BlindPackets(engine),timed.IncludedCredits(),set(),set())
        with patch("engine.subprocess.run",side_effect=subprocess.TimeoutExpired("fake",20)) as launch:
            out=arm.search("google","web",QUERY,timeout=100)
        launch.assert_called_once()
        self.assertEqual(launch.call_args.kwargs["timeout"],20)
        self.assertEqual(out["status"],"timeout")

    def test_tavily_default_off_preverified_quota_and_subprocess_deadline(self):
        live=FakeLive()
        with patch.dict(os.environ,{"TAVILY_API_KEY":"synthetic-test"},clear=False):
            def must_not_call(*args):
                raise AssertionError("no included quota")
            no,_=arm_for(live,tavily=must_not_call)
            self.assertEqual(no.search("tavily","web",QUERY)["status"],"tavily-included-unverified")
            self.assertFalse(no.physical)
            quota=timed.IncludedCredits(1)
            arm,_=arm_for(live,quota=quota)
            with patch("timed.subprocess.run",side_effect=subprocess.TimeoutExpired("fake",20)) as spawn:
                rec=arm.search("tavily","web",QUERY,timeout=50)
            spawn.assert_called_once()
            self.assertEqual(spawn.call_args.kwargs["timeout"],20)
            self.assertEqual(rec["status"],"timeout")
            self.assertEqual(quota.remaining,0)
            self.assertEqual(arm.search("tavily","web",QUERY+" 추가")["status"],"timeout")

    def test_unreported_tavily_cost_does_not_refund_and_control_handoff_never_closes(self):
        with patch.dict(os.environ,{"TAVILY_API_KEY":"synthetic-test"},clear=False):
            live=FakeLive()
            quota=timed.IncludedCredits(2)
            arm,_=arm_for(live,quota=quota,tavily=lambda q,left:raw_list(ITEM))
            arm.search("tavily","web",QUERY)
            self.assertEqual(arm.stop,"tavily-usage-unverified")
            self.assertEqual(quota.remaining,0)
            self.assertEqual(arm.search("tavily","web",QUERY+" 다른")["status"],arm.stop)
        live=FakeLive()
        live.add(1,{"status":"user-control","results":[{"url":ITEM}]})
        arm,packets=arm_for(live)
        arm.search("google","web",QUERY)
        arm.end_arm()
        self.assertEqual(arm.cleanup,"user-control")
        self.assertEqual(live.closed,0)
        self.assertFalse(packets.bodies)


class IsolationAndCompatibility(unittest.TestCase):
    def test_real_arm_interface_uses_fresh_session_per_arm_and_does_not_propagate_timeout(self):
        previous=SimpleNamespace(plan_followup=lambda _:{"use_broad_google":False},
            analyze=lambda _:{"read_order":[{"url":ITEM}]})
        created=[]
        def make(**kwargs):
            self.assertEqual(kwargs,{"images":0,"comment_pages":0})
            self.assertTrue(not created or created[-1].closed==1)
            live=FakeLive()
            if not created:
                live.add(0,{"status":"timeout"})
            else:
                live.add(1,raw_list(ITEM))
                live.add(1,raw_list(ITEM))
                live.add(1,raw_open(ITEM))
            created.append(live)
            return live
        fixed=("google","naver","previous")
        with patch.object(timed.random.Random,"shuffle",lambda _,x:None), \
             patch.object(timed,"METHODS",fixed), patch("engine.Live",side_effect=make):
            rec=timed.capture(CASE,engine,previous,timed.IncludedCredits(),set(),set())
        self.assertEqual(len(created),3)
        self.assertTrue(all(x.closed==1 for x in created))
        self.assertEqual(rec["arms"]["google"]["stop"],"timeout")
        self.assertEqual([x["status"] for x in rec["arms"]["naver"]["searches"]],["applied","applied"])
        self.assertEqual(rec["arms"]["previous"]["opens"][0]["status"],"body-read")
        self.assertEqual(rec["physical_calls"]["open"],2)
        self.assertEqual(len(rec["bodies"]),1)  # same witness label, both visits occurred

    def test_transfer_of_control_preserves_partial_case_and_stops_remaining_methods(self):
        def new_live(**_):
            live=FakeLive()
            live.add(1,{"status":"user-control"})
            return live
        prev=SimpleNamespace(plan_followup=lambda _:{"use_broad_google":False},
            analyze=lambda _:{"read_order":[]})
        with patch.object(timed,"METHODS",("google","naver")), \
             patch.object(timed.random.Random,"shuffle",lambda _,x:None), \
             patch("engine.Live",side_effect=new_live) as factory:
            rec=timed.capture(CASE,engine,prev,timed.IncludedCredits(),set(),set())
        self.assertEqual(factory.call_count,1)
        self.assertEqual(rec["hard_stop"],"user-control")
        self.assertEqual(rec["arms"]["google"]["searches"][0]["status"],"user-control")

    def test_blocked_article_cannot_be_retried_by_next_arm(self):
        denied=set()
        first=FakeLive()
        first.add(1,{"status":"blocked"})
        quota=timed.IncludedCredits()
        packets=timed.BlindPackets(engine)
        a=timed.TimedArm(engine,first,packets,quota,set(),denied,clock=first.clock.now)
        self.assertEqual(a.open(ITEM)["status"],"blocked")
        b_live=FakeLive()
        b=timed.TimedArm(engine,b_live,packets,quota,set(),denied,clock=b_live.clock.now)
        self.assertEqual(b.open(ITEM+"?utm_source=alternate")["status"],"blocked")
        self.assertFalse(b_live.calls)

    def test_active_and_frozen_hashes_refuse_resume_and_foreign_folder_minimal_access(self):
        with TemporaryDirectory(prefix="adaptive-timed-fixture-") as temp:
            root=Path(temp)
            sources={}
            for name in ("run.py","timed.py","score.py","publish.py","protocol.md","engine.py"):
                sources[name]=root/name
                sources[name].write_bytes(f"synthetic {name}\n".encode())
            output=root/"fresh"
            kwargs=dict(sources=sources,baseline=lambda:b"synthetic comparator\n")
            frozen=timed.frozen_snapshot(output,"input-fingerprint",0,**kwargs)
            manifest=timed.reference.load(output/"manifest.json")
            self.assertTrue(set(sources)|{"previous.py"}==set(manifest["files"]))
            self.assertEqual(manifest["files"]["timed.py"],timed.reference.digest(sources["timed.py"].read_bytes()))
            self.assertEqual(timed.frozen_snapshot(output,"input-fingerprint",0,**kwargs),frozen)
            old=sources["timed.py"].read_bytes()
            sources["timed.py"].write_bytes(b"different active implementation")
            with self.assertRaisesRegex(timed.TimedStateError,"active timed"):
                timed.frozen_snapshot(output,"input-fingerprint",0,**kwargs)
            sources["timed.py"].write_bytes(old)
            (frozen/"run.py").write_bytes(b"different frozen")
            with self.assertRaisesRegex(timed.TimedStateError,"frozen runtime"):
                timed.frozen_snapshot(output,"input-fingerprint",0,**kwargs)
            existing=root/"unowned"
            existing.mkdir()
            with self.assertRaisesRegex(timed.TimedStateError,"not created"):
                timed.frozen_snapshot(existing,"input-fingerprint",0,**kwargs)

    def test_synthetic_seal_publish_conversion_and_score_check_need_no_network(self):
        from score import evaluate
        with TemporaryDirectory(prefix="adaptive-timed-seal-") as temp:
            d=Path(temp)
            alias={}
            packet_ids=[]
            traces={}
            for i,name in enumerate(timed.METHODS,1):
                packet=f"synthetic-witness-{i}"
                packet_ids.append(packet)
                trace=dict(searches=[dict(provider="google",scope="web",query=QUERY,elapsed_s=0.25,
                                         status="applied",credits=None,results=raw_list(ITEM)["results"])],
                           opens=[dict(url=ITEM,status="body-read",packet=packet,elapsed_s=0.30)],
                           elapsed_s=0.55,context_chars=15,stop="open-budget")
                traces[name]=trace
                alias[packet]="제가 수리했어요. 소음이 사라졌어요."
            rec=dict(case=CASE,arms=traces,blocked=[],physical_calls={"google":5,"open":5},
                     credits=0,bodies=[{"id":k,"body":v} for k,v in alias.items()])
            timed.reference.save(d/"manifest.json",dict(started_utc="synthetic",files={"timed.py":"test"},
                                                         protocol="synthetic",cases="synthetic"))
            with redirect_stdout(io.StringIO()):
                timed.reference.seal(d,[rec])
            seal=timed.reference.load(d/"seal.json")
            for name in seal["packets"]:
                batch=timed.reference.load(d/"blind"/name)
                timed.reference.save(d/"labels"/name,[
                    dict(id=p["id"],label="direct",code="experience",action="제가 수리했어요",outcome="소음이 사라졌어요")
                    for p in batch])
            encoding=SimpleNamespace(encode_ordinary=lambda body:list(body))
            tokenizer=SimpleNamespace(get_encoding=lambda _:encoding)
            with patch.dict(sys.modules,{"tiktoken":tokenizer}):
                rows,summary,info=publish.convert(d)
            self.assertEqual(summary,evaluate(rows))
            self.assertEqual(info["unique_packets"],len(packet_ids))
            a=d/"synthetic-records.json"
            b=d/"synthetic-summary.json"
            a.write_text(json.dumps(rows),encoding="utf-8")
            b.write_text(json.dumps(summary),encoding="utf-8")
            result=subprocess.run([sys.executable,"-B",str(ROOT/"benchmarks"/"engine"/"score.py"),
                                   str(a),"--check",str(b)],capture_output=True,timeout=15)
            self.assertEqual(result.returncode,0,result.stderr.decode(errors="replace"))



    def test_provider_block_never_retries_and_preserves_separate_method_availability(self):
        restricted=set()
        live=FakeLive()
        live.add(1,{"status":"provider-error","http_status":429})
        first=timed.TimedArm(engine,live,timed.BlindPackets(engine),timed.IncludedCredits(),restricted,set(),
                            clock=live.clock.now)
        self.assertEqual(first.search("google","web",QUERY)["http_status"],429)
        self.assertEqual(first.stop,"blocked")
        self.assertEqual(restricted,{"google"})
        self.assertEqual(first.search("google","web",QUERY+" 다시")["status"],"blocked")
        self.assertEqual(len(live.calls),1)
        other=FakeLive()
        other.add(1,raw_list(ITEM))
        next_arm=timed.TimedArm(engine,other,timed.BlindPackets(engine),timed.IncludedCredits(),restricted,set(),
                               clock=other.clock.now)
        self.assertEqual(next_arm.search("naver","blog",QUERY)["status"],"applied")
        self.assertEqual(other.calls[0][-1],20)

    def test_cli_refuses_uncertain_previous_physical_request_before_capture(self):
        with TemporaryDirectory(prefix="adaptive-timed-inflight-") as temp:
            root=Path(temp)
            dst=root/"new-timed"
            frozen=dst/"frozen"
            frozen.mkdir(parents=True)
            (dst/"private").mkdir()
            (dst/"private"/"001.inflight").write_text("uncertain synthetic attempt",encoding="utf-8")
            c=root/"casefile.json"
            c.write_text(json.dumps([CASE]),encoding="utf-8")
            digest=timed.reference.digest(c.read_bytes())
            fake_api=SimpleNamespace(__file__=frozen/"engine.py",scrub=lambda q:q)
            fake_previous=SimpleNamespace(__file__=frozen/"previous.py",
                plan_followup=lambda q:{"use_broad_google":False})
            with patch.object(timed.sys,"path",list(sys.path)), \
                 patch.object(timed,"frozen_snapshot",return_value=frozen), \
                 patch.object(timed.importlib,"import_module",side_effect=[fake_api,fake_previous]), \
                 patch.object(timed,"capture") as capture, patch.object(sys,"stderr",io.StringIO()) as err:
                with self.assertRaises(SystemExit) as stopped:
                    timed.cli([str(c),str(dst),"--sha256",digest])
                self.assertEqual(stopped.exception.code,2)
                self.assertIn("refusing automatic retry",err.getvalue())
                capture.assert_not_called()



    def test_tavily_credit_counter_resets_case_limit_but_never_increases_verified_total(self):
        quota=timed.IncludedCredits(5)
        self.assertTrue(quota.reserve())
        self.assertTrue(quota.reserve())
        self.assertFalse(quota.reserve())
        self.assertEqual(quota.remaining,3)
        quota.begin_case()
        self.assertTrue(quota.reserve())
        self.assertTrue(quota.reserve())
        self.assertFalse(quota.reserve())
        quota.begin_case()
        self.assertTrue(quota.reserve())
        self.assertFalse(quota.reserve())

    def test_frozen_tavily_child_imports_frozen_utf8_stub_without_any_network(self):
        import shutil
        with TemporaryDirectory(prefix="adaptive-timed-worker-") as temp:
            frozen=Path(temp)/"frozen"
            frozen.mkdir()
            source=Path(timed.__file__).resolve()
            worker=frozen/"timed.py"
            shutil.copyfile(source,worker)
            shutil.copyfile(source.with_name("run.py"),frozen/"run.py")
            (frozen/"tavily_search.py").write_text(
                "import os, sys\n"
                "def search(query, **kwargs):\n"
                "    assert os.environ['TAVILY_API_KEY']=='local-only-marker'\n"
                "    assert 'local-only-marker' not in str(sys.argv)\n"
                "    assert kwargs['depth']=='basic' and kwargs['limit']==10\n"
                "    return dict(status='applied',results=[dict(rank=1,url='https://example.org/a',title=query)],usage={'credits':1})\n",
                encoding="utf-8")
            with patch.dict(os.environ,{"TAVILY_API_KEY":"local-only-marker"},clear=False):
                reply=timed.tavily_subprocess("한글 확인",5,worker)
            self.assertEqual(reply["results"][0]["title"],"한글 확인")
            self.assertEqual(reply["usage"]["credits"],1)
            self.assertNotIn("local-only-marker",json.dumps(reply))

    def test_explicit_settlement_keeps_partial_witness_and_cost_then_runs_only_next_question(self):
        with TemporaryDirectory(prefix="adaptive-timed-settle-") as temp:
            root=Path(temp)
            folder=root/"owned"
            frozen=folder/"frozen"
            frozen.mkdir(parents=True)
            (folder/timed.ORIGIN).write_bytes(timed.MARKER)
            timed.reference.save(folder/"manifest.json",{"synthetic":True})
            previous_case=folder/"private"/"001.json"
            next_case={**CASE,"id":"synthetic-b"}
            partial=dict(case=CASE,arms={"google":dict(searches=[],opens=[],elapsed_s=1.0,stop="user-control")},
                         physical_calls={"google":1},credits=1,blocked=[],blocked_articles=[],
                         bodies=[],hard_stop="user-control",tavily_remaining=2)
            timed.reference.save(previous_case,partial)
            before=previous_case.read_bytes()
            cases=root/"cases.json"
            cases.write_text(json.dumps([CASE,next_case]),encoding="utf-8")
            digest=timed.reference.digest(cases.read_bytes())
            api=SimpleNamespace(__file__=frozen/"engine.py",scrub=lambda q:q)
            prev=SimpleNamespace(__file__=frozen/"previous.py",
                                 plan_followup=lambda _:{"use_broad_google":False})
            traces={name:dict(searches=[],opens=[],elapsed_s=0.0,context_chars=0,stop="no-test-data")
                    for name in timed.METHODS}
            complete=dict(case=next_case,arms=traces,blocked=[],blocked_articles=[],hard_stop=None,
                          bodies=[],physical_calls={},credits=0,tavily_remaining=2)
            args=[str(cases),str(folder),"--sha256",digest,"--tavily-included","3"]
            with patch.object(timed.sys,"path",list(sys.path)), \
                 patch.object(timed,"frozen_snapshot",return_value=frozen), \
                 patch.object(timed.importlib,"import_module",side_effect=[api,prev]), \
                 patch.object(timed,"capture") as capture,patch.object(sys,"stderr",io.StringIO()) as err:
                with self.assertRaises(SystemExit):
                    timed.cli(args)
                self.assertIn("explicit settlement required",err.getvalue())
                capture.assert_not_called()
            with patch.object(timed.sys,"path",list(sys.path)), \
                 patch.object(timed,"frozen_snapshot",return_value=frozen), \
                 patch.object(timed.importlib,"import_module",side_effect=[api,prev]), \
                 patch.object(timed,"capture",return_value=complete) as capture,redirect_stdout(io.StringIO()):
                timed.cli(args+["--settle-user-control","1"])
                capture.assert_called_once()
                self.assertEqual(capture.call_args.args[0],next_case)
            self.assertEqual(previous_case.read_bytes(),before)
            self.assertTrue(previous_case.with_suffix(".settled.json").exists())
            saved=timed.reference.load(folder/"selection.json")[0]
            self.assertEqual(saved["credits"],1)
            self.assertEqual(saved["physical_calls"],{"google":1})
            self.assertEqual(saved["arms"]["google"],partial["arms"]["google"])
            self.assertEqual(saved["arms"]["engine"]["stop"],"not-run-after-user-control")
            self.assertEqual(saved["arms"]["engine"]["context_chars"],0)
            self.assertEqual(saved["arms"]["engine"]["searches"],[])
