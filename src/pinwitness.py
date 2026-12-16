#!/usr/bin/env python3
"""针证 / PinWitness: offline, read-only .eprj3 jig review. Python 3.9+."""
import argparse
from collections import defaultdict
import hashlib
import itertools
import json
import math
import os
from pathlib import Path
import re
import sys
import unicodedata

VERSION = "pinwitness/2.0.0"
MIL = 0.0254
LIMIT = 64 * 1024 * 1024
EPS = 1e-9
SCOPE = "仅比对选定顶层非镜像镀通圆孔和 PCB 网表记录。非铜连通、BOM 实装、工装复用或投产签核。"


class Invalid(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise Invalid(message)


def string(v, field):
    require(isinstance(v, str) and v.strip() and v.strip() == v and len(v) <= 512
            and all(ch.isprintable() for ch in v), f"{field} 缺失或非法")
    return v


def number(v, field):
    require(type(v) in (int, float) and -1e8 < v < 1e8, f"{field} 不是有限有效数值")
    return float(v)


def obj(v, field):
    require(isinstance(v, dict), f"{field} 应为对象")
    return v


def unique(table, key, value, label):
    require(key not in table, f"{label} 重复")
    table[key] = value


def pairs(entries):
    out = {}
    for k, v in entries:
        unique(out, k, v, "JSON 键")
    return out


def reject_constant(_):
    raise Invalid("JSON 非有限数字")


def decode(data):
    return json.loads(data, object_pairs_hook=pairs, parse_constant=reject_constant)


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False,
                      separators=(",", ":")).encode("utf-8")


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def read(path):
    require(not path.is_symlink() and path.is_file(), "文件不存在、不是普通文件或为符号链接")
    with path.open("rb") as f:
        data = f.read(LIMIT + 1)
    require(0 < len(data) <= LIMIT, "空文件或超过单文件 64 MiB 上限")
    return data


def token(text):
    return unicodedata.normalize("NFC", text).casefold()


def inventory(directory, ext):
    result = {}
    for p in directory.iterdir():
        if p.suffix.casefold() == ext:
            require(p.is_file() and not p.is_symlink(), f"不接受符号链接或非普通 {ext} 文件")
            unique(result, token(p.stem), p, f"{ext} 文件名")
    return result


class Snapshot:
    """Bind the exact index and every board file. Never follow filenames from JSON."""
    def __init__(self, path):
        path = Path(path).expanduser()
        require(not path.is_symlink(), "不接受符号链接输入")
        self.root = (path if path.is_dir() else path.parent).resolve(strict=True)
        indices = inventory(self.root, ".eprj3")
        require(len(indices) == 1, "工程根目录必须恰有一个 .eprj3 索引")
        self.index = next(iter(indices.values()))
        require(path.is_dir() or self.index == path.resolve(strict=True), "不是该工程的 .eprj3 索引")
        folder = self.root / "pcb"
        require(folder.is_dir() and not folder.is_symlink(), "缺少普通 pcb 目录")
        self.files = inventory(folder, ".epcb2")
        raw = read(self.index)
        self.index_hash = digest(raw)
        index = obj(decode(raw), "工程索引")
        profile = obj(index.get("profile"), "profile")
        boards = obj(profile.get("pcbs"), "profile.pcbs")
        require(0 < len(boards) <= 128, "索引板图数量不在 1 至 128 内")
        self.boards = {}
        self.hashes = {}
        seen = set()
        total = 0
        for uid, spec in boards.items():
            spec = obj(spec, "PCB 索引")
            require(string(uid, "PCB UUID") == spec.get("uuid"), "PCB 索引键与 UUID 不符")
            name = string(spec.get("title"), "PCB 标题")
            key = token(name)
            require(key not in seen and key in self.files, "板名重复或板文件缺失")
            seen.add(key)
            file = self.files[key]
            require(unicodedata.normalize("NFC", name) == unicodedata.normalize("NFC", file.stem),
                    "文件名与板名大小写不符")
            board = spec.get("board", "")
            require(isinstance(board, str), "无效板组标识")
            if board:
                owner = obj(obj(profile.get("boards"), "profile.boards").get(board), "board")
                require(owner.get("uuid") == board, "板组引用失配")
            self.boards[name] = (uid, board, file)
            data = read(file)
            total += len(data)
            require(total <= 256 * 1024 * 1024, "全工程 PCB 文件超过 256 MiB")
            self.hashes[name] = digest(data)
            # Reject misdirected copies even in unselected board slots.
            headers, metas, section = [], [], None
            for line, section, ident, kind, rid, payload in records(data):
                if section == "PCB" and kind == "DOCHEAD":
                    headers.append(ident)
                if section == "PCB" and kind == "META":
                    metas.append((payload.get("title"), payload.get("board", "")))
            require(headers == [uid] and metas == [(name, board)], "PCB 文档头、标题或板组与索引不符")
        require(set(self.files) == seen, "发现索引外的 PCB 文件")

    def source(self, name):
        require(name in self.boards, "未指定有效板名，请先执行 list")
        return {"board": name, "uuid": self.boards[name][0], "index_sha256": self.index_hash,
                "pcb_sha256": self.hashes[name], "snapshot_sha256": digest(canonical(self.hashes))}

    def data(self, name):
        self.source(name)
        raw = read(self.boards[name][2])
        require(digest(raw) == self.hashes[name], "读入时板图已变化，请使用静止副本")
        return raw

    def recheck(self):
        require(inventory(self.root, ".eprj3") == {token(self.index.stem): self.index}
                and not (self.root / "pcb").is_symlink()
                and inventory(self.root / "pcb", ".epcb2") == self.files
                and digest(read(self.index)) == self.index_hash, "核查期间工程发生变化")
        for name in self.boards:
            self.data(name)


