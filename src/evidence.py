"""Self-contained, non-scripted offline view of a just-recomputed PinWitness report."""
from html import escape as esc

TEXT = {
    "POSITION": "同号孔超差", "WRONG_PIN": "落到异号孔", "AMBIGUOUS_LANDING": "邻域有多孔",
    "DIAMETER": "孔径变化", "NET": "网名变化", "REMOTE": "同网远端变化",
    "PART": "料号变化", "BOM": "BOM 状态变化", "NO_NET": "无网名",
    "NO_REMOTE": "缺同网远端", "NO_PART": "缺少料号", "NO_BOM": "缺 BOM 状态",
    "BOM_EXCLUDED": "排除在 BOM 外",
}
TITLES = {"FAIL": "发现差异", "HOLD": "仍需核证", "PASS": "所查记录一致"}

CATEGORIES = (
    ("定位与孔径", ("POSITION", "WRONG_PIN", "AMBIGUOUS_LANDING", "DIAMETER")),
    ("网名与同网远端", ("NET", "REMOTE", "NO_NET", "NO_REMOTE")),
    ("料号与 BOM", ("PART", "BOM", "NO_PART", "NO_BOM", "BOM_EXCLUDED")),
)

STYLE = """
*{box-sizing:border-box}html{scroll-padding-top:12px}
body{background:#f3f6f5;color:#173634;margin:0;font:15px/1.65 system-ui,'PingFang SC',sans-serif;overflow-wrap:anywhere}
main,header div{max-width:1136px;margin:auto;padding:0 24px}main{padding-bottom:40px}
header{background:#103436;color:white}header div,.between{display:flex;justify-content:space-between;align-items:center;gap:9px;flex-wrap:wrap}
header div{padding-top:14px;padding-bottom:14px}header b{font-size:18px}small,.meta{color:#486563;font-size:13px}
header small{color:#cee0dd}h1,h2,h3,p{margin:0}h1{line-height:1.3;font-size:clamp(24px,3vw,35px);margin:10px 0}
h2{font-size:20px;line-height:1.45;margin-bottom:6px}h3{font-size:15px}article{padding:24px 0 14px}
section{border:1px solid #d4e1dd;border-radius:12px;background:white;padding:20px;margin-top:15px}
.cards{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px}
.cards a{color:inherit;display:block;background:white;border:1px solid #cfdfda;border-radius:10px;padding:14px 16px}
.cards a:hover{border-color:#126858;text-decoration:none}.cards b{font-size:16px}
.cards p{margin-top:7px;font-size:14px}.cards small{display:block;margin-top:6px;color:#136050}
.pill{display:inline-block;border-radius:5px;font-size:12px;font-weight:700;padding:3px 8px;white-space:nowrap}
.FAIL{color:#a32a12;background:#ffebe2}.HOLD{color:#75480c;background:#fff1c8}.PASS{color:#00614a;background:#dff5eb}
svg{display:block;max-height:410px;width:100%;background:#f6f8f6;border-radius:8px;margin:15px auto}
.key,.tabs{display:flex;flex-wrap:wrap;gap:15px;margin:12px 0}.teal{color:#0a7064}.red{color:#bd3c1c}.blue{color:#2458a9}
details{padding:8px 0}summary{cursor:pointer;color:#15594f}code{font:13px ui-monospace,monospace;overflow-wrap:anywhere}
a{color:#00644f;text-decoration:none}a:hover{text-decoration:underline}footer{margin-top:17px}
aside{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:15px}
.warn{display:block;margin-top:8px}.decision{font-size:16px}
.focus{display:grid;grid-template-columns:minmax(66px,1fr) 63px 4fr 2fr auto;align-items:center;gap:10px;
padding:9px 2px;border-bottom:1px solid #e4eae6;font-size:14px}.focus:last-child{border-bottom:0}
.focus:hover{background:#f1f7f5;text-decoration:none}.focus b,.record strong{font:700 15px ui-monospace,monospace}
.tabs{gap:8px}.tabs a{font-size:13px;padding:6px 12px;border-radius:6px;background:#edf4f1;color:#174844}
.tabs a:hover{background:#d9ebe6}.tabs .all{background:#115852;color:white}
.anchor{display:block;height:0}.anchor:target~.tabs .all{background:#edf4f1;color:#174844}
#fail:target~.tabs .fail,#hold:target~.tabs .hold,#pass:target~.tabs .pass{background:#115852;color:white}
#fail:target~table tr[data-status]:not([data-status=FAIL]),#hold:target~table tr[data-status]:not([data-status=HOLD]),
#pass:target~table tr[data-status]:not([data-status=PASS]){display:none}
.empty{display:none}#fail:target~.empty.fail,#hold:target~.empty.hold,#pass:target~.empty.pass{display:block;padding:8px 0}
table{table-layout:fixed;border-collapse:collapse;width:100%;text-align:left;font-size:14px}
th{color:#455c60;background:#edf2ef;font-size:13px}td,th{border-bottom:1px solid #e1e7e4;padding:0}
tr:target,.source:target{background:#fff5d3}.record{padding:0}
.grid{display:grid;grid-template-columns:1fr 70px 1.1fr 1.2fr 2fr 2.2fr;gap:12px;padding:11px 8px;align-items:center}
.record summary{list-style:none;color:inherit}.record summary::-webkit-details-marker{display:none}
.record summary:hover,.record[open] summary{background:#edf6f2}.record summary>span:last-child{color:#00624e}
.record summary>span:last-child:before{content:"＋ "}.record[open] summary>span:last-child:before{content:"− "}
.source{padding:13px 10px 17px}.source aside{margin:10px 0}.source aside div{background:#f4f8f6;border:1px solid #d9e7df;
border-radius:6px;padding:12px 15px}.source code{color:#005d51}.source b{font-size:14px}
@media(max-width:760px){
main,header div{padding-left:13px;padding-right:13px}header small{font-size:11px}header b{font-size:15px}
article{padding-top:15px}section{padding:14px}.cards,aside{grid-template-columns:1fr;gap:7px}
.cards a{padding:9px 12px}.cards p,.cards small{margin-top:3px}
.focus{grid-template-columns:minmax(66px,1fr) 58px 1.9fr;gap:6px}.focus small{grid-column:1/3}.focus>span:last-child{text-align:right}
thead{display:none}.grid{grid-template-columns:1fr 66px 1.4fr;gap:5px;padding:10px 2px}
.grid span:nth-child(3):before{content:"偏差 "}.grid span:nth-child(4):before{content:"落点 "}
.grid span:nth-child(5){grid-column:2/-1}.grid span:last-child{grid-column:1/-1}
.tabs{gap:4px}.tabs a{padding:5px 7px;font-size:12px}.source{padding:8px 4px}.source aside div{padding:8px}
}
@media print{body,header{background:white}header b,header small{color:#112a30}section{padding:6px}
tr,article,.cards,aside,svg{break-inside:avoid}tr[data-status]{display:table-row!important}.empty,.tabs{display:none!important}}
"""


