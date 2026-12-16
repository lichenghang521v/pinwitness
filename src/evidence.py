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
STYLE = """
*{box-sizing:border-box}body{background:#f3f4ef;color:#1c3239;margin:0;font:15px/1.6 system-ui,'PingFang SC',sans-serif}
main,header div{max-width:1100px;margin:auto;padding:0 22px}main{padding-bottom:44px}
header{background:#142e33;color:#fff}header div{display:flex;align-items:center;justify-content:space-between;
padding-top:17px;padding-bottom:17px}header b{font-size:18px}small,.meta{color:#526d70;font-size:13px}
header small{color:#bdd0cd;letter-spacing:.08em}h1,h2,p{margin:0}h1{line-height:1.24;font-size:clamp(23px,4vw,37px);margin:9px 0 12px}
h2{font-size:20px;line-height:1.5;margin-bottom:7px}article{padding:28px 0 17px}
section{border:1px solid #d5dfda;border-radius:14px;background:white;padding:23px;margin-top:16px}
.cards{display:grid;grid-template-columns:repeat(4,1fr);gap:10px}.cards div{background:#e5ebe6;border-radius:10px;padding:14px 17px}
.cards b{display:block;font:600 29px/1.4 ui-monospace,monospace}.cards b i{font:normal 15px system-ui}
.pill{display:inline-block;border-radius:5px;font-size:12px;font-weight:700;padding:3px 7px;white-space:nowrap}
.FAIL{color:#a82e1a;background:#fff0eb}.HOLD{color:#845303;background:#fff2cc}.PASS{color:#076455;background:#d8f6e8}
svg{display:block;max-height:410px;width:100%;background:#f6f8f6;border-radius:8px;margin:15px auto}
.key{display:flex;flex-wrap:wrap;gap:15px;margin:12px 0}.teal{color:#0a7064}.red{color:#bd3c1c}.blue{color:#2458a9}
details{padding:8px 0}summary{cursor:pointer;color:#15594f}.scroll{overflow:auto;margin-top:13px}
table{border-collapse:collapse;width:100%;text-align:left;font-size:13px}th{color:#455c60;white-space:nowrap;background:#edf2ef}
td,th{border-bottom:1px solid #e1e7e4;padding:9px 7px;vertical-align:top}td:nth-child(3),code{font:13px ui-monospace,monospace}
td:nth-child(1){font-weight:700;white-space:nowrap}tr:target{background:#fff4cb}code{overflow-wrap:anywhere}
td details{min-width:185px;font-size:12px;padding:0}.warn{border-left:3px solid #da8043;padding-left:12px;margin-top:18px}
a{color:#06594d;text-decoration:none}footer{margin-top:17px}aside{display:grid;grid-template-columns:1fr 1fr;gap:20px}
@media(max-width:720px){.cards{grid-template-columns:1fr 1fr}aside{grid-template-columns:1fr}section{padding:14px}main{padding:0 12px 22px}}
@media print{body{background:white}header{background:white}header b,header small{color:#112a30}section{padding:6px}tr,article,.cards,aside,svg{break-inside:avoid}details{display:none}}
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
        marks.append(f'<a href="#r{i}"><title>{tip}</title><circle cx="{a:.3f}" cy="{b:.3f}" r="8" '
                     f'fill="white" fill-opacity=".8" stroke="#2458a9" stroke-width="2"/>'
                     f'<circle cx="{x:.3f}" cy="{y:.3f}" r="5" fill="{color}"/></a>')
        name = esc(p["key"])
        width = 8*len(name)+4
        if not any(abs(a-ox)<max(width,ow) and abs(b-oy)<24 for ox,oy,ow in occupied):
            occupied.append((a,b,width))
            labels.append(f'<text x="{a:.3f}" y="{b-14:.3f}" text-anchor="middle" fill="#233e43" font-size="12">{name}</text>')
    return "".join(lines+marks+labels+["</svg>"])


def row(i, pin):
    prev, cur = pin["old"], pin["new"]
    status = pin["status"]
    def info(p):
        src = p["source"]
        parts = " / ".join(esc(k)+": "+esc(v) for k,v in p["part"].items()) or "未知"
        remote = "、".join(f"{esc(k)} (L{line})" for k,line in sorted(p["remote"].items())) or "无证据"
        return (f'中心 {xy(p["xy_mm"])}；孔径 {num(p["hole_mm"])} mm<br>'
                f'{parts}；BOM: {esc(p["bom"])}<br>'
                f'元件 L{src["component"]}、焊盘 L{src["pad"]}、映射 L{src["pad_net"]}、网络 L{src["net"]}<br>远端：{remote}')
    reason = "、".join(TEXT[v] for v in pin["issues"]+pin["holds"]) or "所查项一致"
    landing = "、".join(esc(v) for v in pin["landing"]) or "无"
    return f"""<tr id="r{i}"><td>{esc(pin['key'])}</td><td><span class="pill {status}">{status}</span></td>
