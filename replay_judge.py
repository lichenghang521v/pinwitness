#!/usr/bin/env python3
"""Run the offline PinWitness reviewer workflow over original synthetic data."""
import argparse
import hashlib
import json
import re
from pathlib import Path
import subprocess
import sys
from tempfile import mkdtemp

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "tests"))
from sample_boards import board, write_case

CASES = (
    ("baseline", "01 · 正常对照", "baseline", ("PASS", 0, 0), "同版本数据；不代表实体治具通过。"),
    ("rewire", "02 · 针位没动，远端接错", "rewire", ("FAIL", 0, 2), "两处声明远端变化，坐标未变。"),
    ("shift", "03 · 局部位移", "shift", ("FAIL", 3, 0), "三处坐标超差，声明远端未变。"),
    ("compound", "04 · 针位与远端同时变化", "compound", ("FAIL", 3, 2), "同一控制样板同时引入局部位移和远端换接。"),
    ("geometry_only", "05 · 只修针位仍不通过", "rewire", ("FAIL", 0, 2), "坐标回到基准，但同一批声明远端没有修复。"),
    ("repaired", "06 · 全部修复后复算", "baseline", ("PASS", 0, 0), "用独立生成的修复快照恢复基准；仅为合成复算。"),
)


def clean_display(path):
    html = path.read_text(encoding="utf-8")
    def keep_action(match):
        links = re.findall(r"<a\b[^>]*>.*?</a>", match.group(0), re.IGNORECASE | re.DOTALL)
        return '<span class="replay-nav">'+'　'.join(links)+'</span>' if links else ""
    html = re.sub(r"<small\b[^>]*>.*?</small>",keep_action,html,flags=re.IGNORECASE|re.DOTALL)
    html = re.sub(r"<footer\b[^>]*>\s*</footer>","",html,flags=re.IGNORECASE)
    monochrome = ("<style>html{filter:grayscale(1)} body{background:#f5f5f5;color:#111}"
                  ".pill,.tabs a,th,.meta,.cards p,.replay-nav{font-size:16px!important}"
                  ".HOLD{outline:1px dashed #555}.FAIL{font-weight:800}code{overflow-wrap:anywhere}</style>")
    html = html.replace("</style>","</style>"+monochrome,1)
    path.write_text(html,encoding="utf-8")


def replay(out):
    out.mkdir(exist_ok=False, parents=True)
    journals = []
    manifest = {"scope": "原创合成数据；无真实工程、物理测试或生产放行", "tolerance_mm": 0.15,
                "cases": []}
    inputs = out / "inputs"
    write_case(inputs / "old", board("baseline"))

    def cli(*args):
        argv = [sys.executable, "-B", str(ROOT / "src" / "pinwitness.py"), *[str(a) for a in args]]
        proc = subprocess.run(argv, capture_output=True, text=True, encoding="utf-8", timeout=20)
        try:
            response = json.loads(proc.stdout)
        except ValueError as exc:
            raise RuntimeError("CLI returned invalid JSON") from exc
        journals.append({"argv": argv, "returncode": proc.returncode, "status": response.get("status")})
        if proc.returncode:
            raise RuntimeError("CLI stopped: " + str(response))
        return response

    try:
        rendered = []
        for case_id, title, fixture, expected, description in CASES:
            current = inputs / case_id
            write_case(current, board("rewire", dx=100) if fixture == "compound" else board(fixture))
            report_path = out / (case_id + ".json")
            result = cli("compare", inputs / "old", current, "--old-board", "PCB1",
                         "--new-board", "PCB1", "--refs", "H1,H2", "--anchors", "H1.1,H1.2",
                         "--tol-mm", "0.15", "--output", report_path)
            actual = (result["status"], result["summary"]["mismatches"], result["summary"]["remote_changes"])
            check = cli("verify", report_path, inputs / "old", current)
            if actual != expected or check["status"] != "VERIFIED" or check["report_status"] != actual[0]:
                raise RuntimeError(f"{case_id}: unexpected result {actual} or verification failed")
            cli("html", report_path, inputs / "old", current, "--output", out / (case_id + ".html"))
            clean_display(out / (case_id + ".html"))
            manifest["cases"].append({"id": case_id, "expected": expected, "observed": actual,
                                     "verification": check, "report": report_path.name,
                                     "sha256": hashlib.sha256(report_path.read_bytes()).hexdigest()})
            rendered.append({"title": title, "description": description, "report": result})
        from judge_view import render
        (out / "index.html").write_text(render(rendered), encoding="utf-8")
        manifest["replay_status"] = "VERIFIED"
    except Exception:
        manifest["replay_status"] = "FAILED"
        raise
    finally:
        manifest["commands"] = journals
        (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
                                           encoding="utf-8")
    return out / "index.html"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", nargs="?", type=Path, help="需为尚不存在的结果目录")
    args = parser.parse_args()
    output = args.output or Path(mkdtemp(prefix="pinwitness-replay-")) / "results"
    print(replay(output.resolve()))


if __name__ == "__main__":
    main()