def records(raw):
    # Real exported snapshots sometimes omit the final delimiter at EOF.
    section = uid = None
    docs = set()
    lines = raw.decode("utf-8-sig").rstrip("\r\n").split("\n")
    for i, row in enumerate(lines, 1):
        row = row.removesuffix("\r")
        require(row.endswith("|") or i == len(lines), f"第 {i} 行缺记录分隔符")
        header, sep, body = row.removesuffix("|").partition("||")
        require(sep, f"第 {i} 行缺 ||")
        try:
            h = obj(decode(header), "记录头")
            kind = string(h.get("type"), "type")
            # PCB2 in the public corpus includes an empty style-only RULE_SELECTOR.
            payload = {} if not body and kind == "RULE_SELECTOR" else obj(decode(body), "载荷")
        except ValueError as exc:
            raise Invalid(f"第 {i} 行无效：{exc}") from exc
        if kind == "DOCHEAD":
            section = string(payload.get("docType"), "docType")
            uid = string(payload.get("uuid"), "DOCHEAD UUID")
            require((section, uid) not in docs, f"第 {i} 行重复文档")
            docs.add((section, uid))
        require(section, f"第 {i} 行缺 DOCHEAD")
        yield i, section, uid, kind, h.get("id"), payload


def identity(raw, kind, n):
    parts = decode(raw) if isinstance(raw, str) else raw
    require(isinstance(parts, list) and len(parts) == n and parts[0] == kind
            and all(isinstance(x, str) for x in parts), f"{kind} 标识无效")
    return parts[1:]


def pin_label(value, label):
    value = string(value, label)
    require(re.fullmatch(r"[A-Za-z0-9_+\-]+", value), f"{label} 仅支持字母数字及 _+-")
    return value


def mm(v):
    return round(v * MIL, 10)


def rotate(pt, angle):
    x, y = pt
    c, s = math.cos(angle), math.sin(angle)
    return x*c - y*s, x*s + y*c


def rounded(pair):
    return [round(x, 10) for x in pair]


def member(unit, pin, pad, copies):
    # Physical duplicates on unselected multi-pad shields are counted separately.
    suffix = f"@{pad}" if copies > 1 else ""
    return f"{unit}.{pin}{suffix}"


def supported(comp, pad):
    if comp.get("layerId") != 1 or type(comp.get("layerId")) is not int:
        return False
    if any(o.get(k) for o in (comp, pad) for k in ("mirror", "mirrored", "isMirror", "flip", "isFlipped")):
        return False
    hole = pad.get("hole")
    if (not isinstance(hole, dict) or pad.get("layerId") != 12 or pad.get("plated") is not True
            or hole.get("holeType") != "ROUND" or pad.get("padType", "NORMAL") != "NORMAL"
            or pad.get("specialPad") or hole.get("offsetX") or hole.get("offsetY")):
        return False
    w = number(hole.get("width"), "孔径")
    return (w > 0 and w == number(hole.get("height"), "孔高") and
            not any(pad.get(k) for k in ("padOffsetX", "padOffsetY", "holeOffsetX", "holeOffsetY")))