<td>{num(pin['error_mm'])}</td><td>{landing}</td><td>{esc(prev['net']) or '∅'} → {esc(cur['net']) or '∅'}</td>
<td><details><summary>{reason}</summary><b>旧板</b> {info(prev)}<br><b>预测</b> {xy(pin['predicted_mm'])}<br>
<b>新板</b> {info(cur)}</details></td></tr>"""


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
    if s["mismatches"]:
        title = f'{s["total"]} 针中，{s["mismatches"]} 针定位后仍然偏离'
    elif s["fail"]:
        title = "孔位都对得上，但记录有差异"
    elif s["unresolved_including_fail"]:
        title = "孔位都对得上，仍有证据待核"
    else:
        title = "所查针位和声明记录一致"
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
    body = "".join(row(i,v) for i,v in enumerate(report["pins"]))
    return f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>针证 · {names}</title><style>{STYLE}</style>
<header><div><b>针证　PinWitness</b><small>PCB / 只读对照</small></div></header>
<main><article><span class="pill {status}">{status} · {TITLES[status]}</span>　{names}
<h1>{title}</h1><p>核查 {esc(p["refs"])}　·　基准 {esc(p["anchors"])}　·　中心容差 {num(p["tol_mm"])} mm</p>
<p class="warn">{esc(report["scope"])}</p></article>
<div class="cards"><div>绝对坐标改变<b>{s["absolute_moves"]} <i>针</i></b></div>
<div>配准后超差<b>{s["mismatches"]} <i>针</i></b></div>
<div>网名变化 / 远端变化<b>{s["net_changes"]} / {s["remote_changes"]} <i>针</i></b></div>
<div>有待核项（含异常）<b>{s["unresolved_including_fail"]} <i>针</i></b></div></div>
<section><h2>旧针会落在哪里？</h2>
<p>旧板绕原点旋转 {num(t["rotation_deg"])}°，再平移 ({xy(t["translation_mm"])}) mm。
双基准中点对齐，不缩放、不镜像。单个基准残差 {num(t["anchor_residual_mm"])} mm。</p>
{plot(report["pins"])}<div class="key"><b class="blue">○ 新板同号孔</b><b class="teal">● 容差内旧针</b>
<b class="red">● 超差旧针</b></div><small>等比叠图，点径为示意，不表示钻径或容差。点击图中标记跳至逐针记录。</small></section>
<section><aside><div><h2>换基准能改善多少？</h2><p>{alternate}</p>
<small>仅在已选针组内试算，两基准残差均须在容差内。数值仅评估几何，不代表该孔适合作机械定位。</small></div>
<div><h2>{lower_title}</h2>
<p>若两孔间距变化超过 {num(2*p["tol_mm"])} mm，两针无法同时满足容差。组内每一对均冲突，各组不重用针号。</p></div></aside>
{proof}</section>
<section><h2>逐针复核</h2><p>{s["fail"]} 针异常　/　{s["hold"]} 针仅待核　/　{s["pass"]} 针所查记录一致</p>
<small>展开末列可查原始记录行号、孔径、料号、BOM 和同网其他元件端点。落点只计容差内可解析的顶层非镜像圆孔，不含过孔、槽孔、板边等。</small>
<div class="scroll"><table><thead><tr><th>旧针</th><th>判别</th><th>偏差 mm</th><th>落点</th><th>声明网名</th><th>证据与原因</th></tr></thead>
<tbody>{body}</tbody></table></div></section>
<section><h2>复算依据</h2>{hashes}<small>导出时已从两份输入复算。此离线页面不会自动更新，工程有改动须重新运行 verify。摘要仅用于内容对照，非数字签名。规范化 JSON 的 SHA-256：</small>
<br><code>{sha}</code></section><footer><small>{esc(report["schema"])}　·　人工智能辅助开发；运行中不调用外部模型。</small></footer></main></html>"""
