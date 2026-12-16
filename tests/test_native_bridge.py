"""V2.2 坐标桥脱网入口测试：全部为原创合成数学点，不代表 EDA 实测。"""
from __future__ import annotations
import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
CLI = ROOT / "src" / "pinwitness.py"
BRIDGE = ROOT / "src" / "native_bridge.py"
GEN = ROOT / "tests" / "sample_boards.py"
SCHEMA = "pinwitness/native-coordinates/1"
BASE = [("H1", "1", 0, 0), ("H1", "2", 360, 0), ("H2", "1", 85, 240), ("H2", "2", 185, 240),
        ("H2", "3", 285, 240)]


def raw_doc(unit="mm", rotation=None, shift=False):
    factor = 0.0254 if unit == "mm" else 1
    out = []
    for ref, pin, x, y in BASE:
        if rotation is not None:
            c, s = math.cos(math.radians(rotation)), math.sin(math.radians(rotation))
            x, y = x*c - y*s + 721, x*s + y*c - 317
        if shift and ref == "H2":
            x += 100
        out.append(dict(ref=ref, pin=pin, x=x*factor, y=y*factor))
    return dict(schema=SCHEMA, units=unit, points=out)


class CrosscheckTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.tmp.name)
        cls.fixture = cls.root / "boards"
        subprocess.run([sys.executable, "-B", str(GEN), str(cls.fixture)], check=True, capture_output=True)
        for name in ("aligned", "rewire", "shift", "missing"):
            rc = subprocess.run(
                [sys.executable, "-B", str(CLI), "compare", str(cls.fixture / "baseline"), str(cls.fixture / name),
                 "--old-board", "PCB1", "--new-board", "PCB1", "--refs", "H1,H2", "--anchors", "H1.1,H1.2",
                 "--tol-mm", "0.15", "--output", str(cls.root / (name + ".json"))],
                check=True, capture_output=True)
            if not rc.stdout:
                raise RuntimeError("主报告未生成")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        self.work = self.root / self._testMethodName
        self.work.mkdir()
        self.old_input = self.work / "old.json"
        self.new_input = self.work / "new.json"
        self.write(self.old_input, raw_doc("mil"))
        self.write(self.new_input, raw_doc())

    def write(self, path, data):
        path.write_text(json.dumps(data), encoding="utf-8")

    def run_bridge(self, case, *args, ret=0, report=None, source=None):
        report = self.root / (case + ".json") if report is None else report
        source = case if source is None else source
        cmd = [sys.executable, "-B", str(BRIDGE), "check", str(report), str(self.fixture / "baseline"),
               str(self.fixture / source), str(self.old_input), str(self.new_input), "--tol-mm", "0.01", *args]
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
        self.assertEqual(r.returncode, ret, (cmd, r.stdout, r.stderr))
        self.assertEqual(r.stderr, "")
        return json.loads(r.stdout)

    def test_verified_in_both_units_and_frames(self):
        self.write(self.new_input, raw_doc(rotation=37))
        out = self.work / "addition.json"
        baseline = (self.root / "aligned.json").read_bytes()
        result = self.run_bridge("aligned", "--output", str(out))
        self.assertEqual(json.loads(out.read_bytes()), result)
        self.assertEqual(result["status"], "HOLD")
        self.assertEqual(result["geometry_status"], "MATCH")
        self.assertEqual(result["summary"]["matching"], 10)
        self.assertEqual(result["evidence_inputs"]["old"]["units"], "mil")
        self.assertEqual(result["evidence_inputs"]["new"]["units"], "mm")
        self.assertEqual(result["evidence_inputs"]["new"]["sha256"], hashlib.sha256(self.new_input.read_bytes()).hexdigest())
        self.assertEqual(result["primary_report_status"], "PASS")
        self.assertEqual((self.root / "aligned.json").read_bytes(), baseline)

    def test_same_name_rewire_cannot_be_cleared_by_coordinates(self):
        result = self.run_bridge("rewire")
        self.assertEqual((result["status"], result["geometry_status"], result["primary_report_status"]),
                         ("HOLD", "MATCH", "FAIL"))
        self.assertEqual(result["summary"]["matching"], 10)

    def test_geometry_known_shift_is_not_bridge_disagreement(self):
        self.write(self.new_input, raw_doc(shift=True))
        result = self.run_bridge("shift")
        self.assertEqual((result["status"], result["geometry_status"], result["primary_report_status"]),
                         ("HOLD", "MATCH", "FAIL"))

    def test_translation_disagreement_not_autofitted(self):
        result = self.run_bridge("aligned")
        self.assertEqual((result["status"], result["geometry_status"]), ("FAIL", "MISMATCH"))
        self.assertEqual(result["summary"]["mismatched"], 5)
        self.assertEqual(result["summary"]["matching"], 5)

    def test_partial_is_hold_and_out_of_scope_label_ignored(self):
        data = raw_doc()
        data["points"] = data["points"][1:] + [dict(ref="Q1", pin="6", x=0, y=0)]
        self.write(self.new_input, data)
        result = self.run_bridge("missing")
        self.assertEqual((result["status"], result["geometry_status"], result["primary_report_status"]),
                         ("HOLD", "INCOMPLETE", "HOLD"))
        self.assertEqual(result["summary"]["missing"], 1)
        self.assertEqual(result["summary"]["unselected_ignored"], {"old": 0, "new": 1})

    def test_matching_and_missing_are_not_combined_as_pass(self):
        self.write(self.new_input, dict(schema=SCHEMA, units="mm", points=[]))
        result = self.run_bridge("rewire")
        self.assertEqual((result["status"], result["geometry_status"]), ("HOLD", "INCOMPLETE"))
        self.assertEqual(result["summary"]["missing"], 5)

    def test_negative_has_priority_over_missing(self):
        data = raw_doc()
        data["points"] = data["points"][1:]
        data["points"][0]["x"] += 3
        self.write(self.new_input, data)
        result = self.run_bridge("rewire")
        self.assertEqual((result["status"], result["geometry_status"]), ("FAIL", "MISMATCH"))
        self.assertEqual(result["summary"]["missing"], 1)

    def test_duplicate_and_ambiguous_pad_rows_rejected(self):
        for update in (dict(ref="h1"), dict(pin=1), dict(x="0"), dict(y=True), dict(y=float("inf")),
                       dict(pin=""), dict(ref="H/1"), dict(undefined="NET")):
            with self.subTest(update=update):
                data = raw_doc()
                copy = dict(data["points"][0])
                copy.update(update)
                data["points"].append(copy)
                self.write(self.new_input, data)
                self.assertEqual(self.run_bridge("rewire", ret=2)["status"], "ERROR")

    def test_pnp_missing_pin_is_never_guessed(self):
        self.new_input.write_text("Designator,Pad X,Pad Y\nH1,0mm,0mm\n", encoding="utf-8")
        self.assertEqual(self.run_bridge("rewire", ret=2)["status"], "ERROR")

    def test_stale_and_edited_primary_rejected(self):
        self.assertEqual(self.run_bridge("rewire", source="missing", ret=2)["status"], "ERROR")
        edited = json.loads((self.root / "rewire.json").read_bytes())
        edited["status"] = "PASS"
        copy = self.work / "report-modified.json"
        self.write(copy, edited)
        self.assertEqual(self.run_bridge("rewire", report=copy, ret=2)["status"], "ERROR")

    def test_no_output_overwrite_or_inside_cad(self):
        initial = self.new_input.read_bytes()
        self.assertEqual(self.run_bridge("rewire", "--output", str(self.new_input), ret=2)["status"], "ERROR")
        self.assertEqual(self.new_input.read_bytes(), initial)
        block = self.fixture / "rewire" / "output.json"
        self.assertEqual(self.run_bridge("rewire", "--output", str(block), ret=2)["status"], "ERROR")
        self.assertFalse(block.exists())

    def test_no_symlinks(self):
        link = self.work / "symlink.json"
        link.symlink_to(self.new_input)
        self.new_input = link
        self.assertEqual(self.run_bridge("rewire", ret=2)["status"], "ERROR")


if __name__ == "__main__":
    unittest.main()