def read_board(data):
    fps = defaultdict(dict)
    devices, comps, attrs, maps, nets = {}, {}, defaultdict(dict), {}, {}
    canvases, field_ids = [], set()
    for line, doc, uid, kind, rid, body in records(data):
        if doc == "FOOTPRINT" and kind == "PAD":
            unique(fps[uid], string(rid, "PAD ID"), (body, line), "封装焊盘")
        if doc == "DEVICE" and kind == "META":
            unique(devices, uid, obj(body.get("attributes", {}), "器件属性"), "器件定义")
        if doc != "PCB":
            continue
        if kind == "CANVAS":
            canvases.append(body.get("unit"))
        elif kind == "PAD":
            raise Invalid("暂不支持板级独立 PAD，无法核实所有落点")
        elif kind == "COMPONENT":
            require(not body.get("pinSwap"), "暂不支持针脚交换")
            primitives = body.get("footprintPrimitives")
            require(primitives is None or isinstance(primitives, bool) or primitives in ([], {}),
                    "不支持封装图元覆写")
            require(not any(body.get(k) for k in ("pads", "padOverrides", "customPads", "padOverride")),
                    "不支持自定义焊盘覆写")
            # LCEDA snapshots can store empty pin class descriptors even with swap disabled.
            for desc in obj(body.get("pinSwapInfo", {}), "pinSwapInfo").values():
                require(isinstance(desc, dict) and set(desc) <= {"pinClass", "differentialPairClass"}
                        and all(v == "" for v in desc.values()), "无法确认针脚交换描述")
            unique(comps, string(rid, "元件 ID"), (body, line), "元件 ID")
        elif kind == "ATTR":
            if rid is not None:
                ident = string(rid, "ATTR ID")
                require(ident not in field_ids, "重复 ATTR ID")
                field_ids.add(ident)
            owner = string(body.get("parentId"), "属性所属元件")
            unique(attrs[owner], string(body.get("key"), "属性名"), body.get("value"), "元件属性")
        elif kind == "NET":
            net, = identity(rid, kind, 2)
            if net:
                string(net, "NET")
            unique(nets, net, line, "NET")
        elif kind == "PAD_NET":
            cid, num, pid = identity(rid, kind, 4)
            net = body.get("padNet")
            require(isinstance(net, str), f"第 {line} 行 PAD_NET 缺网名")
            unique(maps, (cid, pid), (num, net, line), "PAD_NET 映射")
    require(canvases == ["mil"], "仅支持明确标注 mil 的单一 CANVAS")
    require(comps and maps and nets, "缺少器件、网络或焊盘映射")
    require(set(attrs) <= comps.keys(), "孤立属性未绑定至元件")
    addresses, endpoints = {}, defaultdict(dict)
    used, refs = set(), set()
    for cid, (comp, cline) in comps.items():
        direct = obj(comp.get("attrs", {}), "元件内联属性")
        attached = attrs[cid]
        require(all(direct[k] == attached[k] for k in direct.keys() & attached.keys()),
                f"第 {cline} 行内联属性与 ATTR 冲突")
        overrides = {**direct, **attached}
        device = overrides.get("Device")
        require(not device or device in devices, f"第 {cline} 行器件定义不存在")
        fields = {**devices.get(device, {}), **overrides}
        ref = pin_label(fields.get("Designator"), "位号")
        require(token(ref) not in refs, f"重复位号 {ref}")
        refs.add(token(ref))
        fp = fields.get("Footprint")
        require(fp in fps and fps[fp], f"{ref} 封装焊盘不存在")
        bynum = defaultdict(list)
        for pid, (p, pline) in fps[fp].items():
            num = pin_label(p.get("num"), "针号")
            require((cid, pid) in maps, f"{ref}.{num} 缺少 PAD_NET")
            pnum, net, nline = maps[cid, pid]
            require(num == pnum and net in nets, f"第 {nline} 行针号或 NET 引用失配")
            used.add((cid, pid))
            bynum[num].append((pid, p, pline, net, nline))
        chosen = {}
        for num, hits in bynum.items():
            require(len({h[3] for h in hits}) == 1, f"{ref}.{num} 同号多焊盘网名冲突")
            for pid, p, pline, net, nline in hits:
                name = member(ref, num, pid, len(hits))
                endpoints[net][name] = nline
                if len(hits) != 1 or not supported(comp, p):
                    continue
                x = number(comp.get("x"), "X")
                y = number(comp.get("y"), "Y")
                angle = math.radians(number(comp.get("angle"), "旋转角"))
                dx, dy = rotate((number(p.get("centerX"), "焊盘 X"),
                                 number(p.get("centerY"), "焊盘 Y")), angle)
                part = {k: string(fields[k], k) for k in ("Supplier Part", "Manufacturer Part")
                        if fields.get(k)}
                bom = fields.get("Add into BOM")
                chosen[name] = {
                    "xy_mm": [mm(x+dx), mm(y+dy)], "hole_mm": mm(p["hole"]["width"]),
                    "net": net, "part": part, "bom": bom if bom in ("yes", "no") else "unknown",
                    "source": {"component": cline, "pad": pline, "pad_net": nline, "net": nets[net]},
                }
        addresses[ref] = {"count": len(fps[fp]), "pads": chosen}
    require(used == maps.keys(), "存在未绑定有效焊盘的 PAD_NET")
    return addresses, endpoints


