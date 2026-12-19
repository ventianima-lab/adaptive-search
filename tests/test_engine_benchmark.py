"""Regression checks for prospective observations, isolation and paired scores."""
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "benchmarks" / "engine"))

import engine
import publish
import run as capture
import score
import search_run


class Portal:
    def __init__(self):
        self.refs_seen = []
        self.blocked = set()
        self.referrals = {}

    def search(self, provider, scope, query, limit, timeout):
        docs = ["https://blog.naver.com/example/123", "https://blog.naver.com/example/456"]
        if scope=="blog":
            self.referrals[docs[0]] = docs[0]+"?art=local-test-marker"
        return dict(status="applied", results=[
            dict(rank=i, url=url, title="쿠션 세탁 후기", snippet="쿠션을 직접 세탁했더니 색이 바랐다.")
            for i,url in enumerate(docs,1)])

    def open(self, url, timeout):
        observed = self.referrals.get(url,url)
        self.refs_seen.append(observed)
        return dict(status="body-read",url=observed,body="쿠션을 직접 세탁했다. 색이 바랐다.")


class Observations(unittest.TestCase):
    def test_shared_results_isolated_navigation_and_anonymous_votes(self):
        portal = Portal()
        sess = capture.Session(engine,portal,set())
        question={"id":"p1","query":"쿠션 세탁","pivots":["색"],"channel":"blog","subject":["쿠션"],"terms":["세탁"]}
        observations={k:capture.run_arm(k,question,capture.Arm(sess),search_run) for k in capture.ENGINES}
        for obs in observations.values():
            self.assertEqual((len(obs["searches"]),len(obs["opens"])),(2,2))
        self.assertNotIn("local-test-marker",json.dumps(observations))
        self.assertEqual(sess.routes["google"],2)
        self.assertEqual(len(sess.bodies),2)
        a,b=capture.Arm(sess), capture.Arm(sess)
        article=a.search("naver","blog","쿠션")["results"][0]["url"]
        a.open(article)
        b.open(article)
        self.assertEqual(len(sess.bodies),2)
        self.assertIn(article,portal.refs_seen)
        self.assertIn(article+"?art=local-test-marker",portal.refs_seen)
        self.assertEqual(a.reads[0]["packet"],b.reads[0]["packet"])

    def test_positive_witness_is_required(self):
        rows=[dict(id="1",body="쿠션을 빨았더니 색이 바랐다.")]
        v=dict(id="1",label="direct",code="experience",action="쿠션을 빨았더니",outcome="색이 바랐다.")
        publish.validate(rows,[v])
        with self.assertRaises(ValueError):
            publish.validate(rows,[{**v,"outcome":"다른 문장"}])
        with self.assertRaises(ValueError):
            publish.validate(rows,[v,v])

    def test_caps_and_failed_open(self):
        search={"elapsed_s":2.1,"status":"applied","docs":{"a":1,"b":2,"c":3}}
        item={"status":"body-read","elapsed_s":10,"label":"direct","tokens":2100}
        trace={"searches":[search],"opens":[dict(item,doc="a"),dict(item,doc="b")]}
        self.assertEqual(len(score.tally(trace)[0]),2)
        self.assertEqual(score.tally(trace,20)[0],{"a"})
        self.assertEqual(score.tally(trace,40,4096)[0],{"a"})
        trace["opens"][1].update(status="blocked",label="unread")
        self.assertEqual(score.missed(trace,set("abcd")),{"hit":1,"access":1,"not-selected":1,"outside-lists":1})
        trace["opens"][1].update(label="direct")
        with self.assertRaises(ValueError):
            score.tally(trace)

    def test_paired_sign(self):
        perfect = score.compare([2,2,2,2,2,2],[0,0,0,0,0,0])
        self.assertEqual(perfect["sign_p"],.03125)
        self.assertEqual(score.compare([0],[0])["sign_p"],1.0)
        self.assertEqual(score.compare([1,0,1],[1,1,0])["tie"],1)


    def test_frozen_sources_import_and_offer_help_without_running_a_trial(self):
        from unittest.mock import patch
        from tempfile import TemporaryDirectory
        import shutil
        import subprocess
        self.assertTrue({"engine_routes.py","engine_korea.mjs"}<=set(capture.DEPENDENCIES))
        with TemporaryDirectory(prefix="adaptive-frozen-source-") as folder:
            root=Path(folder)
            checkout=root/"checkout"
            (checkout/"scripts").mkdir(parents=True)
            for name in capture.DEPENDENCIES:
                shutil.copyfile(ROOT/"scripts"/name,checkout/"scripts"/name)
            casefile,protocol=root/"synthetic-cases.json",root/"synthetic-protocol.md"
            casefile.write_text("[]\n",encoding="utf-8")
            protocol.write_bytes(b"# private-independent synthetic text\n")
            with patch.object(capture,"ROOT",checkout),patch.object(capture,"PROTOCOL",protocol), \
                 patch.object(capture.subprocess,"check_output",return_value=b"# synthetic previous only\n") as previous:
                snapshot=capture.freeze(root/"snapshot",casefile)
                previous.assert_called_once()
            manifest=json.loads((snapshot.parent/"manifest.json").read_text(encoding="utf-8"))
            self.assertTrue({"engine_routes.py","engine_korea.mjs"}<=manifest["files"].keys())
            self.assertEqual(capture.digest((checkout/"scripts"/"engine_routes.py").read_bytes()),
                             manifest["files"]["engine_routes.py"])
            self.assertEqual(capture.digest((checkout/"scripts"/"engine_korea.mjs").read_bytes()),
                             manifest["files"]["engine_korea.mjs"])
            helptext=subprocess.check_output([sys.executable,"-E","-B",str(snapshot/"engine.py"),"--help"],
                                              cwd=snapshot,timeout=15)
            self.assertIn(b"--route",helptext)
            self.assertIn(b"shopping:danawa",helptext)
            if node:=shutil.which("node"):
                js="await import('./engine_portals.mjs'); await import('./engine_korea.mjs');"
                subprocess.check_call([node,"--input-type=module","--eval",js],cwd=snapshot,timeout=15)
