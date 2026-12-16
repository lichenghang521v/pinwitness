#!/usr/bin/env python3
"""Generate original controlled math cases for PinWitness; not CAD design files.

No client, cloud account or third-party sample required.  Coordinates are mil.
These data describe five imaginary probes and one remote device. They are not
a routed board, production model, licensed component library, or measurements.
"""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

CASES = {
    "baseline": "基准｜H1 两孔定位；H2 三孔检测；R1 五端与五孔一一对应",
    "aligned": "刚体运动｜全部绕原点逆时针转 37°，再平移 (721, -317) mil",
    "shift": "局部位移｜H2 向右移动 100 mil，网名和声明端点不变",
    "relabel": "网名变化｜H2.3 和 R1.5 保持对应，只改信号名称",
    "rewire": "端点变化｜H2 的网名与位置未变，交换 R1.3 和 R1.5 声明",
    "missing": "证据不足｜R1.4 的焊盘网络明确为空，H2.2 无声明远端",
    "unknown": "远端缺证｜撤去 R1.4 的网络声明",
    "stretch": "节距变化｜H2 间距 100 → 125 mil，无法靠整板平移或旋转复原",
    "bottom": "不支持｜H2 改到底层，不应给出通过结论",
}
NETS = ("REG_A", "REG_B", "SIGNAL_L", "SIGNAL_M", "SIGNAL_R")


def enc(x):
    return json.dumps(x, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def board(case="baseline", *, rotation=None, translation=None, dx=None, pitch=None):
    """Return new list of (header, payload) pairs; tests may perturb a copy."""
    if case not in CASES:
        raise ValueError(case)
    if rotation is None:
        rotation = 37 if case == "aligned" else 0
    if translation is None:
        translation = (721, -317) if case == "aligned" else (0, 0)
    if dx is None:
        dx = 100 if case == "shift" else 0
    if pitch is None:
        pitch = 125 if case == "stretch" else 100
    rows = []

    # Minimal neutral drafting/style defaults. These are dummy values for
    # record-stream validation, not tolerances or fabrication recommendations.
    defaults = {
        "META": dict(parent="", source="", zIndex=0),
        "NET": dict(netType=None, specialColor=None, retLine=True, differentialName=None,
                    isPositiveNet=False, equalLengthGroupName=None),
        "PAD_NET": dict(padLen=0),
        "COMPONENT": dict(groupId=0, locked=False, zIndex=0, footprintPrimitives=[]),
        "CANVAS": dict(gridXSize=5, gridYSize=5, snapXSize=5, snapYSize=5, originX=0, originY=0,
                       gridType="OUTLETS", multiGridType="NONE", highlightValue=0.5, layerBrightness=1),
        "ATTR": dict(groupId=0, layerId=3, x=0, y=0, keyVisible=False, valueVisible=False,
                     zIndex=0, angle=0, strokeWidth=5, mirror=False, fontFamily="default",
                     fontSize=32, bold=False, italic=False, expansion=0, reverse=False,
                     locked=False, origin="LEFT_BOTTOM"),
        "PAD": dict(groupId=0, zIndex=0, locked=False, padType="NORMAL",
                    padLen=0, padOffsetX=0, padOffsetY=0, specialPad=[], netName="", padAngle=0,
                    relativeAngle=None, topSolderExpansion=None, bottomSolderExpansion=None,
                    topPasteExpansion=None, bottomPasteExpansion=None, connectMode=None,
                    spokeSpace=None, spokeWidth=None, spokeAngle=None),
    }


    def atom(kind, data, ident=None):
        head = dict(type=kind, ticket=len(rows) + 1)
        if ident is not None:
            head["id"] = ident
        rows.append((head, {**defaults.get(kind, {}), **data}))

    # Two fiducial-like header pins, a separate changeable three-pin strip
    # and the five distinct *remote* pins. No measured CAD or vendor parts.
    parts = [
        ("H1", "a", 0, 0, 360, (0, 1)),
        ("H2", "b", 85 + dx, 240, pitch, (2, 3, 4)),
        ("R1", "c", 60, -285, 140, (0, 1, 4, 3, 2) if case == "rewire" else range(5)),
    ]
    names = list(NETS)
    if case == "relabel":
        names[4] = "RENAMED"
    for ref, code, _, _, step, pins in parts:
        atom("DOCHEAD", dict(docType="FOOTPRINT", uuid="f" + code))
        atom("META", dict(title="SYNTH-" + code, tags=[], description="Synthetic test only"), "META")
        atom("CANVAS", dict(unit="mil"), "CANVAS")
        for n in range(1, 1 + len(pins)):
            atom("PAD", dict(num=str(n), centerX=(n - 1) * step, centerY=0,
                             layerId=12, hole=dict(holeType="ROUND", width=40, height=40),
                             plated=True, defaultPad=dict(padType="ROUND", width=60, height=60)),
                 "p" + str(n))
    atom("DOCHEAD", dict(docType="PCB", uuid="d001"))
    atom("META", dict(title="PCB1", board=""), "META")
    atom("CANVAS", dict(unit="mil", originX=0, originY=0), "CANVAS")
    if case == "missing":
        atom("NET", {}, enc(["NET", ""]))
    for name in names:
        atom("NET", {}, enc(["NET", name]))
    cs, sn = math.cos(math.radians(rotation)), math.sin(math.radians(rotation))
    for ref, code, x, y, _, pins in parts:
        props = {"Add into BOM": "yes", "Manufacturer Part": "MATH-" + code.upper()}
        atom("COMPONENT", dict(layerId=2 if case == "bottom" and ref == "H2" else 1,
                               x=cs*x - sn*y + translation[0],
                               y=sn*x + cs*y + translation[1], angle=rotation, attrs=props), code)
        for key, value in (("Footprint", "f" + code), ("Designator", ref)):
            atom("ATTR", dict(parentId=code, key=key, value=value), code + "-" + key)
        for n, k in enumerate(pins, 1):
            if case == "unknown" and ref == "R1" and n == 4:
                continue
            assigned = "" if case == "missing" and ref == "R1" and n == 4 else names[k]
            atom("PAD_NET", dict(padNet=assigned), enc(["PAD_NET", code, str(n), "p" + str(n)]))
    return rows


def write_case(folder, rows):
    """Exclusively create a mock source tree. Do not overwrite input files."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=False)
    (folder / "pcb").mkdir()
    meta = dict(uuid="d001", title="PCB1", board="")
    (folder / "synthetic.eprj3").write_text(enc(dict(profile=dict(pcbs={"d001": meta}))) + "\n",
                                             encoding="utf-8")
    stream = "".join(enc(h) + "||" + enc(p) + "|\n" for h, p in rows)
    (folder / "pcb/PCB1.epcb2").write_text(stream, encoding="utf-8")


def main():
    cmd = argparse.ArgumentParser(description=__doc__)
    cmd.add_argument("directory", type=Path, help="fresh output directory (must not exist)")
    out = cmd.parse_args().directory
    out.mkdir(parents=True, exist_ok=False)
    for name in CASES:
        write_case(out / name, board(name))
    (out / "CASES.txt").write_text(
        "原创合成数学算例。非厂商项目、非真实布线、非实测或生产资料。\n"
        "H1.1,H1.2 双基准。仅考察 H1,H2。单位 mil；1 mil = 0.0254 mm。\n"
        + "".join(f"{name:10}  {desc}\n" for name, desc in CASES.items()), encoding="utf-8")
    print("合成数学算例：", out)


if __name__ == "__main__":
    main()
