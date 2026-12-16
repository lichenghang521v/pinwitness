"""Independent, synthetic PinWitness validation via the exact public CLI.

Run: python3 -m unittest discover -s tests -v
All files are generated temporarily. Nothing requires network access or a CAD client.
"""
import hashlib
import itertools
import json
import math
from pathlib import Path
import random
import subprocess
import sys
import tempfile
import unittest

from sample_boards import board, enc, write_case

ENTRY = Path(__file__).resolve().parents[1] / "src" / "pinwitness.py"
INDEX = "synthetic.eprj3"
FILE = "pcb/PCB1.epcb2"


def fields(rows, kind, ident=None, **props):
    matches = [p for h, p in rows if h["type"] == kind and
               (ident is None or h.get("id") == ident) and all(p.get(k) == v for k, v in props.items())]
    if len(matches) != 1:
        raise ValueError(f"ambiguous mutation target: {kind}/{ident}")
    return matches[0]


def fingerprint(directory):
    return {p.relative_to(directory): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in directory.rglob("*") if p.is_file()}


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory(prefix="pw-test-")
        self.addCleanup(scratch.cleanup)
        self.tmp = Path(scratch.name)
        self.old = self.tmp / "旧版本 A"
        self.new = self.tmp / "新版本 B"
        self.report = self.tmp / "report.json"
        write_case(self.old, board())

    def call(self, *args, error=False):
        process = subprocess.run([sys.executable, str(ENTRY), *map(str, args)],
                                 capture_output=True, text=True, encoding="utf-8", timeout=15)
        self.assertNotIn("Traceback", process.stderr)
        self.assertEqual(process.returncode, 2 if error else 0, (process.stderr, process.stdout[:300]))
        response = json.loads(process.stdout)
        if error:
            self.assertEqual(response["status"], "ERROR", response)
            self.assertNotIn("pins", response)
        return response

    def compare(self, rows=None, *, dest=None, error=False, tol=0.15, anchors="H1.1,H1.2",
                refs="H1,H2", new=None):
        target = new or self.new
        if rows is not None:
            write_case(target, rows)
        extra = ["--output", dest] if dest else []
        return self.call("compare", self.old, target, "--old-board", "PCB1", "--new-board", "PCB1",
                         "--refs", refs, "--anchors", anchors, "--tol-mm", tol, *extra, error=error)

    def test_inventory_and_source_rows(self):
        info = self.call("list", self.old / INDEX, "--board", "PCB1")
        self.assertEqual(info["boards"], ["PCB1"])
        self.assertEqual(info["refs"]["H2"], ["H2.1", "H2.2", "H2.3"])
        data = self.compare(board())
        self.assertEqual(data["status"], "PASS")
        self.assertEqual(data["summary"]["pass"], 5)
        rows = board()
        for p in data["pins"]:
            ref, num = p["key"].split(".")
            src = p["old"]["source"]
            cid = dict(H1="a", H2="b")[ref]
            self.assertEqual(rows[src["component"]-1][0]["id"], cid)
            self.assertEqual(rows[src["pad"]-1][1]["num"], num)
            self.assertEqual(json.loads(rows[src["pad_net"]-1][0]["id"])[1:3], [cid, num])
            self.assertEqual(json.loads(rows[src["net"]-1][0]["id"])[1], p["old"]["net"])

    def test_rigid_motion(self):
        report = self.compare(board("aligned"))
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(report["summary"]["absolute_moves"], 5)
        self.assertEqual(report["summary"]["mismatches"], 0)
        t = report["transform"]
        self.assertAlmostEqual(t["rotation_deg"], 37.0, places=7)
        for actual, mil in zip(t["translation_mm"], [721, -317]):
            self.assertAlmostEqual(actual, mil * 0.0254, places=8)
        self.assertLess(max(p["error_mm"] for p in report["pins"]), 1e-7)

    def test_shift_hits_two_wrong_pins(self):
        report = self.compare(board("shift"))
        self.assertEqual(report["status"], "FAIL")
        stats = report["summary"]
        self.assertEqual([stats[k] for k in ("mismatches", "wrong_pin", "net_changes", "remote_changes")],
                         [3, 2, 0, 0])
        pins = {p["key"]: p for p in report["pins"]}
        for i, landing in enumerate([[], ["H2.1"], ["H2.2"]], 1):
            self.assertEqual(pins[f"H2.{i}"]["landing"], landing)
            self.assertAlmostEqual(pins[f"H2.{i}"]["error_mm"], 2.54)
        self.assertEqual(report["best_tested_pair"]["mismatches"], 2)
        self.assertEqual(stats["impossible_min"], 2)

    def test_relabel_is_not_rewiring(self):
        report = self.compare(board("relabel"))
        self.assertEqual(report["status"], "FAIL")
        self.assertEqual(report["summary"]["net_changes"], 1)
        self.assertEqual(report["summary"]["remote_changes"], 0)
        self.assertEqual([p["key"] for p in report["pins"] if "NET" in p["issues"]], ["H2.3"])

    def test_rewire_same_pin_names_and_coordinates(self):
        report = self.compare(board("rewire"))
        self.assertEqual(report["status"], "FAIL")
        self.assertEqual(report["summary"]["mismatches"], 0)
        self.assertEqual(report["summary"]["net_changes"], 0)
        self.assertEqual(report["summary"]["remote_changes"], 2)
        self.assertEqual({p["key"] for p in report["pins"] if "REMOTE" in p["issues"]}, {"H2.1", "H2.3"})

    def test_missing_evidence_is_not_a_mismatch(self):
        report = self.compare(board("missing"))
        self.assertEqual(report["status"], "HOLD")
        self.assertEqual(report["summary"]["hold"], 1)
        self.assertEqual(report["summary"]["remote_changes"], 0)
        item, = [p for p in report["pins"] if p["status"] == "HOLD"]
        self.assertEqual(item["key"], "H2.2")
        self.assertIn("NO_REMOTE", item["holds"])

    def test_fail_keeps_independent_uncertainty(self):
        rows = board("shift")
        fields(rows, "COMPONENT", "b")["attrs"] = {"Add into BOM": "no"}
        report = self.compare(rows)
        self.assertEqual(report["status"], "FAIL")
        self.assertEqual(report["summary"]["unresolved_including_fail"], 3)
        self.assertEqual(report["summary"]["bom_changes"], 3)
        for pin in report["pins"]:
            if pin["key"].startswith("H2."):
                self.assertTrue({"NO_PART", "BOM_EXCLUDED"} <= set(pin["holds"]))

    def test_part_and_diameter_changes(self):
        rows = board()
        fields(rows, "COMPONENT", "a")["attrs"]["Manufacturer Part"] = "MATH-ALT"
        rows[next(i for i, (h, _) in enumerate(rows) if h["type"] == "PAD")][1]["hole"].update(
            width=41, height=41)
        report = self.compare(rows)
        self.assertEqual(report["status"], "FAIL")
        self.assertEqual(report["summary"]["part_changes"], 2)
        self.assertEqual(report["summary"]["diameter_changes"], 1)
        self.assertEqual(report["summary"]["mismatches"], 0)

    def test_multiple_landing_is_not_a_match(self):
        rows = board()
        fields(rows, "COMPONENT", "c").update(x=85, y=240)
        report = self.compare(rows)
        hit, = [p for p in report["pins"] if p["key"] == "H2.1"]
        self.assertIn("AMBIGUOUS_LANDING", hit["holds"])
        self.assertEqual(hit["landing"], ["H2.1", "R1.1"])
        self.assertEqual(report["status"], "HOLD")

    def test_closed_tolerance_boundary(self):
        for i, dx in enumerate([4.99, 5, 5.01]):
            with self.subTest(dx=dx):
                r = self.compare(board(dx=dx), new=self.tmp / str(i), tol=.127)
                self.assertEqual(r["summary"]["mismatches"], 0 if dx <= 5 else 3)
                self.assertEqual(r["summary"]["impossible_min"], 0)

    def test_no_silent_scaling(self):
        rows = board()
        fields(rows, "PAD", "p2", centerX=360).update(centerX=400)
        result = self.compare(rows)
        self.assertEqual(result["status"], "FAIL")
        self.assertEqual(result["transform"]["anchor_span_mm"], [9.144, 10.16])
        self.assertAlmostEqual(result["transform"]["anchor_residual_mm"], .508)
        self.assertTrue(all("POSITION" in p["issues"] for p in result["pins"][:2]))

    def test_disjoint_distance_proofs_against_independent_coordinates(self):
        r = self.compare(board("stretch"))
        self.assertEqual(r["summary"]["impossible_min"], 2)
        points = {f"H2.{n+1}": [(85+n*d, 240) for d in (100, 125)] for n in range(3)}
        points.update({"H1.1": [(0, 0)]*2, "H1.2": [(360, 0)]*2})
        used = set()
        losses = 0
        for group in r["distance_witnesses"]:
            keys = group["keys"]
            self.assertTrue(used.isdisjoint(keys))
            used.update(keys)
            self.assertEqual(group["min_lost"], len(keys)-1)
            losses += len(keys)-1
            expected = {frozenset(p) for p in itertools.combinations(keys, 2)}
            self.assertEqual({frozenset(e["pair"]) for e in group["edges"]}, expected)
            for edge in group["edges"]:
                a, b = edge["pair"]
                before, after = [math.dist(points[a][i], points[b][i]) * .0254 for i in (0, 1)]
                self.assertGreater(abs(before-after), .3)
                self.assertAlmostEqual(before, edge["before_mm"])
                self.assertAlmostEqual(after, edge["after_mm"])
        self.assertEqual(losses, r["summary"]["impossible_min"])
        self.assertLessEqual(losses, r["best_tested_pair"]["mismatches"])

    def test_metamorphic_angles_with_local_displacements(self):
        rng = random.Random(903047)
        for i, angle in enumerate((-270, -179.99, -90, -30, 0, 47.5, 89.999, 130, 180, 270)):
            delta = rng.uniform(-60, 60)
            offset = (rng.uniform(-3500, 3500), rng.uniform(-3500, 3500))
            with self.subTest(angle=angle, delta=delta):
                r = self.compare(board(dx=delta, rotation=angle, translation=offset), new=self.tmp / str(i))
                for pin in r["pins"]:
                    want = abs(delta)*.0254 if pin["key"].startswith("H2.") else 0
                    self.assertAlmostEqual(pin["error_mm"], want, places=7)
                self.assertEqual(r["summary"]["mismatches"], 3 if abs(delta)*.0254 > .15 else 0)

    def test_reject_partial_and_unsupported_streams(self):
        for i, case in enumerate(("unknown", "bottom")):
            with self.subTest(case=case):
                self.compare(board(case), error=True, new=self.tmp / str(i), dest=self.report)
                self.assertFalse(self.report.exists())

    def test_unsupported_pads_and_transforms(self):
        changes = [
            ("PAD", {"plated": False}), ("PAD", {"hole": None}),
            ("PAD", {"hole": {"holeType": "ROUND", "width": 40, "height": 42}}),
            ("PAD", {"padOffsetX": 1}), ("PAD", {"layerId": 1}),
            ("PAD", {"centerX": True}), ("COMPONENT", {"mirror": True}),
            ("COMPONENT", {"pinSwap": {"1": "2"}}),
            ("COMPONENT", {"footprintPrimitives": [{"type": "PAD", "centerX": 123}]}),
            ("COMPONENT", {"angle": None}), ("COMPONENT", {"x": 1e12}),
        ]
        for i, (kind, change) in enumerate(changes):
            with self.subTest(change=change):
                rows = board()
                if kind == "PAD":
                    fields(rows, kind, "p2", centerX=100).update(change)
                else:
                    fields(rows, kind, "b").update(change)
                self.compare(rows, new=self.tmp / str(i), error=True)

    def test_invalid_requests(self):
        write_case(self.new, board())
        checks = [dict(tol=s) for s in (0, -2, "nan", "inf", 101)]
        checks += [dict(anchors=a) for a in ("H1.1,H1.1", "H1.1,H9.9", "H1.1", "H2.1,H1.1,H2.2")]
        checks += [dict(refs=r) for r in ("H1,H1", "H1,H2,", "H1,XX1", "H1, H2")]
        for kwargs in checks:
            with self.subTest(kwargs=kwargs):
                self.compare(error=True, **kwargs)

    def test_coincident_anchor_and_invalid_identity(self):
        changes = [
            lambda x: fields(x, "PAD", "p2", centerX=360).update(centerX=0),
            lambda x: fields(x, "ATTR", key="Designator", parentId="b").update(value="h1"),
            lambda x: fields(x, "ATTR", key="Footprint", parentId="b").update(value="f-not-present"),
            lambda x: fields(x, "COMPONENT", "b")["attrs"].update(Designator="H6"),
            lambda x: fields(x, "PAD_NET", enc(["PAD_NET", "b", "1", "p1"])).update(padNet="UNDECLARED"),
            lambda x: fields(x, "DOCHEAD", docType="PCB").update(uuid="wrong"),
            lambda x: fields(x, "META", title="PCB1").update(title="OTHER"),
            lambda x: x[-1][0].update(id=enc(["PAD_NET", "c", "4", "p5"])),
            lambda x: x.append(x[-1]),
            lambda x: x.append(({"type": "PAD", "id": "extra"}, {})),
            lambda x: x.append(({"type": "CANVAS", "id": "extra"}, {"unit": "mil"})),
        ]
        for i, mutate in enumerate(changes):
            with self.subTest(change=i):
                rows = board()
                mutate(rows)
                self.compare(rows, new=self.tmp / str(i), error=True)

    def test_corrupt_payload_and_ambiguous_indices(self):
        for i, name in enumerate(("second_index", "orphan_board", "bad_board_json", "duplicate_index_key",
                                  "missing_file", "nonfinite_number", "invalid_unit", "symlink", "bad_group")):
            with self.subTest(case=name):
                root = self.tmp / str(i)
                write_case(root, board())
                idx = root / INDEX
                pcb = root / FILE
                if name == "second_index":
                    (root/"extra.eprj3").write_bytes(idx.read_bytes())
                elif name == "orphan_board":
                    (root/"pcb"/"OTHER.epcb2").write_bytes(pcb.read_bytes())
                elif name == "bad_board_json":
                    pcb.write_bytes(pcb.read_bytes()+b"{}\x01||{}|\n")
                elif name == "duplicate_index_key":
                    idx.write_text(idx.read_text().replace('"profile":', '"profile":{},"profile":', 1))
                elif name == "missing_file":
                    pcb.rename(root / "unlisted.bak")
                elif name == "nonfinite_number":
                    pcb.write_text(pcb.read_text().replace('"centerX":0', '"centerX":NaN', 1))
                elif name == "invalid_unit":
                    pcb.write_text(pcb.read_text().replace('"unit":"mil"', '"unit":"mm"'))
                elif name == "symlink":
                    pcb.rename(root/"hidden")
                    pcb.symlink_to(root/"hidden")
                elif name == "bad_group":
                    idx.write_text(idx.read_text().replace('"board":""', '"board":"NO_GROUP"'))
                self.compare(new=root, error=True)

    def test_no_source_writes_and_no_report_overwrites(self):
        write_case(self.new, board("shift"))
        sources = [self.old, self.new]
        before = [fingerprint(p) for p in sources]
        self.compare(dest=self.report)
        saved = self.report.read_bytes()
        self.compare(dest=self.report, error=True)
        self.assertEqual(saved, self.report.read_bytes())
        self.compare(dest=self.new/"reject.json", error=True)
        self.compare(dest=self.old/"pcb"/"reject.json", error=True)
        self.compare(dest=self.tmp/"unexpected.html", error=True)
        self.assertEqual(before, [fingerprint(p) for p in sources])

    def test_verify_reports_result_not_safety(self):
        data = self.compare(board("shift"), dest=self.report)
        self.assertEqual(data, json.loads(self.report.read_bytes()))
        v = self.call("verify", self.report, self.old, self.new)
        self.assertEqual((v["status"], v["report_status"]), ("VERIFIED", "FAIL"))
        for field in ("summary", "pins", "schema", "parameters", "status"):
            with self.subTest(tamper=field):
                doc = json.loads(self.report.read_bytes())
                if field == "summary":
                    doc[field]["wrong_pin"] = 0
                elif field == "pins":
                    doc[field][0]["new"]["xy_mm"][0] += .001
                elif field == "parameters":
                    doc[field]["tol_mm"] = 5
                else:
                    doc[field] = "PASS"
                dest = self.tmp / (field+".json")
                dest.write_text(enc(doc))
                self.call("verify", dest, self.old, self.new, error=True)

    def test_staleness_even_without_geometry_change(self):
        self.compare(board(), dest=self.report)
        for path in (self.old / INDEX, self.new / FILE):
            with self.subTest(path=path.name):
                initial = path.read_bytes()
                path.write_bytes(initial.replace(b"{", b"{ ", 1))
                self.call("verify", self.report, self.old, self.new, error=True)
                path.write_bytes(initial)
                self.call("verify", self.report, self.old, self.new)

    def test_unselected_board_also_invalidates_evidence(self):
        write_case(self.new, board("aligned"))
        idx = self.new / INDEX
        raw = json.loads(idx.read_text())
        raw["profile"]["pcbs"]["d002"] = {"uuid":"d002", "board":"", "title":"PCB2"}
        idx.write_text(enc(raw))
        extra = self.new/"pcb"/"PCB2.epcb2"
        extra.write_text((self.new/FILE).read_text().replace("d001", "d002").replace("PCB1", "PCB2"))
        self.compare(dest=self.report)
        extra.write_text(extra.read_text().replace("MATH-B", "MATH-B-REV2"))
        self.call("verify", self.report, self.old, self.new, error=True)

    def test_unbound_group_and_index_misdirection(self):
        write_case(self.new, board())
        idx = self.new / INDEX
        raw = json.loads(idx.read_text())
        raw["profile"]["pcbs"]["d002"] = {"uuid":"d002", "board":"", "title":"PCB2"}
        idx.write_text(enc(raw))
        (self.new/"pcb"/"PCB2.epcb2").write_bytes((self.new/FILE).read_bytes())
        self.compare(error=True)

    def test_html_generated_only_after_recomputation(self):
        report = self.compare(board("rewire"), dest=self.report)
        dest = self.tmp/"evidence.html"
        v = self.call("html", self.report, self.old, self.new, "--output", dest)
        self.assertEqual((v["status"], v["report_status"]), ("VERIFIED", "FAIL"))
        contents = dest.read_text(encoding="utf-8")
        self.assertIn(v["canonical_sha256"], contents)
        self.assertIn("<svg", contents)
        for p in report["pins"]:
            self.assertIn(p["key"], contents)
        self.assertNotIn("<script", contents.lower())
        self.assertNotIn(str(self.tmp), contents)
        report["summary"]["remote_changes"] = 0
        self.report.write_text(enc(report))
        invalid = self.tmp / "not-allowed.html"
        self.call("html", self.report, self.old, self.new, "--output", invalid, error=True)
        self.assertFalse(invalid.exists())

    def test_bare_net_alone_is_not_pass(self):
        rows = board("missing")
        fields(rows, "PAD_NET", enc(["PAD_NET", "b", "2", "p2"])).update(padNet="")
        report = self.compare(rows)
        pin, = [p for p in report["pins"] if p["key"] == "H2.2"]
        self.assertTrue({"NO_NET", "NO_REMOTE"} <= set(pin["holds"]))
        self.assertEqual(pin["status"], "HOLD")

    def test_changed_remote_but_no_part_stays_unresolved(self):
        rows = board("rewire")
        fields(rows, "COMPONENT", "b")["attrs"].pop("Manufacturer Part")
        report = self.compare(rows)
        self.assertEqual(report["status"], "FAIL")
        s = report["summary"]
        self.assertEqual((s["fail"], s["hold"], s["unresolved_including_fail"]), (2, 1, 3))

    def test_local_pads_with_same_component_are_not_remote(self):
        rows = board("missing")
        fields(rows, "PAD_NET", enc(["PAD_NET", "b", "1", "p1"])).update(padNet="SIGNAL_M")
        report = self.compare(rows)
        pin, = [p for p in report["pins"] if p["key"] == "H2.2"]
        self.assertIn("NO_REMOTE", pin["holds"])
        self.assertEqual(pin["new"]["remote"], {})

    def test_overwide_tol_never_certifies_ambiguous_landings(self):
        result = self.compare(board(), tol=50)
        self.assertEqual(result["status"], "HOLD")
        for pin in result["pins"]:
            self.assertIn("AMBIGUOUS_LANDING", pin["holds"])


if __name__ == "__main__":
    unittest.main()

