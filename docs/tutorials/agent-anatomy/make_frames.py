#!/usr/bin/env python3
"""Frames for the agent anatomy walkthrough: diagrams and code panels.

Every frame is 1864x842, the picture area of a "wide" scene in
video/produce.py, rendered 1:1 so code stays sharp. A code panel names its
file, its duty and where it runs; numbered pointers light its lines one by one
and a card in the right column says what they do. A diagram lights its boxes
step by step. <id>-0.png shows everything; <id>-<n>.png lights step n.

The code shown is copied from the repo files named in each panel's header.
    python3 docs/tutorials/agent-anatomy/make_frames.py   # from the repo root
Needs: pygments, playwright (chromium).
"""
import html
import json
from pathlib import Path

from playwright.sync_api import sync_playwright
from pygments import highlight
from pygments.formatters import HtmlFormatter
from pygments.lexers import get_lexer_by_name
from pygments.styles import get_all_styles

HERE = Path(__file__).resolve().parent
OUT = HERE / "frames"
W, H = 1864, 842
HEAD = 104                 # panel header: file, duty, where it runs
CODE_W = 1310              # code column; the callout cards use the rest
RED = "#ee0000"

PY = HtmlFormatter(style="one-dark" if "one-dark" in get_all_styles() else "monokai", nowrap=True)

# --------------------------------------------------------------- code panels
CSS = """
*{box-sizing:border-box;margin:0;padding:0}
body{width:%(W)dpx;height:%(H)dpx;background:#0d0d0f;font-family:'DejaVu Sans',Arial,sans-serif;color:#e9ebf0;overflow:hidden;position:relative}
.head{position:absolute;left:0;top:0;right:0;height:%(HEAD)dpx;background:#16171b;border-bottom:3px solid %(RED)s;padding:9px 22px 0}
.r1{display:flex;align-items:center;gap:14px;height:30px}
.tag{font-size:16px;font-weight:700;color:#fff;background:#2563eb;border-radius:6px;padding:4px 11px;letter-spacing:.6px}
.path{font-family:'DejaVu Sans Mono',monospace;font-size:21px;color:#fff;font-weight:700}
.r2{margin-top:7px;font-size:16.5px;line-height:1.42;color:#c9cdd3;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.r2+.r2{margin-top:0}
.r2 b{color:#ff8a80;font-weight:700;margin-right:6px}
.r2 .sep{color:#5b616b;margin:0 12px}
.code{position:absolute;left:0;top:%(HEAD)dpx;width:%(CW)dpx;bottom:0;padding:12px 0 0 0;overflow:hidden}
.ln{display:flex;align-items:flex-start;font-family:'DejaVu Sans Mono',monospace}
.gut{width:62px;flex:none;text-align:right;padding-right:14px;color:#5b616b}
.txt{flex:1;padding-right:18px;white-space:pre-wrap;word-break:break-word}
.txt{background:none!important}
.ln.dim{opacity:.4}
.ln.hot{background:#1d2a44;box-shadow:inset 5px 0 0 #2f80ff}
.side{position:absolute;left:%(CW)dpx;top:%(HEAD)dpx;right:0;bottom:0;background:#111216;border-left:1px solid #26282e}
.badge{position:absolute;width:34px;height:34px;border-radius:50%%;background:%(RED)s;color:#fff;font-weight:700;font-size:19px;display:flex;align-items:center;justify-content:center;box-shadow:0 0 0 3px #0d0d0f}
.badge.faint{background:#3a3d45;color:#c9cdd3}
.card{position:absolute;left:%(CX)dpx;width:%(CARDW)dpx;background:#fbfbf9;color:#151515;border-radius:14px;padding:18px 22px 20px;box-shadow:0 10px 30px rgba(0,0,0,.55);border-left:8px solid %(RED)s}
.card h4{font-size:24px;line-height:1.2;margin-bottom:10px;display:flex;gap:10px;align-items:center}
.card h4 span{background:%(RED)s;color:#fff;border-radius:50%%;min-width:34px;height:34px;display:inline-flex;align-items:center;justify-content:center;font-size:19px}
.card p{font-size:20px;line-height:1.42;color:#30343b}
.hint{position:absolute;left:%(CX)dpx;width:%(CARDW)dpx;top:%(HINTY)dpx;font-size:20px;line-height:1.5;color:#9aa1a9}
.hint b{color:#e9ebf0}
svg.arrow{position:absolute;left:0;top:0;width:%(W)dpx;height:%(H)dpx;pointer-events:none}
""" % dict(W=W, H=H, HEAD=HEAD, CW=CODE_W, RED=RED, CX=CODE_W + 30, CARDW=W - CODE_W - 56, HINTY=HEAD + 40)


