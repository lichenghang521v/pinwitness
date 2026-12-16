"""Controlled synthetic repair replay. No physical fixture or electrical proof."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from sample_boards import board, write_case


ENTRY = Path(__file__).resolve().parents[1] / "src" / "pinwitness.py"


class ClosedLoopTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="pw-loop-")
        self.addCleanup(self.tmp.cleanup)
        self.scratch = Path(self.tmp.name)
        self.baseline = self.scratch / "baseline"
        write_case(self.baseline, board())

    def cli(self, name, rows, error=False):
        target = self.scratch / name
        report = self.scratch / (name + ".json")
        write_case(target, rows)
        result = subprocess.run(
            [sys.executable, str(ENTRY), "compare", str(self.baseline), str(target),
             "--old-board", "PCB1", "--new-board", "PCB1", "--refs", "H1,H2",
             "--anchors", "H1.1,H1.2", "--tol-mm", "0.15", "--output", str(report)],
            capture_output=True, text=True, encoding="utf-8", timeout=15,
        )
        self.assertEqual(result.returncode, 2 if error else 0, (result.stdout, result.stderr))
        self.assertNotIn("Traceback", result.stderr)
        self.assertEqual(report.exists(), not error)
        return json.loads(result.stdout)

    def test_partial_fix_is_not_full_repair(self):
        pcb = self.baseline / "pcb" / "PCB1.epcb2"
        original = hashlib.sha256(pcb.read_bytes()).digest()
        verdicts = (
            ("compound", board("rewire", dx=20), ("FAIL", 3, 2)),
            ("geometry_only_fixed", board("rewire"), ("FAIL", 0, 2)),
            ("full_synthetic_repair", board(), ("PASS", 0, 0)),
        )
        for name, rows, expected in verdicts:
            with self.subTest(case=name):
                report = self.cli(name, rows)
                self.assertEqual((report["status"], report["summary"]["mismatches"],
                                  report["summary"]["remote_changes"]), expected)
                self.assertEqual(report["summary"]["net_changes"], 0)
        self.assertEqual(hashlib.sha256(pcb.read_bytes()).digest(), original)

    def test_layer_change_with_same_position_rewire_is_fail_closed(self):
        rows = board("rewire")
        moved, = [payload for header, payload in rows
                  if header["type"] == "COMPONENT" and header.get("id") == "b"]
        moved["layerId"] = 2
        result = self.cli("layer_scope", rows, error=True)
        self.assertEqual(result["status"], "ERROR")
        self.assertNotIn("pins", result)

    def test_corrected_geometry_without_remote_proof_stays_hold(self):
        shifted = self.cli("offset", board(dx=20))
        self.assertEqual((shifted["status"], shifted["summary"]["mismatches"]), ("FAIL", 3))
        after = self.cli("corrected_but_incomplete", board("missing"))
        self.assertEqual((after["status"], after["summary"]["mismatches"]), ("HOLD", 0))
        pin, = [p for p in after["pins"] if p["status"] == "HOLD"]
        self.assertEqual(pin["key"], "H2.2")
        self.assertIn("NO_REMOTE", pin["holds"])