def num(n):
    return f"{n:.10f}".rstrip("0").rstrip(".") or "0"


def xy(pair):
    return ", ".join(map(num, pair))


def plot(pins):
    points = [xy for p in pins for xy in (p["predicted_mm"], p["new"]["xy_mm"])]
    xs, ys = zip(*points)
    dx, dy = max(xs)-min(xs), max(ys)-min(ys)
    scale = min(870 / max(dx, 0.001), 310 / max(dy, 0.001))
    def project(v):
        return 494+(v[0] - min(xs)-dx/2)*scale, 190-(v[1]-min(ys)-dy/2)*scale
    lines = ['<svg viewBox="0 0 988 380" role="img" aria-label="新板孔位与定位后旧针床的几何叠图">',
             '<defs><pattern id="grid" width="20" height="20" patternUnits="userSpaceOnUse">'
             '<circle cx="1" cy="1" r=".85" fill="#cbdad6"/></pattern></defs>',
             '<rect width="988" height="380" fill="url(#grid)"/>']
    marks, labels = [], []
    occupied = []
    for i,p in enumerate(pins):
        x,y = project(p["predicted_mm"])
        a,b = project(p["new"]["xy_mm"])
        off = "POSITION" in p["issues"]
        if off:
            lines.append(f'<path d="M{x:.3f} {y:.3f}L{a:.3f} {b:.3f}" stroke="#c44e2c" stroke-width="1.6" stroke-dasharray="5 3"/>')
        color = "#bd3c1c" if off else "#0a7064"
        tip = esc(f'{p["key"]} · {num(p["error_mm"])} mm')
        marks.append(f'<a href="#evidence-{i}"><title>{tip}</title>'
                     f'<path d="M{x:.3f} {y:.3f}L{a:.3f} {b:.3f}" stroke="transparent" stroke-width="12"/>'
                     f'<circle cx="{a:.3f}" cy="{b:.3f}" r="8" '
                     f'fill="none" stroke="#2458a9" stroke-width="2"/>'
                     f'<circle cx="{x:.3f}" cy="{y:.3f}" r="5" fill="{color}"/></a>')
        name = esc(p["key"])
        width = 8*len(name)+4
        if not any(abs(a-ox)<max(width,ow) and abs(b-oy)<24 for ox,oy,ow in occupied):
            occupied.append((a,b,width))
            labels.append(f'<text x="{a:.3f}" y="{b-14:.3f}" text-anchor="middle" fill="#233e43" font-size="12">{name}</text>')
    return "".join(lines+marks+labels+["</svg>"])