def code_lines(code, lang):
    out = highlight(code, get_lexer_by_name(lang), PY)
    return out.rstrip("\n").split("\n")


def panel_html(p, active):
    lines = code_lines(p["code"], p["lang"])
    hot = set()
    if active:
        a, b = p["callouts"][active - 1]["lines"]
        hot = set(range(a, b + 1))
    rows = []
    for i, ln in enumerate(lines, 1):
        cls = "hot" if i in hot else ("dim" if active else "")
        rows.append('<div class="ln %s" id="l%d"><span class="gut">%d</span><span class="txt">%s</span></div>'
                    % (cls, i, i, ln or " "))
    hint = ""
    if not active:
        hint = ('<div class="hint"><b>%d pointers</b> follow, one at a time.<br><br>%s</div>'
                % (len(p["callouts"]), "<br>".join("%d &nbsp;%s" % (k, html.escape(c["title"]))
                                                    for k, c in enumerate(p["callouts"], 1))))
    return ('<html><head><meta charset="utf-8"><style>%s%s</style></head><body>'
            '<div class="head"><div class="r1"><span class="tag">%s</span><span class="path">%s</span></div>'
            '<div class="r2"><b>Duty</b>%s</div><div class="r2"><b>Lives in · runs as</b>%s</div></div>'
            '<div class="code">%s</div><div class="side"></div>%s</body></html>'
            % (CSS, PY.get_style_defs(".txt"), html.escape(p["tag"]), html.escape(p["path"]),
               html.escape(p["duty"]), html.escape(p["where"]), "".join(rows), hint))


FIT_JS = """(start) => {
  // largest font, 19px down to 12px, at which every line fits the column
  const box = document.querySelector('.code');
  let s = start;
  const set = (v) => document.querySelectorAll('.ln').forEach(e => { e.style.fontSize = v + 'px'; e.style.lineHeight = Math.round(v * 1.42) + 'px'; });
  for (; s >= 12; s -= 0.5) { set(s); if (box.scrollHeight <= box.clientHeight) break; }
  return s;
}"""

PLACE_JS = """([callouts, active, CW]) => {
  callouts.forEach((c, k) => {
    const r = document.getElementById('l' + c.lines[0]).getBoundingClientRect();
    const b = document.createElement('div');
    b.className = 'badge' + (active && active !== k + 1 ? ' faint' : '');
    b.textContent = k + 1;
    b.style.left = '10px'; b.style.top = (r.top + Math.min(r.height, 30) / 2 - 17) + 'px';
    document.body.appendChild(b);
  });
  if (!active) return;
  const c = callouts[active - 1];
  const first = document.getElementById('l' + c.lines[0]).getBoundingClientRect();
  const last = document.getElementById('l' + c.lines[1]).getBoundingClientRect();
  const card = document.createElement('div');
  card.className = 'card';
  card.innerHTML = '<h4><span>' + active + '</span>' + c.title + '</h4><p>' + c.text + '</p>';
  document.body.appendChild(card);
  const ch = card.getBoundingClientRect().height, Hh = window.innerHeight;
  const mid = (first.top + last.bottom) / 2;
  const top = Math.max(118, Math.min(Hh - ch - 14, mid - ch / 2));
  card.style.top = top + 'px';
  let x0 = 90;
  for (const t of document.querySelectorAll('.ln.hot .txt')) {
    const rg = document.createRange(); rg.selectNodeContents(t);
    x0 = Math.max(x0, Math.min(rg.getBoundingClientRect().right + 12, CW - 16));
  }
  const cr = card.getBoundingClientRect();
  const x1 = cr.left - 4, y1 = Math.max(cr.top + 30, Math.min(cr.bottom - 30, mid));
  const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg'); svg.setAttribute('class', 'arrow');
  svg.innerHTML = '<defs><marker id="h" markerWidth="12" markerHeight="12" refX="9" refY="6" orient="auto"><path d="M0,0 L12,6 L0,12 z" fill="#ee0000"/></marker></defs>' +
    '<path d="M' + x0 + ',' + mid + ' C' + (x0 + x1) / 2 + ',' + mid + ' ' + (x0 + x1) / 2 + ',' + y1 + ' ' + (x1 - 6) + ',' + y1 + '" stroke="#ee0000" stroke-width="4" fill="none" marker-end="url(#h)"/>';
  document.body.appendChild(svg);
}"""