def selection(board, refs):
    addresses, endpoints = board
    result = {}
    for ref in refs:
        require(ref in addresses, f"{ref} 未找到，无法覆盖全部指定针")
        entry = addresses[ref]
        require(entry["count"] == len(entry["pads"]), f"{ref} 存在同号多焊盘或不支持的孔形、层、偏移、镜像")
        for key, row in entry["pads"].items():
            net = row["net"]
            remote = {k: line for k, line in endpoints[net].items()
                      if net and k.split(".", 1)[0] != ref}
            result[key] = {**row, "remote": remote}
    require(2 <= len(result) <= 256, "一次核查支持 2–256 针")
    return result


def split_names(text, count=None):
    values = string(text, "选项").split(",")
    require(all(v and v.strip() == v for v in values) and len(set(values)) == len(values),
            "位号或基准为空、含空格或重复")
    require(count is None or len(values) == count, f"应当指定 {count} 个基准")
    return values


def frame(old, new, anchors):
    """Least-squares rigid transform of two correspondences, without scaling."""
    def line(pins):
        a, b = (pins[key]["xy_mm"] for key in anchors)
        length = math.dist(a, b)
        require(length > EPS, "定位基准重合")
        return (math.atan2(b[1]-a[1], b[0]-a[0]), [(a[0]+b[0])/2, (a[1]+b[1])/2], length)
    a, p, len1 = line(old)
    b, q, len2 = line(new)
    theta = math.atan2(math.sin(b-a), math.cos(b-a))
    x, y = rotate(p, theta)
    tx, ty = q[0]-x, q[1]-y

    def project(pt):
        x, y = rotate(pt, theta)
        return x+tx, y+ty
    return project, {"rotation_deg": round(math.degrees(theta), 10),
                     "translation_mm": rounded((tx, ty)), "anchor_span_mm": rounded((len1, len2)),
                     "anchor_residual_mm": round(abs(len1-len2)/2, 10)}


def obstruction(old, new, tol):
    """Pack disjoint cliques. Each pair conflicts by the reverse triangle inequality."""
    keys = list(old)
    neighbors = {k: set() for k in keys}
    for a, b in itertools.combinations(keys, 2):
        d1 = math.dist(old[a]["xy_mm"], old[b]["xy_mm"])
        d2 = math.dist(new[a]["xy_mm"], new[b]["xy_mm"])
        if abs(d1-d2) > 2*tol + 4*EPS:
            neighbors[a].add(b)
            neighbors[b].add(a)
    # Disjoint groups suffice for a sound lower bound, not an optimum certificate.
    packs = []
    for reverse in (False, True):
        pairs = sorted(keys, key=lambda k: (len(neighbors[k]), k), reverse=reverse)
        groups, used = [], set()
        for first in pairs:
            if first in used:
                continue
            group = [first]
            candidates = neighbors[first] - used
            for other in pairs:
                if other in candidates:
                    group.append(other)
                    candidates &= neighbors[other]
            if len(group) > 1:
                used.update(group)
                groups.append({"keys": group, "min_lost": len(group)-1,
                               "edges": [{"pair": [a,b],
                                          "before_mm": round(math.dist(old[a]["xy_mm"], old[b]["xy_mm"]), 10),
                                          "after_mm": round(math.dist(new[a]["xy_mm"], new[b]["xy_mm"]), 10)}
                                         for a,b in itertools.combinations(group, 2)]})
        packs.append((sum(g["min_lost"] for g in groups), groups))
    return max(packs, key=lambda p: p[0])