def reasons(pin):
    return "、".join(TEXT[v] for v in pin["issues"] + pin["holds"]) or "所查项一致"


def source_info(label, name, pad):
    src = pad["source"]
    parts = " / ".join(esc(k)+": "+esc(v) for k,v in pad["part"].items()) or "未知"
    remote = "、".join(f"{esc(k)} (L{line})" for k,line in sorted(pad["remote"].items())) or "无证据"
    return (f'<div><b>{label} · </b><code>pcb/{esc(name)}.epcb2</code><br>'
            f'中心 ({xy(pad["xy_mm"])}) mm，孔径 {num(pad["hole_mm"])} mm<br>'
            f'声明网名：{esc(pad["net"]) or "∅"}；远端：{remote}<br>'
            f'{parts}；BOM: {esc(pad["bom"])}<br>'
            f'<code>COMPONENT L{src["component"]} · PAD L{src["pad"]}<br>'
            f'PAD_NET L{src["pad_net"]} · NET L{src["net"]}</code></div>')


def row(i, pin, sources):
    prev, cur = pin["old"], pin["new"]
    status = pin["status"]
    landing = "、".join(esc(v) for v in pin["landing"]) or "无"
    key = esc(pin["key"])
    old = source_info("旧板", sources[0]["board"], prev)
    new = source_info("新板", sources[1]["board"], cur)
    issue = "、".join(TEXT[v] for v in pin["issues"]) or "无"
    pending = "、".join(TEXT[v] for v in pin["holds"]) or "无"
    return f"""<tr id="r{i}" data-status="{status}"><td><details class="record">
<summary class="grid"><strong>{key}</strong><span><span class="pill {status}">{status}</span></span>
<span>{num(pin['error_mm'])} mm</span><span>{landing}</span><span>{esc(prev['net']) or '∅'} → {esc(cur['net']) or '∅'}</span>
<span>{reasons(pin)}</span></summary>
<div class="source" id="evidence-{i}" tabindex="-1"><h3>{key} · {status}　差异：{issue}　待核：{pending}</h3>
<p>旧针配准后 ({xy(pin['predicted_mm'])}) mm，距同号孔 {num(pin['error_mm'])} mm。容差内落点：{landing}。</p>
<aside>{old}{new}</aside>
<small>行号从 1 开始，远端括号指向对应 PAD_NET 声明。这里只展示已解析字段，不复制原工程。</small>
<div class="between"><a href="#records">返回全部针位 ↑</a><a href="#overview">返回总览 ↑</a></div>
</div></details></td></tr>"""


def categories(pins):
    # A single pin can have issues in several categories. Never sum these cards.
    cards = []
    for label, codes in CATEGORIES:
        failed = [i for i,v in enumerate(pins) if set(v["issues"]).intersection(codes)]
        held = [i for i,v in enumerate(pins) if set(v["holds"]).intersection(codes)]
        state = "FAIL" if failed else "HOLD" if held else "PASS"
        i = (failed or held or [0])[0]
        name = esc(pins[i]["key"])
        why = "、".join(TEXT[c] for c in codes if c in pins[i]["issues"]+pins[i]["holds"])
        tip = f"{name} · {why}" if why else f"抽查 {name} 的来源"
        cards.append(f'<a href="#evidence-{i}"><div class="between"><b>{label}</b>'
                     f'<span class="pill {state}">{state}</span></div>'
                     f'<p>差异 {len(failed)} 针　含待核项 {len(held)} 针</p><small>{tip} ↘</small></a>')
    return "".join(cards)