def resolve(p):
    """Callouts name their first and last line by a piece of its text."""
    src = p["code"].split("\n")
    for c in p["callouts"]:
        if "lines" in c:
            continue
        a = next(i for i, l in enumerate(src, 1) if c["from"] in l)
        b = next(i for i, l in enumerate(src, 1) if i >= a and c.get("to", c["from"]) in l)
        c["lines"] = [a, b]


def render_panels(page, panels, only=None):
    for p in panels:
        if only and p["id"] not in only:
            continue
        resolve(p)
        for active in range(0, len(p["callouts"]) + 1):
            page.set_content(panel_html(p, active))
            size = page.evaluate(FIT_JS, p.get("size", 19))
            page.evaluate(PLACE_JS, [p["callouts"], active, CODE_W])
            out = OUT / ("%s-%d.png" % (p["id"], active))
            page.screenshot(path=str(out))
        print("%-11s %d frames, code at %.1fpx" % (p["id"], len(p["callouts"]) + 1, size))


# ------------------------------------------------------------------ diagrams
DCSS = """
*{box-sizing:border-box;margin:0;padding:0}
body{width:%(W)dpx;height:%(H)dpx;background:#0d0d0f;font-family:'DejaVu Sans',Arial,sans-serif;color:#e9ebf0;position:relative;overflow:hidden}
h2{position:absolute;left:30px;top:18px;font-size:32px}
.sub{position:absolute;left:30px;top:62px;font-size:19px;color:#9aa1a9}
.box{position:absolute;border-radius:14px;padding:10px 15px;background:#16171b;border:2px solid #3a3d45}
.box>b{display:block;font-size:18px;line-height:1.25;margin-bottom:4px}
.box p{font-size:15px;line-height:1.33;color:#c9cdd3}
.box i{display:block;font-style:normal;font-family:'DejaVu Sans Mono',monospace;font-size:12.5px;color:#ff8a80;margin-top:5px;line-height:1.3}
.grp{position:absolute;border-radius:16px;border:2px dashed #4a4e57;background:rgba(255,255,255,.015)}
.box p b{color:#fff}
.grp>b{position:absolute;left:14px;top:8px;font-size:15px;letter-spacing:.4px;color:#9aa1a9;text-transform:uppercase}
.grp>i{position:absolute;right:14px;top:9px;font-style:normal;font-family:'DejaVu Sans Mono',monospace;font-size:13px;color:#ff8a80}
.on{border:3px solid %(RED)s!important;box-shadow:0 0 0 4px rgba(238,0,0,.22)}
.box.on{background:#2a1416}
.grp.on{background:rgba(238,0,0,.06)}
.dim{opacity:.28}
.n{position:absolute;right:-13px;top:-13px;width:32px;height:32px;border-radius:50%%;background:%(RED)s;color:#fff;font-weight:700;font-size:17px;display:flex;align-items:center;justify-content:center;box-shadow:0 0 0 3px #0d0d0f}
svg{position:absolute;left:0;top:0}
.mid .box{padding:14px 20px}
.mid .box>b{font-size:22px;margin-bottom:7px}
.mid .box p{font-size:17.5px;line-height:1.4}
.mid .box i{font-size:14px;margin-top:8px}
.mid .grp>b{font-size:16px}
.big .box{padding:18px 24px}
.big .box>b{font-size:27px;margin-bottom:10px}
.big .box p{font-size:21px;line-height:1.45}
.big .box i{font-size:16px;margin-top:12px}
""" % dict(W=W, H=H, RED=RED)