def best_pair(old, new, tol, anchors):
    """Small-board what-if: optimize over actual pin pairs, not general rigid transforms."""
    if len(old) > 96:
        return {"tested": 0, "reason": "超过 96 针，仅核查指定基准及距离证据"}
    best = None
    count = 0
    for a, b in itertools.combinations(sorted(old), 2):
        try:
            project, trans = frame(old, new, [a,b])
        except Invalid:
            continue
        if trans["anchor_residual_mm"] > tol+EPS:
            continue
        count += 1
        err = [math.dist(project(p["xy_mm"]), new[k]["xy_mm"]) for k, p in old.items()]
        score = (sum(e > tol+EPS for e in err), round(sum(e*e for e in err), 8),
                 0 if {a,b} == set(anchors) else 1, a, b)
        if best is None or score < best:
            best = score
    if not best:
        return {"tested": count, "reason": "没有能在容差内同时定位的基准对"}
    return {"tested": count, "anchors": list(best[-2:]), "mismatches": best[0]}


def status(issues, holds):
    return "FAIL" if issues else "HOLD" if holds else "PASS"


def audit(s1, s2, old_board, new_board, refs, anchors, tol_mm):
    source = [s1.source(old_board), s2.source(new_board)]
    chosen = split_names(refs)
    keys = split_names(anchors, 2)
    tol = number(tol_mm, "容差")
    require(0 < tol <= 100, "容差必须大于 0 且不超过 100 mm")
    old = selection(read_board(s1.data(old_board)), chosen)
    b2 = read_board(s2.data(new_board))
    new = selection(b2, chosen)
    require(old.keys() == new.keys(), "新旧针号集合不同，禁止静默忽略或补齐")
    require(all(k in old for k in keys), "基准不在指定针组")
    project, transform = frame(old, new, keys)
    landable = {k: p for dev in b2[0].values() for k,p in dev["pads"].items()}
    require(len(landable)*len(old) <= 2000000, "落点评估超出规模限制，请缩小选区")
    pins = []
    for key, prev in old.items():
        cur = new[key]
        target = project(prev["xy_mm"])
        error = math.dist(target, cur["xy_mm"])
        landing = sorted(k for k, p in landable.items() if math.dist(target, p["xy_mm"]) <= tol+EPS)
        issues, holds = [], []
        if error > tol+EPS:
            issues.append("POSITION")
        if landing and key not in landing:
            issues.append("WRONG_PIN")
        if len(landing) > 1:
            holds.append("AMBIGUOUS_LANDING")
        if prev["hole_mm"] != cur["hole_mm"]:
            issues.append("DIAMETER")
        if not prev["net"] or not cur["net"]:
            holds.append("NO_NET")
        elif prev["net"] != cur["net"]:
            issues.append("NET")
        if not prev["remote"] or not cur["remote"]:
            holds.append("NO_REMOTE")
        elif prev["remote"].keys() != cur["remote"].keys():
            issues.append("REMOTE")
        if not prev["part"] or not cur["part"]:
            holds.append("NO_PART")
        elif prev["part"] != cur["part"]:
            issues.append("PART")
        if "unknown" in (prev["bom"], cur["bom"]):
            holds.append("NO_BOM")
        elif prev["bom"] != cur["bom"]:
            issues.append("BOM")
        if "no" in (prev["bom"], cur["bom"]):
            holds.append("BOM_EXCLUDED")
        pins.append({"key": key, "old": prev, "new": cur, "predicted_mm": rounded(target),
                     "error_mm": round(error, 10), "landing": landing, "issues": issues, "holds": holds,
                     "status": status(issues, holds)})
    lower, groups = obstruction(old, new, tol)
    alt = best_pair(old, new, tol, keys)

    def count(code):
        return sum(code in row["issues"] for row in pins)
    fails = sum(bool(p["issues"]) for p in pins)
    uncertain = sum(bool(p["holds"]) for p in pins)
    return {
        "schema": VERSION, "scope": SCOPE, "status": status(fails, uncertain),
        "parameters": {"old_board": old_board, "new_board": new_board,
                       "refs": refs, "anchors": anchors, "tol_mm": tol},
        "sources": source, "transform": transform,
        "summary": {"total": len(pins), "mismatches": count("POSITION"),
                    "absolute_moves": sum(p["old"]["xy_mm"] != p["new"]["xy_mm"] for p in pins),
                    "wrong_pin": count("WRONG_PIN"), "net_changes": count("NET"),
                    "remote_changes": count("REMOTE"), "part_changes": count("PART"),
                    "diameter_changes": count("DIAMETER"), "bom_changes": count("BOM"),
                    "pass": sum(p["status"] == "PASS" for p in pins), "fail": fails,
                    "hold": sum(p["status"] == "HOLD" for p in pins),
                    "unresolved_including_fail": uncertain, "impossible_min": lower},
        "distance_witnesses": groups, "best_tested_pair": alt, "pins": pins,
    }