def priority(pins):
    # Prefer wrong-pin landings and less visible remote changes over later enumeration.
    def rank(pair):
        i, pin = pair
        return (not pin["issues"], "WRONG_PIN" not in pin["issues"],
                "REMOTE" not in pin["issues"], -pin["error_mm"], i)
    blocked = sorted(((i,v) for i,v in enumerate(pins) if v["status"] != "PASS"), key=rank)
    if not blocked:
        return ""
    links = []
    for i,pin in blocked[:3]:
        old, new = pin["old"], pin["new"]
        state = pin["status"]
        if "WRONG_PIN" in pin["issues"]:
            why = "落到 " + "、".join(esc(k) for k in pin["landing"])
        elif "REMOTE" in pin["issues"]:
            a = sorted(old["remote"].keys() - new["remote"].keys())
            b = sorted(new["remote"].keys() - old["remote"].keys())
            why = "；".join(x for x in (f"移除 {esc(a[0])}" if a else "", f"新增 {esc(b[0])}" if b else "") if x)
        elif "POSITION" in pin["issues"]:
            why = f'偏差 {num(pin["error_mm"])} mm'
        else:
            why = reasons(pin)
        links.append(f'<a class="focus" href="#evidence-{i}"><b>{esc(pin["key"])}</b>'
                     f'<span><span class="pill {state}">{state}</span></span><span>{why}</span>'
                     f'<small>映射 L{old["source"]["pad_net"]} → L{new["source"]["pad_net"]}</small>'
                     f'<span>查看证据 ↘</span></a>')
    return (f'<section><div class="between"><h2>优先复核</h2><small>列出 {len(links)} / {len(blocked)} 针'
            f'　<a href="#records">看全部记录 ↓</a></small></div>{"".join(links)}</section>')


def headline(s):
    if s["mismatches"]:
        title = f'{s["mismatches"]} 针配准后仍超差'
        return title + (f'，{s["wrong_pin"]} 针落到异号孔' if s["wrong_pin"] else "")
    if s["remote_changes"] and not s["net_changes"]:
        return f'{s["remote_changes"]} 针位置合格、网名相同，远端却变了'
    if s["fail"]:
        return f'孔位没超差，但 {s["fail"]} 针存在记录差异'
    if s["hold"]:
        return f'未发现确定差异，{s["hold"]} 针仍需复核'
    return f'{s["total"]} 针所查项一致，配准后无超差'


def filters(s):
    links = [f'<a class="all" href="#records">全部 {s["total"]}</a>']
    empty = []
    for k, name in (("fail","差异"), ("hold","仅待核"), ("pass","一致")):
        links.append(f'<a class="{k}" href="#{k}">{name} {s[k]}</a>')
        if not s[k]:
            empty.append(f'<p class="empty {k}">此分类没有记录。<a href="#records">查看全部</a></p>')
    return ('<span class="anchor" id="fail"></span><span class="anchor" id="hold"></span>'
            '<span class="anchor" id="pass"></span><nav class="tabs" aria-label="按逐针结论筛选">'
            + "".join(links) + "</nav>" + "".join(empty))


def witness(g):
    title = "、".join(esc(v) for v in g["keys"])
    lines = []
    for edge in g["edges"]:
        a,b = edge["before_mm"],edge["after_mm"]
        pair = " ↔ ".join(esc(v) for v in edge["pair"])
        lines.append(f'{pair}：{num(a)} → {num(b)}，间距差 {num(abs(a-b))} mm')
    return f'<details><summary>{title} · 至少失配 {g["min_lost"]} 针</summary>{"<br>".join(lines)}</details>'