def inside(a, b):
    """Is box a inside box b?"""
    return (a is not b and a["x"] >= b["x"] and a["y"] >= b["y"]
            and a["x"] + a["w"] <= b["x"] + b["w"] and a["y"] + a["h"] <= b["y"] + b["h"])


def diagram(page, did, title, sub, boxes, arrows, steps, big=False):
    """boxes: dicts k,x,y,w,h,t,d,f,g(group). arrows: x0,y0,x1,y1,label,style,lit-steps.
    steps: list of box keys lit at each step."""
    byk = {b["k"]: b for b in boxes}
    for active in range(0, len(steps) + 1):
        lit = [byk[k] for k in steps[active - 1]] if active else []
        h = ['<html><head><meta charset="utf-8"><style>%s</style></head><body class="%s"><h2>%s</h2><div class="sub">%s</div>'
             % (DCSS, "big" if big is True else (big or ""), title, sub)]
        # groups first, then boxes, then arrows on top
        for b in sorted(boxes, key=lambda b: (not b.get("g"), -b["w"] * b["h"])):
            if active:
                on = b in lit
                near = any(inside(b, l) or inside(l, b) for l in lit)
                cls = " on" if on else ("" if near else " dim")
            else:
                cls = ""
            badge = ""
            for s, keys in enumerate(steps, 1):
                if keys[0] == b["k"] and (not active or active == s):
                    badge = '<span class="n">%d</span>' % s
            st = 'left:%dpx;top:%dpx;width:%dpx;height:%dpx' % (b["x"], b["y"], b["w"], b["h"])
            if b.get("g"):
                h.append('<div class="grp%s" style="%s"><b>%s</b>%s%s</div>'
                         % (cls, st, b["t"], '<i>%s</i>' % b["f"] if b.get("f") else "", badge))
            else:
                h.append('<div class="box%s" style="%s"><b>%s</b><p>%s</p>%s%s</div>'
                         % (cls, st, b["t"], b.get("d", ""), '<i>%s</i>' % b["f"] if b.get("f") else "", badge))
        h.append('<svg width="%d" height="%d"><defs>' % (W, H))
        for name, col in (("g", "#8b929b"), ("r", RED)):
            h.append('<marker id="%s" markerWidth="11" markerHeight="11" refX="8" refY="5.5" orient="auto">'
                     '<path d="M0,0 L11,5.5 L0,11 z" fill="%s"/></marker>' % (name, col))
        h.append('</defs>')
        for a in arrows:
            x0, y0, x1, y1, label = a[:5]
            style = a[5] if len(a) > 5 else ""
            when = a[6] if len(a) > 6 else ()
            hot = active in when
            col = RED if (hot or style == "deny") else "#8b929b"
            op = 1 if (not active or hot) else .28
            dash = ' stroke-dasharray="8,7"' if style in ("dash", "deny") else ""
            h.append('<path d="M%d,%d L%d,%d" stroke="%s" stroke-width="%d" opacity="%s"%s marker-end="url(#%s)"/>'
                     % (x0, y0, x1, y1, col, 4 if hot else 3, op, dash, "r" if col == RED else "g"))
            if label:
                lx, ly = (x0 + x1) / 2, (y0 + y1) / 2
                anchor = "middle"
                if len(a) > 7:                # placed by hand
                    lx, ly = a[7]
                elif abs(x1 - x0) < 8:        # vertical: label to the right
                    lx += 10
                    anchor = "start"
                else:
                    ly -= 9
                h.append('<text x="%d" y="%d" fill="%s" opacity="%s" font-size="15" font-weight="700" text-anchor="%s" '
                         'paint-order="stroke" stroke="#0d0d0f" stroke-width="5">%s</text>'
                         % (lx, ly, "#ffb3ad" if col == RED else "#c9cdd3", op, anchor, label))
        h.append('</svg></body></html>')
        page.set_content("".join(h))
        page.screenshot(path=str(OUT / ("%s-%d.png" % (did, active))))
    print("%-11s %d frames" % (did, len(steps) + 1))


