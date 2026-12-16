"""Public synthetic evidence viewer, offline and script-free."""
from html import escape

def esc(v):
    return escape(str(v if v is not None else '—'), quote=True)

CSS = """body{margin:0;background:#eee;color:#111;font:16px/1.55 system-ui,sans-serif}main{max-width:1050px;margin:auto;padding:26px}header,section{padding:clamp(14px,4vw,32px);border-radius:18px;margin:12px 0;background:white;border:1px solid #ccc}header{background:#171717;color:white}h1,h2,h3{margin:0 0 8px}p{margin:7px 0}nav{display:flex;flex-wrap:wrap;gap:12px;margin:16px 0}a{color:#111;text-decoration:underline}summary{cursor:pointer;padding:10px 0}code{font-size:16px}details{border-top:1px solid #ddd;overflow-wrap:anywhere}.pair,.stats{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px}.pair>div,.stats>div{padding:12px;background:#f4f4f4;border-radius:10px}.badge{border:1px solid #222;border-radius:7px;padding:3px 8px;font-size:1rem}.FAIL{background:#222;color:#fff}.HOLD{border-style:dashed}a:focus-visible,summary:focus-visible{outline:3px solid #111;outline-offset:3px}header{border-top:4px solid #527ff0}nav{gap:8px}nav a{padding:6px 10px;border:1px solid #d9e2f8;border-radius:7px;text-decoration:none;color:#244eb4;background:#f4f7ff}nav a:hover{background:#e5edff}a:focus-visible,summary:focus-visible{outline-color:#315bce}section:target{border-color:#527ff0;scroll-margin-top:8px}.badge.FAIL{background:#fcecee;color:#8c202c;border-color:#d98d95}.badge.PASS{background:#e8f5ed;color:#20623a;border-color:#79ae8b}.badge.HOLD{background:#fff6e7;color:#794b11;border-color:#b18448}.stats>div{border-left:2px solid #a9bee9}.stats b{font-variant-numeric:tabular-nums}@media(max-width:560px){main{padding:12px}.pair{grid-template-columns:1fr}}"""

def badge(status):
    mode=status if status in ('PASS','FAIL','HOLD') else ''
    return f'<span class="badge {mode}">{esc(status)}</span>'

def remote(d):
    return d.get("remote") or {}

def rows(d, label, board):
    proof=d.get('source') or {}
    record=' · '.join(f'{k.upper()} L{esc(proof.get(k))}' for k in ('component','pad','pad_net','net'))
    links='、'.join(f'{esc(k)}（L{esc(v)}）' for k,v in sorted(remote(d).items())) or '无声明'
    return f'<div><h3>{label}</h3><p>板：{esc(board)} · 孔心 {esc(d.get("xy_mm"))} mm</p><p>网名：{esc(d.get("net"))} · 远端：{links}</p><code>{record}</code></div>'

def render(cases):
    nav=[]; sections=[]
    for i,c in enumerate(cases,1):
        r=c['report']; title=esc(c.get('title') or f'案例 {i}')
        nav.append(f'<a href="#case{i}">{title}</a>')
        s=r.get('summary') or {}; records=[]
        src=r.get('sources') or []
        a,b=([x.get('board') for x in src]+[None,None])[:2]
        for p in sorted(r.get('pins') or [],key=lambda p:{'FAIL':0,'HOLD':1}.get(p.get('status'),2)):
            old,new=p.get('old') or {},p.get('new') or {}
            before,after=set(remote(old)),set(remote(new))
            removed='、'.join(map(esc,sorted(before-after))) or '无'
            added='、'.join(map(esc,sorted(after-before))) or '无'
            reasons='、'.join(map(esc,[*(p.get('issues') or []),*(p.get('holds') or [])])) or '无'
            d=p.get('error_mm')
            distance=f'{d:.6f}'.rstrip('0').rstrip('.') if isinstance(d,(int,float)) else '—'
            records.append(f'<details><summary><b>{esc(p.get("key"))}</b> · {badge(p.get("status"))} · 偏移 {distance} mm</summary><p>记录：{reasons}；移除远端：{removed}；新增远端：{added}。</p><p>旧针配准后：{esc(p.get("predicted_mm"))} mm。</p><div class="pair">'+rows(old,"旧版源记录",a)+rows(new,"新版源记录",b)+'</div></details>')
        hashes=''.join(f'<p>{esc(x.get("board"))}：<code>{esc(x.get("pcb_sha256"))}</code></p>' for x in src[:2])
        sections.append(f'<section id="case{i}"><h2>{title} {badge(r.get("status"))}</h2><div class="stats"><div>坐标超差 <b>{esc(s.get("mismatches"))}</b></div><div>声明远端变化 <b>{esc(s.get("remote_changes"))}</b></div></div><h3>逐针证据</h3>'+(''.join(records) or '<p>无针位记录</p>')+'<details><summary>原始板文件指纹（SHA-256）</summary>'+hashes+'</details></section>')
    return ('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; base-uri \'none\'; form-action \'none\'">'
            '<title>针证 · 评委复验</title><style>'+CSS+'</style><main><header><h1>逐针证据 <span>合成样例</span></h1></header><nav aria-label="案例">'+''.join(nav)+'</nav>'+''.join(sections)+'</main></html>')