def list_boards(snap, name):
    result = {"schema": VERSION, "status": "OK", "boards": sorted(snap.boards)}
    if name is not None:
        result["source"] = snap.source(name)
        devices, _ = read_board(snap.data(name))
        result["refs"] = {ref: sorted(dev["pads"]) for ref, dev in sorted(devices.items())
                          if dev["count"] == len(dev["pads"])}
    snap.recheck()
    return result


def save(path, raw, projects, ext):
    dest = Path(path).expanduser()
    require(dest.suffix.lower() == ext, f"输出文件必须为 {ext}")
    require(all(s.root not in dest.resolve().parents for s in projects),
            "请将报告保存到两个 CAD 工程目录以外")
    # Exclusive creation: never overwrite other reports, user files or symlinks.
    with os.fdopen(os.open(dest, os.O_WRONLY | os.O_EXCL | os.O_CREAT, 0o600), "wb") as f:
        f.write(raw)


def run(args):
    if args.command == "list":
        return list_boards(Snapshot(args.index), args.board)
    a = Snapshot(args.old)
    b = a if Path(args.old).expanduser() == Path(args.new).expanduser() else Snapshot(args.new)
    projects = (a,) if a is b else (a,b)
    if args.command == "compare":
        report = audit(a, b, args.old_board, args.new_board, args.refs, args.anchors, args.tol_mm)
    else:
        current = obj(decode(read(Path(args.report))), "报告")
        require(current.get("schema") == VERSION, "报告版本不匹配")
        params = obj(current.get("parameters"), "报告参数")
        report = audit(a, b, **params)
        require(canonical(current) == canonical(report), "与本次复算不一致：工程变化或报告被修改")
    for p in projects:
        p.recheck()
    if args.command == "compare":
        if args.output:
            save(args.output, canonical(report)+b"\n", projects, ".json")
        return report
    if args.command == "html":
        from evidence import render
        save(args.output, render(report, digest(canonical(report))).encode("utf-8"), projects, ".html")
    return {"status": "VERIFIED", "report_status": report["status"],
            "canonical_sha256": digest(canonical(report)), "summary": report["summary"]}


def cli():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    subs = parser.add_subparsers(dest="command", required=True)
    ls = subs.add_parser("list", help="列出索引板名；--board 指定板名后列出支持的位号及针号")
    ls.add_argument("index")
    ls.add_argument("--board")
    for name, help_text in (("compare", "对照两份目录工程快照"), ("verify", "重新读取并核验整个报告"),
                            ("html", "复算通过后输出本地独立 HTML 报告")):
        p = subs.add_parser(name, help=help_text, allow_abbrev=False)
        if name != "compare":
            p.add_argument("report")
        p.add_argument("old", help="旧工程目录或 .eprj3")
        p.add_argument("new", help="新工程目录或 .eprj3")
        if name == "compare":
            for field in ("--old-board", "--new-board", "--refs", "--anchors"):
                p.add_argument(field, required=True)
            p.add_argument("--tol-mm", type=float, required=True, help="中心残差上限，毫米")
        if name != "verify":
            p.add_argument("--output", required=name == "html", help="工程外的新文件路径，不覆盖")
    args = parser.parse_args()
    try:
        result = run(args)
        print(canonical(result).decode("utf-8"))
        return 0
    except (ValueError, TypeError, OSError, OverflowError, RecursionError, KeyError) as exc:
        print(json.dumps({"status":"ERROR","error":str(exc)}, ensure_ascii=True))
        return 2


if __name__ == "__main__":
    sys.exit(cli())