def B(k, x, y, w, h, t, d="", f="", g=False):
    return dict(k=k, x=x, y=y, w=w, h=h, t=t, d=d, f=f, g=g)


def parts(page):
    bw, y1, y2 = 443, 110, 470
    boxes = [
        B("model", 30, y1, bw, 330, "Model", "Reasons and picks the next step. Stateless: Qwen3.6 on vLLM, reached through Models-as-a-Service.", "401 · openclaw.json: models.providers.maas"),
        B("harness", 30 + 1 * (bw + 15), y1, bw, 330, "Harness · the loop", "OpenClaw. Sends the question, runs the tool calls the model asks for, feeds results back, stops.", "401 · openclaw.json, run.sh step 4"),
        B("tools", 30 + 2 * (bw + 15), y1, bw, 330, "Tools", "101's MCP servers (telemetry, runbooks) and 201's knowledge service. They read; they change nothing.", "101 · tools/*_mcp.py · 201 · rca-rag"),
        B("skills", 30 + 3 * (bw + 15), y1, bw, 330, "Skills", "SKILL.md files: the procedure for a role. Order of work, which tools, the answer's shape, when to stop.", "401 · skills/5gcore-triage, 5gcore-rca"),
        B("sandbox", 30, y2, 594, 340, "Sandbox · OpenShell", "Files limited by Landlock, network allowed per binary, credentials added at the boundary by a separate supervisor pod.", "401 · policy.yaml · 102 · 01-openshell-gateway.yaml"),
        B("identity", 30 + 609, y2, 594, 340, "Identity · SPIFFE", "Which agent is calling? Each sandbox gets its own SPIFFE ID from SPIRE; a token for that ID decides what a tool allows.", "303 · 06-sandbox-spiffeid.yaml, 08-tools-gateway.yaml"),
        B("evidence", 30 + 2 * 609, y2, 594, 340, "Evidence", "Every run leaves a transcript, the tool calls, the boundary log and the answer, kept in the course's QA folder.", "401 · QA/lab401-skills.log · 303 · QA/"),
    ]
    diagram(page, "parts", "Seven parts of a governed agent", "the file where each one lives, in courses 401, 303 and 102",
            boxes, [], [[b["k"]] for b in boxes], big=True)


def loop(page):
    bw, bh = 560, 280
    xs = [30, 652, 1274]
    boxes = [
        B("q", xs[0], 120, bw, bh, "1 · Question", "“Why is the 5G core degraded right now?” plus the system prompt and the skills the model may see.", "OpenClaw builds this from openclaw.json + skills/"),
        B("m", xs[1], 120, bw, bh, "2 · Model", "Answers, or asks for a tool: a name and JSON arguments.", "POST /v1/chat/completions → MaaS → vLLM"),
        B("t", xs[2], 120, bw, bh, "3 · Tool call", "The harness calls the MCP tool: get_active_alerts(component=all).", "MCP over HTTP → noc-telemetry:8000"),
        B("r", xs[2], 520, bw, bh, "4 · Result", "JSON comes back and is appended to the conversation.", "every call passes the supervisor"),
        B("rep", xs[1], 520, bw, bh, "5 · Repeat", "Back to the model with everything so far. The skill sets the limit: 12 tool calls.", "5gcore-rca/SKILL.md: When to stop"),
        B("a", xs[0], 520, bw, bh, "6 · Answer", "No more tool calls: the answer is final. The skill says what it must contain.", "5gcore-rca/SKILL.md: Output"),
    ]
    arrows = [(590, 260, 652, 260, "", "", (1, 2)), (1212, 260, 1274, 260, "tool?", "", (2, 3)),
              (1554, 400, 1554, 520, "", "", (3, 4)), (1274, 660, 1212, 660, "", "", (4, 5)),
              (932, 520, 932, 400, "again", "", (5,)), (652, 660, 590, 660, "done", "", (6,))]
    diagram(page, "loop", "The loop the harness runs", "one agent turn in OpenClaw; course 101 writes the same loop in thirty lines of Python",
            boxes, arrows, [[b["k"]] for b in boxes], big=True)


