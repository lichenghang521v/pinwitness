#!/usr/bin/env python3
"""针证 V2.3 · 治具数字初筛，只供工程复核，不输出生产签核。"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
import re
import sys

sys.dont_write_bytecode = True
import pinwitness as core

SCHEMA = "pinwitness/reviewed-jig/1"
OUTPUT = "pinwitness/reuse-screen/1"
EPS = 1e-9
MODES = ("fixed_common_frame", "reviewed_rigid_reseat")
DIMENSIONS = ("probe_max_diameter_mm", "new_finished_hole_min_mm", "local_worst_case_radial_error_mm",
              "minimum_radial_margin_mm")
SCOPE = ("圆针对圆孔的二维径向空间保守初筛。考虑报告中的声明身份冲突但不验证铜连通、接触可靠性、"
         "探针行程、板翘、全部实体干涉或生产安全。任何结论都不是试产、量产或工装放行。"
         "只适用于明确的插入式导向圆孔，不适用于平面 pogo 点接触。"
         "审核声明由使用方提供，不等同身份认证或独立测量。")


def value_dict(obj, allowed, label):
    if obj is None:
        return {}
    core.require(isinstance(obj, dict) and obj.keys() <= set(allowed), f"{label}存在未知字段或不是对象")
    return obj


def supplied_text(v, label):
    if v is None or v == "":
        return False
    core.require(isinstance(v, str) and len(v) <= 240 and v == v.strip() and v.isprintable(),
                 f"{label}须为有效短文字，不含控制字符")
    return True


def number(v, label, positive=False):
    if v is None:
        return False
    core.require(type(v) in (int, float) and math.isfinite(v) and 0 <= v <= 100 and (not positive or v > 0),
                 f"{label}必须是有效毫米数，{'大于' if positive else '不小于'} 0、不超过 100")
    return True


def explicit(v, label):
    core.require(v is None or type(v) is bool, f"{label}必须是 true / false")
    return v is True


def read_review(doc, digest, keys):
    fields = ("schema", "primary_report_canonical_sha256", "review", "registration", "pins", "fit_mode")
    doc = value_dict(doc, fields, "夹具评审输入")
    core.require(doc.get("schema") == SCHEMA, f"夹具评审输入须明确 schema {SCHEMA}")
    gate = []
    if doc.get("fit_mode") != "insertion_clearance":
        gate.append("INSERTION_MODE_NOT_REVIEWED")
    binding = doc.get("primary_report_canonical_sha256")
    core.require(binding is None or (isinstance(binding, str) and re.fullmatch(r"[0-9a-f]{64}", binding)),
                 "主报告摘要须为小写 SHA-256")
    if binding != digest:
        gate.append("REVIEW_NOT_BOUND_TO_REPORT")
    review = value_dict(doc.get("review"),
                        ("approved_for_analysis", "reviewed_by", "review_reference", "data_kind"), "review")
    if not explicit(review.get("approved_for_analysis"), "approved_for_analysis"):
        gate.append("ANALYSIS_NOT_APPROVED")
    for k in ("reviewed_by", "review_reference"):
        if not supplied_text(review.get(k), k):
            gate.append("MISSING_" + k.upper())
    kind = review.get("data_kind")
    core.require(kind is None or kind in ("synthetic", "engineering"), "data_kind 须为 synthetic 或 engineering")
    if kind is None:
        gate.append("MISSING_DATA_KIND")

    registration = value_dict(doc.get("registration"), ("mode", "verified", "worst_case_radial_error_mm"),
                              "registration")
    mode = registration.get("mode")
    core.require(mode is None or mode in MODES, "未支持的安装坐标模式")
    confirmed = explicit(registration.get("verified"), "registration.verified")
    radial = registration.get("worst_case_radial_error_mm")
    if not mode or not confirmed:
        gate.append("REGISTRATION_NOT_REVIEWED")
    if not number(radial, "定位最大径向误差"):
        gate.append("MISSING_REGISTRATION_BOUND")

    layout = doc.get("pins")
    if layout is None:
        layout = []
    core.require(isinstance(layout, list) and len(layout) <= 100000, "pins 须是不超过 100000 条的数组")
    by_key = {}
    for r in layout:
        row = value_dict(r, ("key", *DIMENSIONS, "evidence_reference"), "针位记录")
        key = row.get("key")
        core.require(isinstance(key, str) and bool(re.fullmatch(r"[A-Za-z0-9_+\-]{1,64}\.[A-Za-z0-9_+\-]{1,64}", key)),
                     "针位必须写清位号.针号（不能推测或留空）")
        core.unique(by_key, key, row, "针位")
        for i, d in enumerate(DIMENSIONS):
            number(row.get(d), d, positive=i < 2)
        supplied_text(row.get("evidence_reference"), "evidence_reference")
    extras = sorted(by_key.keys() - keys)
    if extras:
        gate.append("UNSELECTED_JIG_PINS")
    return review, registration, by_key, gate, extras


def present(x):
    # Full precision determines the verdict; round only the evidence display.
    return None if x is None else round(x, 10)


REPAIR = {
    "POSITION": "当前报告的注册位置超容差。复核连接器/定位基准，再出新治具图。",
    "WRONG_PIN": "存在错误针位落点候选。暂停当前针位映射并逐项核查。",
    "REMOTE": "声明远端成员发生改变。暂停沿用原映射，按图纸及实际电测逐针核对。",
}
REVIEW = {
    "NET": "网名发生变化；确认是否仅为更名，复核实际连接，不能按名称直接放行。",
    "DIAMETER": "CAD 标称孔径改变。复核成品孔上下限及实际匹配，不以名义 CAD 孔径替代。",
    "PART": "器件标识不同，需核对器件和装配版本。",
    "BOM": "装配声明变化，核对实际装配。",
    "BOM_EXCLUDED": "存在非装配项，确认该针位实际安装状态。",
    "NO_BOM": "补查实际 BOM 与装配状态。",
    "NO_NET": "补查声明网络，不能把空白当成同一网络。",
    "NO_REMOTE": "补查声明远端和实际连通；几何相符不能补齐网络证据。",
    "NO_PART": "补查器件标识。",
    "AMBIGUOUS_LANDING": "至少两个候选落点。必须复核标识与真实工装导向。",
}


def evaluate_pin(pin, jig, registration, gate):
    diag, unknown = list(pin["issues"]), list(pin["holds"])
    incompatible = [p for p in diag if p in REPAIR]
    hold = [p for p in diag if p not in REPAIR] + unknown
    actions = [REPAIR[r] if r in REPAIR else REVIEW.get(r, "复核主报告的未识别证据类别。")
               for r in diag + unknown]
    old, new = pin["old"], pin["new"]
    hole = new["hole_mm"]
    raw_move = math.dist(old["xy_mm"], new["xy_mm"])
    mismatch = None
    clearance, taken, headroom = None, None, None
    missing = [d for d in (*DIMENSIONS, "evidence_reference") if not jig or jig.get(d) in (None, "")]
    if missing:
        hold.append("MISSING_JIG_PIN_BOUNDS")
        actions.append("补齐本针的审核数据和证据编号后再算余量。")
    if gate:
        hold.append("REVIEW_GATE_CLOSED")
        actions.append("先解除全局审核阻塞；此针不计算夹具余量。")
    if not missing and not gate:
        mismatch = raw_move if registration["mode"] == "fixed_common_frame" else pin["error_mm"]
        if jig["new_finished_hole_min_mm"] > hole + EPS:
            hold.append("FINISHED_HOLE_BOUND_EXCEEDS_CAD_NOMINAL")
            actions.append("审核下界大于 CAD 标称孔径；先核对制孔版本、单位与测量依据。")
        else:
            clearance = (min(hole, jig["new_finished_hole_min_mm"]) - jig["probe_max_diameter_mm"]) / 2
            taken = mismatch + registration["worst_case_radial_error_mm"] + jig["local_worst_case_radial_error_mm"]
            headroom = clearance - taken - jig["minimum_radial_margin_mm"]
            if headroom < -EPS:
                incompatible.append("NEGATIVE_RADIAL_HEADROOM")
                actions.append("最坏余量不足。停止沿用当前假设，重新核定定位、孔径与探针公差。")
            elif headroom <= EPS:
                hold.append("NO_POSITIVE_HEADROOM")
                actions.append("计算值在临界边界，没有可确认的额外余量，需实样验证并留出余量。")
    if incompatible:
        outcome = "REWORK"
    elif hold or headroom is None:
        outcome = "HOLD"
    else:
        outcome = "GEOMETRY_CANDIDATE"
        actions.append("只列为几何候选。下一步做实物基准核对、试插与电气检查。")
    return {
        "key": pin["key"], "status": outcome, "reasons": list(dict.fromkeys(incompatible + hold)),
        "actions": list(dict.fromkeys(actions)), "missing_fields": missing,
        "geometric_headroom_mm": present(headroom), "available_radial_clearance_mm": present(clearance),
        "consumed_radial_clearance_mm": present(taken), "required_radial_margin_mm": jig.get("minimum_radial_margin_mm"),
        "registered_center_residual_mm": pin["error_mm"], "absolute_old_new_shift_mm": present(raw_move),
        "applied_center_mismatch_mm": present(mismatch), "cad_nominal_hole_mm": hole,
        "evidence": {"old_xy_mm": old["xy_mm"], "new_xy_mm": new["xy_mm"],
                     "projected_old_xy_mm": pin["predicted_mm"], "old_net_declared": old["net"],
                     "new_net_declared": new["net"], "old_declared_remote": sorted(old["remote"]),
                     "new_declared_remote": sorted(new["remote"]), "landing_candidates": pin["landing"],
                     "old_cad_lines": old["source"], "new_cad_lines": new["source"],
                     "reviewed_pin_input": jig, "report_issues": diag, "report_holds": unknown},
    }


def decision(report, review_doc, digest):
    keys = {p["key"] for p in report["pins"]}
    review, registration, working, stops, extras = read_review(review_doc, digest, keys)
    rows = [evaluate_pin(p, working.get(p["key"], {}), registration, stops) for p in report["pins"]]
    by_status = {s: sum(p["status"] == s for p in rows) for s in ("REWORK", "HOLD", "GEOMETRY_CANDIDATE")}
    calculated = [x for x in rows if x["geometric_headroom_mm"] is not None]
    worst = min(calculated, default=None, key=lambda p: (p["geometric_headroom_mm"], p["key"]))
    all_numeric = bool(rows) and len(calculated) == len(rows)
    outcome = ("HOLD" if stops else "REWORK" if by_status["REWORK"] else
               "HOLD" if by_status["HOLD"] or report["status"] != "PASS" or not all_numeric else "GEOMETRY_CANDIDATE")
    actions = {
        "HOLD": "暂停复用评审。先补齐审核阻塞项；报告中的已有冲突仍需逐项处理。",
        "REWORK": "不能按当前图纸和输入沿用原治具。改前先确认不兼容针位及根因，修改后重跑。",
        "GEOMETRY_CANDIDATE": "仅列入几何候选。先做真实基准和装夹核对，再做实样试插、接触及电气验证。",
    }
    return dict(schema=OUTPUT, scope=SCOPE, status=outcome, production_signoff=False,
                recommendation=actions[outcome], stop_reasons=stops, primary_report_status=report["status"],
                primary_report_canonical_sha256=digest,
                review=review, registration=registration, fit_mode=review_doc.get("fit_mode"), undeclared_jig_pins=extras,
                summary=dict(**by_status, evaluated_points=len(calculated), total_points=len(rows),
                             worst_complete_headroom_mm=worst["geometric_headroom_mm"] if all_numeric else None,
                             worst_evaluated_point=({k: worst[k] for k in ("key", "geometric_headroom_mm")} if worst else None)),
                points=rows)


def evaluate(args):
    projects = core.Snapshot(args.old), core.Snapshot(args.new)
    report_path = Path(args.report).expanduser()
    review_path = Path(args.reviewed_jig).expanduser()
    report_bytes = core.read(report_path)
    old = core.obj(core.decode(report_bytes), "主报告")
    core.require(old.get("schema") == core.VERSION, "主报告版本不匹配")
    replay = core.audit(*projects, **core.obj(old.get("parameters"), "主报告参数"))
    canonical = core.canonical(replay)
    core.require(canonical == core.canonical(old), "主报告复验失败：输入工程变化或证据被修改")
    review_bytes = core.read(review_path)
    core.require(len(review_bytes) <= 8 * 1024 * 1024, "夹具审核文件超过 8 MiB")
    out = decision(replay, core.decode(review_bytes), hashlib.sha256(canonical).hexdigest())
    out["review_data_sha256"] = hashlib.sha256(review_bytes).hexdigest()
    for p in projects:
        p.recheck()
    core.require(core.read(report_path) == report_bytes and core.read(review_path) == review_bytes, "输入在复算中变化")
    if args.output:
        core.save(args.output, core.canonical(out)+b"\n", projects, ".json")
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("check", allow_abbrev=False)
    check.add_argument("report", help="上一版 compare 的 JSON 主报告（不改写）")
    check.add_argument("old", help="原工程目录或 eprj3")
    check.add_argument("new", help="新工程目录或 eprj3")
    check.add_argument("reviewed_jig", help="明确绑定主报告并提供审核字段的 JSON")
    check.add_argument("--output", help="工程外独立的新 JSON 文件，不覆盖")
    args = parser.parse_args()
    try:
        print(core.canonical(evaluate(args)).decode("utf-8"))
        return 0
    except (ValueError, TypeError, OSError, OverflowError, RecursionError, KeyError) as exc:
        print(json.dumps({"status":"ERROR", "production_signoff":False, "error":str(exc)}, ensure_ascii=True))
        return 2


if __name__ == "__main__":
    sys.exit(main())
