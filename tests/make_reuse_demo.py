#!/usr/bin/env python3
"""Generate PinWitness V2.3 offline digital synthetic insertion examples."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
CASELIST = (("ordinary-positive", "aligned", "reviewed_rigid_reseat", 0.542, "GEOMETRY_CANDIDATE"),
            ("near-positive", "aligned", "reviewed_rigid_reseat", 0.74, "GEOMETRY_CANDIDATE"),
            ("negative", "aligned", "reviewed_rigid_reseat", 0.80, "REWORK"),
            ("boundary", "aligned", "reviewed_rigid_reseat", 0.742, "HOLD"),
            ("missing", "aligned", "reviewed_rigid_reseat", 0.74, "HOLD"),
            ("fixed-frame", "aligned", "fixed_common_frame", 0.74, "REWORK"),
            ("rewire", "rewire", "reviewed_rigid_reseat", 0.74, "REWORK"),
            ("moved", "shift", "reviewed_rigid_reseat", 0.74, "REWORK"))


def create_review(report_path, mode, probe):
    raw = report_path.read_bytes().rstrip(b"\n")
    primary = json.loads(raw)
    return {
        "schema": "pinwitness/reviewed-jig/1", "fit_mode": "insertion_clearance",
        "primary_report_canonical_sha256": hashlib.sha256(raw).hexdigest(),
        "review": {"approved_for_analysis": True, "reviewed_by": "合成演示输入",
                   "review_reference": "SYNTH-V23-CALC", "data_kind": "synthetic"},
        "registration": {"mode": mode, "verified": True, "worst_case_radial_error_mm": 0.04},
        "pins": [{"key": p["key"], "probe_max_diameter_mm": probe, "new_finished_hole_min_mm": 1.00,
                  "local_worst_case_radial_error_mm": 0.03, "minimum_radial_margin_mm": 0.059,
                  "evidence_reference": "SYNTH-V23-" + p["key"]} for p in primary["pins"]],
    }


def write(p, v):
    with p.open("x", encoding="utf-8") as f:
        json.dump(v, f, ensure_ascii=False, indent=2, allow_nan=False)
        f.write("\n")


def run(path, *args):
    r = subprocess.run([sys.executable, "-B", str(path), *map(str, args)], check=True,
                       capture_output=True, text=True, timeout=40)
    return r.stdout


def generate(out):
    out.mkdir(mode=0o700, exist_ok=False)
    fixture = out/"fixture"
    run(ROOT/"tests/sample_boards.py", fixture)
    for target in {c[1] for c in CASELIST}:
        run(ROOT/"src/pinwitness.py","compare",fixture/"baseline",fixture/target,
            "--old-board","PCB1","--new-board","PCB1","--refs","H1,H2","--anchors","H1.1,H1.2","--tol-mm",.15,
            "--output",out/(target+".report.json"))
    status = {}
    for label, target, mode, probe, expected in CASELIST:
        side = out/label
        side.mkdir()
        report = out/(target+".report.json")
        (side/"report.json").write_bytes(report.read_bytes())
        cfg = create_review(report,mode,probe)
        if label == "missing":
            cfg["pins"][2].pop("probe_max_diameter_mm")
        write(side/"jig.synthetic.json",cfg)
        actual = json.loads(run(ROOT/"src/reuse_decision.py","check",side/"report.json",fixture/"baseline",
                               fixture/target,side/"jig.synthetic.json","--output",side/"decision.json"))
        summary = actual["summary"]
        if actual["status"] != expected or actual["production_signoff"] is not False:
            raise ValueError(f"Mismatch: {label} {actual['status']} vs {expected}")
        status[label] = dict(expected=expected, actual=actual["status"], target=target,
                             primary_report_status=actual["primary_report_status"],
                             worst_complete_headroom_mm=summary["worst_complete_headroom_mm"],
                             report=f"{label}/report.json", decision=f"{label}/decision.json")
        print(label, "预期", expected, "实测 CLI", actual["status"], "最坏净余量 mm",
              summary["worst_complete_headroom_mm"])
    write(out/"cases.json",status)
    write(out/"synthetic-use.json",dict(synthetic=True,scope="不含真实工装测量、试插或电测；评审字段为合成样例。"))
    return status


if __name__ == "__main__":
    cmd = argparse.ArgumentParser(description=__doc__)
    cmd.add_argument("--out", type=Path, required=True, help="指向尚不存在的输出目录")
    generate(cmd.parse_args().out.resolve())