def blueprint(page):
    ox, ow = 1290, 556                      # the outside column
    oy = [140 + i * 114 for i in range(6)]  # its six boxes, 104 high
    boxes = [
        B("cl", 20, 100, 1250, 732, "OpenShift cluster · Rome · RHOAI 3.6", g=True),
        B("plat", 36, 136, 1218, 204, "Platform · installed once per cluster", g=True),
        B("op", 52, 172, 286, 156, "Agent Sandbox operator", "Adds the Sandbox resource, which owns an agent's pods.", "102 · 00-agent-sandbox-operator.yaml"),
        B("gw", 350, 172, 286, 156, "OpenShell gateway", "A StatefulSet. Creates sandboxes, keeps the providers.", "102 · 01-openshell-gateway.yaml"),
        B("spire", 648, 172, 286, 156, "SPIRE · ZTWIM", "Signs a short-lived identity (SVID) for each selected pod.", "303 · 00-, 01-ztwim-*.yaml"),
        B("kc", 946, 172, 294, 156, "Keycloak · Kuadrant", "Tokens for SPIFFE IDs; AuthPolicy on tool routes.", "303 · 02–04, 08-*.yaml"),
        B("ns", 36, 352, 1218, 470, "namespace openshell · course 401", g=True),
        B("job", 52, 392, 282, 250, "Job lab401-skills", "Runs the openshell CLI: provider, sandbox, policy, skills, two turns. Talks to the gateway with a client certificate.", "401 · 01-lab-skills-job.yaml"),
        B("sbx", 350, 384, 890, 428, "Sandbox default--rca401 · owns both pods", "Sandbox CR", g=True),
        B("wp", 364, 422, 424, 380, "workload pod · no egress at all", g=True),
        B("pid1", 378, 458, 396, 102, "openshell-sandbox (PID 1)", "Landlock, seccomp; its own DNS on 127.0.0.53."),
        B("oc", 378, 570, 396, 104, "OpenClaw (node)", "The loop. Sees a placeholder key only.", "~/.openclaw/openclaw.json"),
        B("sk", 378, 684, 396, 106, "workspace/skills", "Two SKILL.md files, reset each turn.", "401 · skills/*/SKILL.md"),
        B("sp", 802, 422, 424, 380, "supervisor pod os-supervisor-…", g=True),
        B("pol", 816, 458, 396, 102, "policy + L7 proxy", "Allows by binary and host; logs every call.", "401 · policy.yaml"),
        B("prov", 816, 570, 396, 104, "providers", "Add the MaaS key (401) or an identity token (303) on the way out."),
        B("bnd", 816, 684, 396, 106, "Service os-boundary :5500", "The supervisor dials the agent's pod, with TLS and a JWT."),
        B("out", ox, 100, ow, 732, "Outside the sandbox", g=True),
        B("maas", ox + 16, oy[0], ow - 32, 104, "MaaS gateway → vLLM · Qwen3.6", "The model, called directly; the supervisor adds the key.", "maas-default-gateway · openshift-ingress"),
        B("mcp", ox + 16, oy[1], ow - 32, 104, "MCP servers noc-telemetry, noc-runbooks", "101's tools, by Service, for node only.", "agent-school:8000/mcp"),
        B("rag", ox + 16, oy[2], ow - 32, 104, "Knowledge service rca-rag", "201's 4,330 documents, read-only, for curl only.", "agent-school:8201/search"),
        B("t303", ox + 16, oy[3], ow - 32, 104, "tools-303 gateway (Kuadrant)", "303: the same tool, only for the right sandbox identity.", "303 · 08-tools-gateway.yaml"),
        B("aigw", ox + 16, oy[4], ow - 32, 104, "AI gateway (Praxis) · MCP gateway", "101 and 201 route through these; 401's sandbox does not, yet.", "shared/manifests/rome/rhoai-3.6/"),
        B("obs", ox + 16, oy[5], ow - 32, 104, "Evidence and traces", "Boundary log and transcripts in QA/; MLflow traces (101, 201).", "401 · QA/lab401-skills.log"),
    ]
    arrows = [
        (318, 392, 468, 330, "", "", (2,)),
        (802, 738, 776, 738, "", "", (4, 5)),
        (1226, oy[0] + 52, ox + 14, oy[0] + 52, "", "", (6,)), (1226, oy[1] + 52, ox + 14, oy[1] + 52, "", "", (6,)),
        (1226, oy[2] + 52, ox + 14, oy[2] + 52, "", "", (6,)), (1226, oy[3] + 52, ox + 14, oy[3] + 52, "", "dash", (6, 7)),
        (880, 330, 1080, 420, "", "dash", (7,)),
    ]
    steps = [["plat"], ["job"], ["sbx"], ["wp"], ["sp"], ["out"], ["spire", "kc", "prov", "t303"]]
    diagram(page, "blueprint", "The blueprint: who wraps whom",
            "Kubernetes objects around one agent, and what it may reach (dashed: identity, course 303)",
            boxes, arrows, steps)