def render(report, sha):
    p, s, t = report["parameters"], report["summary"], report["transform"]
    status, alt = report["status"], report["best_tested_pair"]
    names = " → ".join(esc(x["board"]) for x in report["sources"])
    title = headline(s)
    pins = report["pins"]
    peak = max(v["error_mm"] for v in pins)
    mixed = s["unresolved_including_fail"] - s["hold"]
    overlap = f"（其中 {mixed} 针也有待核项）" if mixed else ""
    alternate = (f'共试算 {alt["tested"]} 对有效基准，最少失配 {alt["mismatches"]} 针，'
                 f'对应 {" / ".join(esc(x) for x in alt["anchors"])}。'
                 if "anchors" in alt else esc(alt["reason"])+"。")
    proof = "".join(witness(g) for g in report["distance_witnesses"])
    lower_title = (f'无论怎么移，至少失配 {s["impossible_min"]} 针'
                   if s["impossible_min"] else "未发现刚体距离冲突")
    if not proof:
        proof = "<p>未找到超过阈值的距离证据组。下界为零不能单独证明可完全对齐。</p>"
    hashes = "".join(f'<details><summary>{side} · {esc(x["board"])}</summary>'
                     f'工程索引 SHA-256<br><code>{x["index_sha256"]}</code><br>'
                     f'板图 SHA-256<br><code>{x["pcb_sha256"]}</code></details>'
                     for side,x in zip(("旧板","新板"),report["sources"]))
    body = "".join(row(i,v,report["sources"]) for i,v in enumerate(pins))
    return f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>针证 · {names}</title><style>{STYLE}</style>
<header id="overview"><div><b>针证　PinWitness</b><small>PCB 只读复核　/　离线报告</small></div></header>
<main><article><div class="between"><div><span class="pill {status}">{status} · {TITLES[status]}</span>　{names}</div>
<small><a href="#records">逐针结论 ↓</a>　<a href="#map">孔位叠图 ↓</a>　<a href="#proof">复算依据 ↓</a></small></div>
<h1>{title}</h1>
<p class="decision">所选 {s["total"]} 针：<b>{s["fail"]} 针差异</b>{overlap}，{s["hold"]} 针仅待核，{s["pass"]} 针一致。</p>
<p>绝对坐标改变 {s["absolute_moves"]} 针，双基准配准后超差 {s["mismatches"]} 针。最大偏差 {num(peak)} mm，中心容差 {num(p["tol_mm"])} mm。</p>
<small class="warn">选区 {esc(p["refs"])}　·　基准 {esc(p["anchors"])}　·　{esc(report["scope"])}</small></article>
<div class="cards">{categories(pins)}</div>
<small class="warn">各类按针去重，同一针可跨类，差异与待核项也可重叠。逐针结论按 FAIL → HOLD → PASS 的优先顺序只计一次。</small>
{priority(pins)}
<section id="records"><h2>逐针复核</h2>
<small>按最终结论筛选，点击任一行查看原工程行号。落点仅计容差内可解析的顶层非镜像圆孔，不含过孔、槽孔、板边等。</small>
{filters(s)}
<table aria-label="逐针记录"><thead><tr><th><div class="grid"><span>旧针</span><span>结论</span><span>配准偏差</span>
<span>落点</span><span>声明网名 · 旧 → 新</span><span>原因与证据</span></div></th></tr></thead>
<tbody>{body}</tbody></table></section>
<section id="map"><h2>旧针会落在哪里？</h2>
<p>旧板绕原点旋转 {num(t["rotation_deg"])}°，再平移 ({xy(t["translation_mm"])}) mm。
双基准中点对齐，不缩放、不镜像。单个基准残差 {num(t["anchor_residual_mm"])} mm。</p>
{plot(report["pins"])}<div class="key"><b class="blue">○ 新板同号孔</b><b class="teal">● 容差内旧针</b>
<b class="red">● 超差旧针</b></div><small>等比叠图，点径为示意，不表示钻径或容差。蓝环标注新板针号，实心点代表旧针。点击点或虚线跳至对应记录；重叠时以逐针表为准。</small></section>
<section><aside><div><h2>换基准能改善多少？</h2><p>{alternate}</p>
<small>仅在已选针组内试算，两基准残差均须在容差内。数值仅评估几何，不代表该孔适合作机械定位。</small></div>
<div><h2>{lower_title}</h2>
<p>若两孔间距变化超过 {num(2*p["tol_mm"])} mm，两针无法同时满足容差。组内每一对均冲突，各组不重用针号。</p></div></aside>
{proof}</section>
<section id="proof"><h2>复算依据</h2>{hashes}<small>导出时已从两份输入复算。此离线页面不会自动更新，工程有改动须重新运行 verify。摘要仅用于内容对照，非数字签名。规范化 JSON 的 SHA-256：</small>
<br><code>{sha}</code></section><footer><small>{esc(report["schema"])}　·　人工智能辅助开发；运行中不调用外部模型。</small></footer></main></html>"""
