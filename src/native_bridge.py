#!/usr/bin/env python3
"""针证 / 可选坐标旁证。离线核对登记点，不代替主报告或电气签核。Python 3.9+。"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import re
import sys

sys.dont_write_bytecode = True
import pinwitness as core

INPUT_SCHEMA = "pinwitness/native-coordinates/1"
RESULT_SCHEMA = "pinwitness/native-crosscheck/1"
LABEL = re.compile(r"[A-Za-z0-9_+\-]{1,64}\Z")
UNITS = {"mm": 1, "mil": 0.0254}
LIMIT = 8 * 1024 * 1024
EPS = 1e-9
SCOPE = ("仅对照两份已复算工程报告中的选中针位坐标。坐标副本可能由用户提供、合成或"
         "从 EDA 读取，本工具不证明来源、针号映射、封装、网络、铜连通、机械余量或可生产性；"
         "不修改原报告，不把坐标一致判为合格。")


def get_bytes(path, limit):
    path = Path(path).expanduser()
    core.require(not path.is_symlink() and path.is_file(), "旁证输入必须是本地普通文件，非符号链接")
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
    core.require(0 < len(raw) <= limit, f"输入为空或超出 {limit // 1024 // 1024} MiB")
    return raw


def decode_coords(data):
    """明确元数据；拒绝将贴片坐标 CSV、未映射板级 PAD 或字符串数字默认为真。"""
    doc = core.obj(json.loads(data.decode("utf-8-sig"), object_pairs_hook=core.pairs,
                              parse_constant=core.reject_constant), "坐标")
    core.require(set(doc) == {"schema", "units", "points"} and doc["schema"] == INPUT_SCHEMA,
                 f"需要显式规范坐标格式 {INPUT_SCHEMA}，不接受无针号坐标或贴片 CSV")
    unit = doc["units"]
    core.require(isinstance(unit, str) and unit in UNITS, "必须明确使用 mm 或 mil")
    rows = doc["points"]
    core.require(isinstance(rows, list) and len(rows) <= 100000, "points 必须为不超过 100000 点的数组")
    points, seen = {}, set()
    for i, p in enumerate(rows, 1):
        core.require(isinstance(p, dict) and set(p) == {"ref", "pin", "x", "y"},
                     f"第 {i} 点必须且仅可包含 ref、pin、x、y")
        ref, pin, xy = p["ref"], p["pin"], (p["x"], p["y"])
        core.require(all(isinstance(v, str) and LABEL.fullmatch(v) for v in (ref, pin)),
                     f"第 {i} 点必须指定明确的位号和针号（不得推测）")
        core.require(all(type(v) in (int, float) and math.isfinite(v) for v in xy),
                     f"第 {i} 点必须是有限数值坐标")
        point = tuple(v * UNITS[unit] for v in xy)
        core.require(all(abs(v) <= 1e6 for v in point), f"第 {i} 点坐标超出可核验范围")
        key = f"{ref}.{pin}"
        core.require(core.token(key) not in seen, f"第 {i} 点出现重复针位")
        seen.add(core.token(key))
        points[key] = point
    return unit, points


def crosscheck(report, coordinates, tol_mm):
    """检查旧/新各自原始坐标，不旋转、不平移、不拟合，不把缺针代码写成零。"""
    core.require(type(tol_mm) in (int, float) and math.isfinite(tol_mm)
                 and 0 < tol_mm <= 100, "坐标旁证容差必须大于 0 且不超过 100 mm")
    expected_keys = {p["key"] for p in report["pins"]}
    count = dict(matching=0, mismatched=0, missing=0)
    rows = []
    for side in ("old", "new"):
        points = coordinates[side]
        for row in report["pins"]:
            key = row["key"]
            expected = row[side]["xy_mm"]
            got = points.get(key)
            delta = math.dist(expected, got) if got is not None else None
            found = ("missing" if delta is None else
                     "matching" if delta <= tol_mm + EPS else "mismatched")
            count[found] += 1
            rows.append(dict(side=side, key=key, expected_mm=expected, observed_mm=got,
                             delta_mm=None if delta is None else round(delta, 10),
                             geometry_status=found.upper()))
    ignored_counts = {side: len(set(coordinates[side]).difference(expected_keys))
                      for side in ("old", "new")}
    geometry = "MISMATCH" if count["mismatched"] else "INCOMPLETE" if count["missing"] else "MATCH"
    return dict(schema=RESULT_SCHEMA, scope=SCOPE, coordinate_alignment="DIRECT_NO_FIT",
                status="FAIL" if geometry == "MISMATCH" else "HOLD",
                geometry_status=geometry, primary_report_status=report["status"], tol_mm=tol_mm,
                summary={**count, "expected": len(rows), "unselected_ignored": ignored_counts},
                points=rows)


def check(args):
    projects = core.Snapshot(args.old), core.Snapshot(args.new)
    report_raw = get_bytes(args.report, core.LIMIT)
    prior = core.obj(core.decode(report_raw), "主报告")
    core.require(prior.get("schema") == core.VERSION, "主报告版本不匹配")
    current = core.audit(*projects, **core.obj(prior.get("parameters"), "报告参数"))
    verified_bytes = core.canonical(current)
    core.require(core.canonical(prior) == verified_bytes, "原主报告复验失败：工程变化或报告被修改")
    side_files = {"old": args.old_coords, "new": args.new_coords}
    receipts, coords = {}, {}
    for side, pathname in side_files.items():
        raw = get_bytes(pathname, LIMIT)
        unit, coords[side] = decode_coords(raw)
        receipts[side] = dict(units=unit, sha256=core.digest(raw), count=len(coords[side]))
    result = crosscheck(current, coords, args.tol_mm)
    result["evidence_inputs"] = receipts
    result["primary_report_canonical_sha256"] = core.digest(verified_bytes)
    result["primary_report_raw_sha256"] = core.digest(report_raw)
    for project in projects:
        project.recheck()
    for side, pathname in side_files.items():
        core.require(core.digest(get_bytes(pathname, LIMIT)) == receipts[side]["sha256"],
                     "旁证文件在核对途中改变")
    core.require(report_raw == get_bytes(args.report, core.LIMIT), "主报告在核对途中改变")
    if args.output:
        core.save(args.output, core.canonical(result) + b"\n", projects, ".json")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    sub = parser.add_subparsers(dest="command", required=True)
    command = sub.add_parser("check", help="复算主报告，并核对两份显式带位号/针号的坐标", allow_abbrev=False)
    command.add_argument("report", help="由 compare 生成的 JSON 主报告（不改写）")
    command.add_argument("old", help="原工程目录或 eprj3")
    command.add_argument("new", help="新工程目录或 eprj3")
    command.add_argument("old_coords", help="原工程规范坐标 JSON")
    command.add_argument("new_coords", help="新工程规范坐标 JSON")
    command.add_argument("--tol-mm", type=float, required=True, help="旁证坐标容差，毫米；独立于主报告工装容差")
    command.add_argument("--output", help="可选的旁证独立 JSON 新文件，不覆盖；不得放进原工程目录")
    args = parser.parse_args()
    try:
        print(core.canonical(check(args)).decode("utf-8"))
        return 0
    except (ValueError, TypeError, OSError, OverflowError, RecursionError, KeyError) as exc:
        print(json.dumps({"status": "ERROR", "error": str(exc)}, ensure_ascii=True))
        return 2


if __name__ == "__main__":
    sys.exit(main())