def lifecycle(page):
    cw, gap, y, h = 354, 12, 112, 706
    cols = [
        ("create", "1 · Create", "platform team · once per cluster",
         "<b>Subscription</b> → Agent Sandbox operator<br><b>Helm Job</b> → OpenShell gateway (StatefulSet)<br><b>ZTWIM</b> → SPIRE server, agents, CSI<br><b>Keycloak operator</b> → realm <b>agents</b><br><b>MaaS, MCP servers</b> → the model and tools",
         "102 · 00-, 01-*.yaml<br>303 · 00- to 04-*.yaml<br>shared/manifests/rome/rhoai-3.6/"),
        ("deploy", "2 · Deploy", "course owner · once per agent",
         "<b>ConfigMaps</b>: skills, policy, provider profiles<br><b>Job</b> with the gateway's client cert<br><b>provider create</b>: the key goes to the gateway<br><b>sandbox create</b>: the Sandbox and its two pods<br><b>policy update</b>: reach, per binary",
         "401 · 01-lab-skills-job.yaml<br>401 · policy.yaml"),
        ("run", "3 · Run", "the harness · every turn",
         "Reset the workspace from the reviewed copy<br><b>openclaw agent</b> runs the loop in the workload pod<br>Every call leaves through the supervisor<br>Transcript and answer saved as evidence",
         "401 · run.sh steps 3–4"),
        ("scale", "4 · Scale", "one agent = one sandbox",
         "A Sandbox has no replicas: no HPA. More agents = more sandboxes, two pods each<br>Cap them with a ResourceQuota; plan node capacity (Rome hit 250 pods once)<br>The model (vLLM) and tools (MCP Deployments) scale on their own<br>0.1.11: a shared supervisor (experimental)",
         "102 · README: what 102 does not do yet"),
        ("govern", "5 · Govern", "platform + security · always on",
         "<b>Policy</b>: files and network, per binary<br><b>Providers</b>: credentials stay outside the agent<br><b>Identity</b>: a SPIFFE ID per sandbox (303)<br><b>AuthPolicy, RateLimitPolicy</b> on tool routes (301, 302, 303)<br><b>Evidence</b>: boundary log, QA, MLflow traces",
         "401 · policy.yaml · 303 · 06-, 08-*.yaml<br>301 · tool AuthPolicy"),
    ]
    boxes = []
    for i, (k, t, who, d, f) in enumerate(cols):
        x = 30 + i * (cw + gap)
        boxes.append(B(k, x, y, cw, h, t, '<span style="font-size:17px;line-height:1.4"><span style="color:#ff8a80;font-weight:700">%s</span><br><br>%s</span>' % (who, d.replace("<br>", "<br><br>")), f))
    arrows = [(30 + i * (cw + gap) + cw - 4, 150, 30 + (i + 1) * (cw + gap) + 4, 150, "", "", (i + 1, i + 2)) for i in range(4)]
    diagram(page, "lifecycle", "Create, deploy, run, scale, govern",
            "who does each, which objects they touch, and the files that hold them",
            boxes, arrows, [[c[0]] for c in cols])


