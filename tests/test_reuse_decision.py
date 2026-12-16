"""决策模块真实 CLI 回归。只处理合成 CAD 和明确的模拟审核声明。"""
from __future__ import annotations
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import make_reuse_demo as demo
import sample_boards as sb


class EntryPointTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.work = Path(cls.tmp.name)
        cls.gen = cls.work/"judge"
        cls.cases = demo.generate(cls.gen)
        cls.boards = cls.gen/"fixture"
        cls.script = demo.ROOT/"src/reuse_decision.py"

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def run_check(self, cfg=None, ret=0, case="near-positive", target=None, source=None, *extra):
        src = self.gen/case
        path = self.work/(self._testMethodName+".json")
        if cfg is not None:
            path.write_text(json.dumps(cfg), encoding="utf-8")
        reported = src/"report.json" if source is None else source
        before = reported.read_bytes()
        r = subprocess.run([sys.executable,"-B",self.script,"check",reported,self.boards/"baseline",
                            self.boards/(target or self.cases[case]["target"]),
                            path if cfg is not None else src/"jig.synthetic.json",*extra],
                           capture_output=True, text=True, timeout=20)
        self.assertEqual(r.returncode,ret,(r.stdout,r.stderr))
        self.assertEqual("",r.stderr)
        out = json.loads(r.stdout)
        self.assertIs(out["production_signoff"],False)
        self.assertEqual(before,reported.read_bytes())
        return out

    def config(self, label="near-positive"):
        return json.loads((self.gen/label/"jig.synthetic.json").read_bytes())

    def test_synthetic_verdicts(self):
        for case, want in self.cases.items():
            with self.subTest(case=case):
                result = self.run_check(case=case)
                self.assertEqual(result["status"],want["expected"])
        result = self.run_check()
        self.assertAlmostEqual(result["summary"]["worst_complete_headroom_mm"],.001,9)

    def test_missing_pin_does_not_appear_as_zero_clearance(self):
        result = self.run_check(case="missing")
        self.assertIsNone(result["summary"]["worst_complete_headroom_mm"])
        self.assertIsNotNone(result["summary"]["worst_evaluated_point"])
        self.assertEqual(result["summary"]["evaluated_points"],4)
        self.assertIn("probe_max_diameter_mm",result["points"][2]["missing_fields"])
        self.assertIsNone(result["points"][2]["geometric_headroom_mm"])

    def test_zero_boundary_can_never_release(self):
        result = self.run_check(case="boundary")
        self.assertAlmostEqual(result["summary"]["worst_complete_headroom_mm"],0,9)
        self.assertEqual(result["status"],"HOLD")
        self.assertIn("NO_POSITIVE_HEADROOM", result["points"][0]["reasons"])

    def test_only_reseat_with_audited_registration(self):
        a = self.run_check(case="near-positive")
        b = self.run_check(case="fixed-frame")
        self.assertEqual(a["primary_report_status"], b["primary_report_status"])
        self.assertLess(a["points"][0]["applied_center_mismatch_mm"], 1e-8)
        self.assertGreater(b["points"][0]["applied_center_mismatch_mm"], 1)
        cfg = self.config()
        cfg["registration"]["verified"] = False
        result = self.run_check(cfg)
        self.assertEqual(result["status"],"HOLD")
        self.assertEqual(result["summary"]["evaluated_points"],0)

    def test_review_not_bound_or_approved_stops(self):
        cfg = self.config()
        cfg["review"]["approved_for_analysis"] = False
        cfg["primary_report_canonical_sha256"] = "a"*64
        result = self.run_check(cfg)
        self.assertEqual(result["status"],"HOLD")
        self.assertCountEqual(result["stop_reasons"],["ANALYSIS_NOT_APPROVED","REVIEW_NOT_BOUND_TO_REPORT"])
        self.assertEqual(result["summary"]["evaluated_points"],0)

    def test_missing_insertion_mode_and_surface_pogo_stop(self):
        for mode in (None,"surface_pogo"):
            with self.subTest(mode=mode):
                cfg = self.config()
                if mode is None:
                    del cfg["fit_mode"]
                else:
                    cfg["fit_mode"] = mode
                result = self.run_check(cfg)
                self.assertEqual(result["status"],"HOLD")
                self.assertIn("INSERTION_MODE_NOT_REVIEWED",result["stop_reasons"])
                self.assertEqual(result["summary"]["evaluated_points"],0)

    def test_positive_mechanics_cannot_override_same_name_rewire(self):
        result = self.run_check(case="rewire")
        self.assertEqual(result["status"],"REWORK")
        self.assertEqual(result["primary_report_status"],"FAIL")
        self.assertGreater(result["summary"]["worst_complete_headroom_mm"],0)
        self.assertEqual([p["key"] for p in result["points"] if "REMOTE" in p["reasons"]],["H2.1","H2.3"])
        for p in result["points"]:
            if "REMOTE" in p["reasons"]:
                self.assertEqual(p["evidence"]["old_net_declared"],p["evidence"]["new_net_declared"])
                self.assertNotEqual(p["evidence"]["old_declared_remote"],p["evidence"]["new_declared_remote"])

    def test_report_stale_or_changed_cannot_be_bound(self):
        self.assertEqual(self.run_check(target="shift",ret=2)["status"],"ERROR")
        copy_path = self.work/"tampered.json"
        raw = json.loads((self.gen/"rewire/report.json").read_bytes())
        raw["status"]="PASS"
        copy_path.write_text(json.dumps(raw),encoding="utf-8")
        self.assertEqual(self.run_check(case="rewire",source=copy_path,ret=2)["status"],"ERROR")

    def test_reject_untrusted_numbers_duplicates_extra(self):
        cfg = self.config()
        for field,val in (("probe_max_diameter_mm",True),("new_finished_hole_min_mm",-1),
                          ("minimum_radial_margin_mm","0"),("local_worst_case_radial_error_mm",float("inf"))):
            with self.subTest(field=field):
                modified = copy.deepcopy(cfg)
                modified["pins"][0][field] = val
                self.assertEqual(self.run_check(modified,ret=2)["status"],"ERROR")
        duplicate = copy.deepcopy(cfg)
        duplicate["pins"].append(duplicate["pins"][0])
        self.assertEqual(self.run_check(duplicate,ret=2)["status"],"ERROR")
        cfg["pins"][0]["key"] = "Q1.9"
        result = self.run_check(cfg)
        self.assertEqual(result["status"],"HOLD")
        self.assertIn("UNSELECTED_JIG_PINS",result["stop_reasons"])

    def test_unrealistically_favorable_hole_bound_holds(self):
        cfg = self.config()
        cfg["pins"][0]["new_finished_hole_min_mm"] = 1.2
        result = self.run_check(cfg)
        self.assertEqual(result["status"],"HOLD")
        self.assertIn("FINISHED_HOLE_BOUND_EXCEEDS_CAD_NOMINAL",result["points"][0]["reasons"])
        self.assertIsNone(result["summary"]["worst_complete_headroom_mm"])

    def test_positive_with_changed_hole_needs_review(self):
        sap = self.boards/"diameter"
        samples = sb.board()
        refs=[]
        active=None
        for header, body in samples:
            if header["type"]=="DOCHEAD":
                active=body.get("uuid")
            if active=="fb" and header["type"]=="PAD" and body["num"]=="1":
                body["hole"]["width"]=body["hole"]["height"]=41
                refs.append(body["num"])
        self.assertEqual(refs,["1"])
        sb.write_case(sap,samples)
        report = self.work/"bore.report.json"
        demo.run(demo.ROOT/"src/pinwitness.py","compare",self.boards/"baseline",sap,
                 "--old-board","PCB1","--new-board","PCB1","--refs","H1,H2","--anchors","H1.1,H1.2",
                 "--tol-mm",.15,"--output",report)
        cfg = demo.create_review(report,"reviewed_rigid_reseat",.74)
        result = self.run_check(cfg,target="diameter",source=report)
        self.assertEqual(result["status"],"HOLD")
        self.assertEqual(result["primary_report_status"],"FAIL")
        self.assertIn("DIAMETER",result["points"][2]["reasons"])
        self.assertGreater(result["summary"]["worst_complete_headroom_mm"],0)

    def test_output_is_exclusive_and_never_inside_cad(self):
        cfg = self.config()
        duplicate = self.gen/"candidate.json"
        result = self.run_check(cfg,0,"near-positive",None,None,"--output",duplicate)
        before = duplicate.read_bytes()
        self.assertEqual(json.loads(before),result)
        self.assertEqual(self.run_check(cfg,2,"near-positive",None,None,"--output",duplicate)["status"],"ERROR")
        self.assertEqual(duplicate.read_bytes(),before)
        blocked = self.boards/"baseline"/"new.json"
        self.assertEqual(self.run_check(cfg,2,"near-positive",None,None,"--output",blocked)["status"],"ERROR")
        self.assertFalse(blocked.exists())


if __name__ == "__main__":
    unittest.main()