def identity(page):
    boxes = [
        B("spire", 30, 112, 380, 190, "SPIRE server · ZTWIM", "Trust domain rome.narlabs.io. Signs JWT-SVIDs; the SPIRE agent on each node hands them to pods through a CSI socket.", "303 · 01-ztwim-operands.yaml"),
        B("rule", 30, 360, 380, 200, "ClusterSPIFFEID", "Only pods labelled boundary-role: supervisor in openshell-303. ID = the owning Sandbox's name.", "303 · 06-sandbox-spiffeid.yaml"),
        B("sbxa", 470, 104, 600, 470, "Sandbox sbx-a · namespace openshell-303", g=True),
        B("agent", 490, 146, 560, 138, "agent pod", "OpenClaw and curl. No token in env, no SPIFFE socket: it can prove nothing.", "303 · 12-lab-agent-job.yaml"),
        B("sup", 490, 340, 560, 218, "supervisor pod", "Holds the SVID spiffe://rome.narlabs.io/ns/openshell-303/sandbox/default--sbx-a. The provider's token_grant trades it for a token and adds Authorization: Bearer on the way out.", "303 · 05-openshell-303-values.yaml (0.1.11) · 09: tools-profile.yaml"),
        B("kc", 1150, 112, 340, 230, "Keycloak · realm agents", "Client sandbox-a authenticates with a federated JWT whose subject is sbx-a's SPIFFE ID. Token: azp=sandbox-a, 5 min.", "303 · 04-keycloak-realm.yaml · kc-client.sh"),
        B("gw", 1150, 404, 340, 200, "tools-303 gateway", "Kuadrant AuthPolicy (Authorino): signature from the realm, iss = agents, azp = sandbox-a.", "303 · 08-tools-gateway.yaml"),
        B("tool", 1540, 404, 300, 200, "noc-telemetry MCP", "101's tool server, unchanged. It never sees who the agent is: the gateway decided.", "agent-school:8000/mcp"),
        B("sbxb", 470, 640, 600, 180, "Sandbox sbx-b", "Same image, same policy, same provider. Its own ID, so its own client, so a token with azp=sandbox-b."),
        B("ev", 1150, 664, 690, 156, "Evidence on Rome", "No token: 401 · sbx-a: 200 · sbx-b: 403 · agent pods hold nothing · client disabled: 502 after about 50 s (60 s token cache).", "303 · QA/lab303-identity.log, lab303-revocation.log"),
    ]
    arrows = [
        (220, 360, 220, 302, "registers", "", (1,)),
        (410, 250, 488, 400, "JWT-SVID", "", (1, 2), (470, 300)),
        (770, 340, 770, 286, "dials :5500", "", (2, 5)),
        (1052, 384, 1148, 274, "SVID", "", (3,), (1072, 312)),
        (1150, 320, 1054, 430, "token", "", (3,), (1136, 424)),
        (1050, 500, 1148, 500, "Bearer", "", (4,)),
        (1490, 504, 1538, 504, "200", "", (4,)),
        (1070, 730, 1148, 592, "403", "deny", (6,)),
    ]
    steps = [["spire", "rule"], ["sup"], ["kc"], ["gw", "tool"], ["agent"], ["sbxb", "ev"]]
    diagram(page, "identity", "Identity: which agent is calling?",
            "course 303 on OpenShell 0.1.11: a SPIFFE ID per sandbox, a token per ID, a decision at the tool's gateway",
            boxes, arrows, steps)


def main(only=None):
    OUT.mkdir(exist_ok=True)
    panels = json.loads((HERE / "panels.json").read_text())
    with sync_playwright() as pw:
        b = pw.chromium.launch()
        page = b.new_page(viewport={"width": W, "height": H}, device_scale_factor=1)
        import k8s_diagrams
        k8s_diagrams.setup(B, diagram)
        for name, fn in (("parts", parts), ("loop", loop), ("blueprint", blueprint),
                         ("lifecycle", lifecycle), ("identity", identity)) + k8s_diagrams.ALL:
            if not only or name in only:
                fn(page)
        render_panels(page, panels, only)
        b.close()


if __name__ == "__main__":
    import sys
    main(set(sys.argv[1:]) or None)
