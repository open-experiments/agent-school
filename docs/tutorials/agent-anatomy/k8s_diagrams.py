"""Diagrams for the deployment, identity and multi-agent parts of the walkthrough.

Each one matches a drawing in docs/tutorials/agent-deployment/README.md, laid
out wide for the video. make_frames.py renders them; nothing here runs alone.
Boxes: B(key, x, y, w, h, title, text, file, g=group). Arrows: (x0, y0, x1, y1,
label, style, steps lit, label position). Steps: the boxes lit at each cut.
"""
B = diagram = None


def setup(b, d):
    global B, diagram
    B, diagram = b, d


def layers(page):
    boxes = [
        B("sbx", 30, 110, 1360, 720, "Sandbox (OpenShell) · limits what the loop can reach", g=True),
        B("har", 60, 160, 950, 640, "Harness (OpenClaw) · in the agent pod · runs the loop", g=True),
        B("loop", 90, 210, 890, 180, "The loop", "Send the question to the model, run the tools it asks for, add the results, stop when it asks for no more.", "the harness's own code"),
        B("sk", 90, 420, 430, 200, "Skills", "The procedure for a role. The model picks one by its description; the harness reads the file.", "skills/*/SKILL.md"),
        B("cnt", 550, 420, 430, 200, "Count limits", "Max turns: the harness enforces it. The skill's tool budget: guidance the model follows.", "openclaw.json · SKILL.md"),
        B("sup", 1040, 420, 320, 380, "Supervisor pod", "Reach limits: which files, hosts and programs, and which credential is added. It counts nothing.", "policy.yaml · providers"),
        B("model", 1450, 160, 380, 230, "Model", "Decides the next step. Outside the sandbox, behind MaaS.", "Qwen3.6 on vLLM"),
        B("job", 1450, 600, 380, 230, "Job timeout", "An outer clock at the Kubernetes level. Stops everything if the run takes too long.", "activeDeadlineSeconds"),
    ]
    arrows = [(980, 300, 1448, 270, "asks", "", (2,), (1210, 268))]
    steps = [["loop"], ["model"], ["sk"], ["cnt"], ["sup"], ["job"]]
    diagram(page, "layers", "Model, harness, sandbox: three layers",
            "the model decides, the harness does, the sandbox bounds what the harness can reach",
            boxes, arrows, steps, big="mid")


def protocols(page):
    boxes = [
        B("har", 700, 290, 460, 250, "Harness (OpenClaw)", "Builds each request: system prompt, skill list, question, tool results so far.", "agent pod"),
        B("model", 30, 290, 470, 250, "Model, over its own API", "OpenAI-style chat completions to MaaS. The whole context travels here.", "POST /v1/chat/completions"),
        B("mcp", 1380, 140, 450, 230, "Tools over MCP", "The harness lists the tools and calls them: telemetry, runbooks. Results go into the next model request.", "noc-telemetry:8000/mcp"),
        B("http", 1380, 420, 450, 230, "Tools over plain HTTP", "Not every tool is MCP: the root-cause skill reads the knowledge service with curl.", "rca-rag:8201/search"),
        B("note", 30, 640, 1300, 180, "MCP feeds the context; it never carries it to the model",
          "The model never speaks MCP. A tool server can have its own model behind it, and MCP sampling lets a server ask the client for a completion, but the client still makes that call over the model's API."),
    ]
    arrows = [(698, 415, 502, 415, "chat completions", "", (2,), (600, 398)),
              (1162, 360, 1378, 255, "MCP", "", (3,), (1255, 290)),
              (1162, 470, 1378, 535, "HTTP", "", (4,), (1265, 485))]
    steps = [["har"], ["model"], ["mcp"], ["http"], ["note"]]
    diagram(page, "protocols", "Two connections, two protocols",
            "harness to model: the model's API · harness to tools: MCP, or plain HTTP",
            boxes, arrows, steps, big="mid")


def skillpick(page):
    w, xs = 340, [30, 397, 764, 1131, 1498]
    items = [("allow", "1 · The allowlist", "Only the skills it names are visible at all.", "openclaw.json: agents.defaults.skills"),
             ("desc", "2 · Name and description", "Each allowed skill adds two lines to the prompt, from the top of its file.", "SKILL.md front matter"),
             ("match", "3 · The model matches", "It compares the question with the descriptions and picks one, or two.", "\"For why, use 5gcore-rca\""),
             ("read", "4 · The harness reads it", "The model asks for the skill; the harness puts the whole file into the context.", "~/.openclaw/workspace/skills/"),
             ("follow", "5 · Steps become calls", "The model asks for each tool the skill names; the harness makes every call.", "via the supervisor")]
    boxes = [B(k, xs[i], 150, w, 320, t, d, f) for i, (k, t, d, f) in enumerate(items)]
    boxes += [B("one", 30, 560, 890, 230, "One skill per file", "A file has one name and one description. Several procedures packed into one file read as a single skill, and the model cannot choose between them."),
              B("sure", 950, 560, 888, 230, "Need certainty? Decide in configuration", "The choice is the model's judgment. To be sure, narrow the allowlist, or put a router in code in front.")]
    arrows = [(xs[i] + w + 2, 310, xs[i + 1] - 2, 310, "", "", (i + 1, i + 2)) for i in range(4)]
    steps = [[k] for k, *_ in items] + [["one"], ["sure"]]
    diagram(page, "skillpick", "How a skill is chosen",
            "the model decides, the harness does · 401's two skills, as OpenClaw loads them",
            boxes, arrows, steps, big="mid")


def wiring(page):
    boxes = [
        B("job", 30, 120, 300, 150, "Job or CLI", "Asks the gateway for a provider, a sandbox and its policy.", "401 · 01-lab-skills-job.yaml"),
        B("gw", 30, 320, 300, 230, "OpenShell gateway", "Control plane. Creates the Sandbox, keeps providers, receives logs and activity summaries.", "102 · 01-openshell-gateway.yaml"),
        B("ns", 370, 104, 1470, 726, "namespace openshell", g=True),
        B("sbx", 390, 140, 1430, 674, "Sandbox default--rca401 · owns both pods and the Service", g=True),
        B("ap", 410, 180, 640, 618, "Agent pod · network namespace A", g=True),
        B("np", 430, 220, 600, 170, "NetworkPolicy: no egress", "Nothing may leave this pod. Only supervisor pods may come in, on 5500.", "openshell-sandbox-workloads"),
        B("oc", 430, 410, 600, 170, "OpenClaw, a child process", "Runs the loop. No real socket to the outside, only a placeholder key.", "~/.openclaw/openclaw.json"),
        B("pid1", 430, 600, 600, 180, "PID 1 · openshell-sandbox", "Listens on 5500. seccomp traps every connect(); Landlock fences files.", "OpenShell's sandbox runtime"),
        B("sp", 1110, 180, 690, 618, "Supervisor pod os-supervisor-… · network namespace B", g=True),
        B("pol", 1130, 220, 650, 170, "Policy + L7 proxy", "Decides each connection by program and host, and logs ALLOWED and DENIED.", "401 · policy.yaml"),
        B("prov", 1130, 410, 650, 170, "Providers", "Add the MaaS key or the identity token on the way out.", "maas-profile.yaml · 303 tools-profile.yaml"),
        B("link", 1130, 600, 650, 180, "Service os-boundary :5500", "The supervisor dials into the agent pod once, with TLS and a gateway JWT, and keeps the link open.", "102 · MANUAL: how the sandbox sits on Kubernetes"),
    ]
    arrows = [(180, 272, 180, 318, "", "", (1,)),
              (332, 435, 388, 435, "creates", "", (2,), (360, 418)),
              (730, 582, 730, 598, "", "", (4,)),
              (1128, 690, 1032, 690, "5500", "", (8,), (1080, 674))]
    steps = [["job", "gw"], ["sbx"], ["ap"], ["oc", "pid1"], ["np"], ["sp"], ["pol", "prov"], ["link"]]
    diagram(page, "wiring", "Two pods, one link",
            "how the sandbox is created and wired: two network namespaces, joined only by the connection the supervisor opens",
            boxes, arrows, steps, big="mid")


def egress(page):
    w, xs = 330, [30, 400, 770, 1140, 1510]
    items = [("c1", "1 · connect()", "OpenClaw opens a connection to the model or a tool, like any program.", "agent pod"),
             ("c2", "2 · Trapped", "seccomp hands the call to PID 1. No socket is opened.", "agent pod"),
             ("c3", "3 · Over the link", "The request goes to the supervisor on the 5500 connection it opened.", "pod to pod, over CNI"),
             ("c4", "4 · Policy check", "May this program reach this host and port? Read-only or read-write?", "supervisor · policy.yaml"),
             ("c5", "5 · Key added, real call", "The supervisor adds the credential and connects from its own pod.", "MaaS · MCP · knowledge")]
    boxes = [B(k, xs[i], 140, w, 250, t, d, f) for i, (k, t, d, f) in enumerate(items)]
    boxes += [B("deny", 1140, 450, 330, 180, "Not allowed: refused", "Logged as DENIED with the program and the reason. Nothing leaves."),
              B("back", 1510, 450, 330, 180, "Reply, same path back", "Supervisor, 5500 link, PID 1, OpenClaw."),
              B("proxy", 30, 680, 1810, 140, "A forward proxy the agent cannot skip, wired in as a reverse tunnel",
                "No proxy setting to bypass: every connect() is trapped. The policy knows the program. The secret stays with the guard. Every decision is logged.")]
    arrows = [(xs[i] + w + 2, 265, xs[i + 1] - 2, 265, "", "", (i + 1, i + 2)) for i in range(4)]
    arrows += [(1305, 392, 1305, 448, "", "deny", (6,)), (1675, 392, 1675, 448, "", "", (7,))]
    steps = [[k] for k, *_ in items] + [["deny"], ["back"], ["proxy"]]
    diagram(page, "egress", "A call leaving the sandbox",
            "every model call and tool call takes this path",
            boxes, arrows, steps, big="mid")


def policies(page):
    boxes = [
        B("k8s", 30, 110, 880, 520, "Kubernetes NetworkPolicy · pod to pod", g=True),
        B("k1", 50, 150, 840, 100, "Agent pod: no egress at all", ""),
        B("k2", 50, 265, 840, 100, "Only supervisors may come in, on 5500", ""),
        B("k3", 50, 380, 840, 110, "Supervisor pod: egress open on Rome", "Narrow it in production: AdminNetworkPolicy, and EgressFirewall for DNS names."),
        B("k4", 50, 505, 840, 105, "Blind to programs and host names", "It sees pods, namespaces, ports and IPs."),
        B("os", 960, 110, 880, 520, "OpenShell policy · program by program", g=True),
        B("o1", 980, 150, 840, 100, "Files: Landlock in the agent pod", "Read-only system paths, writable /sandbox and /tmp."),
        B("o2", 980, 265, 840, 100, "Network: per program and host", "curl and node get different reach; read-only or read-write."),
        B("o3", 980, 380, 840, 110, "Providers: which credential, where", "The key or token is added by the supervisor, only for the hosts named."),
        B("o4", 980, 505, 840, 105, "Changes on a running sandbox", "openshell policy update, no restart."),
        B("align", 30, 670, 1810, 150, "Align them: Kubernetes is the coarse fence",
          "Make it a superset of every OpenShell rule, plus DNS, the gateway and identity. Generate both from one manifest, and test that what OpenShell allows but Kubernetes blocks still fails."),
    ]
    steps = [["k8s"], ["k1", "k2"], ["k3"], ["k4"], ["os"], ["o1"], ["o2", "o3"], ["o4"], ["align"]]
    diagram(page, "policies", "Two kinds of policy",
            "Kubernetes decides which pod may talk to which pod; OpenShell decides what each program inside may touch",
            boxes, [], steps, big="mid")


def whyos(page):
    boxes = [
        B("k8s", 30, 110, 880, 500, "Kubernetes already gives you", g=True),
        B("k1", 50, 150, 840, 140, "At the pod level", "Security context and SCC: privileged or not, capabilities, UID. A seccomp profile. A read-only root filesystem."),
        B("k2", 50, 310, 840, 140, "Between pods", "NetworkPolicy by pod, namespace and port. RBAC on the API."),
        B("k3", 50, 470, 840, 120, "Use all of it anyway", "OpenShell assumes you do."),
        B("os", 960, 110, 880, 500, "OpenShell adds, inside the pod", g=True),
        B("o1", 980, 150, 410, 210, "Per program", "curl and node in one pod get different reach."),
        B("o2", 1410, 150, 410, 210, "By host name, logged", "Layer seven, every call with its program and rule."),
        B("o3", 980, 380, 410, 210, "The secret stays outside", "A Kubernetes Secret is readable by the agent's process. A provider is not."),
        B("o4", 1410, 380, 410, 210, "Live policy, own identity", "Change reach on a running sandbox; a SPIFFE ID per sandbox."),
        B("trade", 30, 650, 1810, 170, "The trade-off",
          "Another component, still 0.1.x. Without it you would assemble an Istio egress gateway, Vault and Kata yourself, and a sidecar shares the agent's network namespace. Use it when the agent runs code or must never hold credentials."),
    ]
    steps = [["k8s"], ["k1", "k2"], ["o1"], ["o2"], ["o3"], ["o4"], ["trade"]]
    diagram(page, "whyos", "Why OpenShell, when Kubernetes has policy?",
            "Kubernetes stops at the pod; OpenShell works inside it",
            boxes, [], steps, big="mid")


def isolation(page):
    w = 590
    boxes = [
        B("plain", 30, 110, w, 420, "Plain container (Rome today)", "Shares the node's kernel. Landlock, seccomp and the two pods bound what the agent does, but a kernel exploit would cross the boundary.", "runc"),
        B("gvisor", 30 + w + 20, 110, w, 420, "gVisor", "A small kernel in user space intercepts every syscall. Process isolation, no hardware boundary. Low overhead.", "RuntimeClass gvisor"),
        B("kata", 30 + 2 * (w + 20), 110, w, 420, "Kata (OpenShift sandboxed containers)", "Each pod runs in a lightweight VM with its own guest kernel. The strongest wall; costs a VM boot and memory, and needs nodes that run VMs.", "RuntimeClass kata"),
        B("best", 30, 570, 1810, 250, "Best practice: both layers",
          "Policy, providers and identity on every agent, because they govern what it does. A VM boundary on pods that run code the agent wrote. OpenShell sets it per sandbox (runtime_class_name) or for all of them (Helm server.defaultRuntimeClassName) since 0.1.2; 0.1.11 adds supervisor_runtime_class_name. Not yet tried on Rome.",
          "OpenShell v0.1.12 · deploy/helm/openshell/values.yaml"),
    ]
    steps = [["plain"], ["gvisor"], ["kata"], ["best"]]
    diagram(page, "isolation", "Is the sandbox a VM?",
            "no: two containers on the node's kernel. For agents that run code, add a stronger runtime underneath",
            boxes, [], steps, big="mid")


def turnflow(page):
    mx, mw, ex, ew = 330, 320, 50, 262
    ry = [140, 240, 340, 440, 540, 640]
    boxes = [
        B("pod", 30, 104, 900, 636, "Agent pod · the loop", g=True),
        B("start", mx, ry[0], mw, 64, "Turn starts", ""),
        B("model", mx, ry[1], mw, 64, "Model call", ""),
        B("ask", mx, ry[2], mw, 64, "Tool asked?", ""),
        B("run", mx, ry[3], mw, 64, "Run the tool", ""),
        B("lim", mx, ry[4], mw, 64, "Limit hit?", ""),
        B("hard", mx, ry[5], mw, 64, "Hard stop", ""),
        B("ans", ex, ry[2], ew, 64, "Final answer", ""),
        B("gate", ex, ry[3], ew, 64, "Gate (optional)", ""),
        B("done", ex, ry[4], ew, 64, "Done, hand over", ""),
        B("eval", 30, 756, 900, 80, "Offline evaluation, outside the loop", "A judge grades traces after the run; it stops nothing."),
        B("sp", 1000, 104, 400, 636, "Supervisor pod", g=True),
        B("sm", 1020, 225, 360, 100, "Model call out", "policy check, MaaS key"),
        B("st", 1020, 425, 360, 100, "Tool call out", "policy check, token"),
        B("sid", 1020, 590, 360, 120, "Holds the sandbox's SVID", "traded at Keycloak for the token"),
        B("out", 1460, 104, 380, 636, "Outside the sandbox", g=True),
        B("maas", 1480, 200, 340, 120, "MaaS → vLLM", "the model"),
        B("mcp", 1480, 360, 340, 110, "MCP servers", "via the MCP gateway"),
        B("kn", 1480, 490, 340, 110, "Knowledge", "HTTP, read-only"),
    ]
    cx = mx + mw // 2
    arrows = [(cx, ry[i] + 66, cx, ry[i + 1] - 2, "", "", (i + 1,)) for i in range(5)]
    arrows += [(mx - 2, ry[2] + 32, ex + ew + 2, ry[2] + 32, "", "", (6,)),
               (ex + ew // 2, ry[2] + 66, ex + ew // 2, ry[3] - 2, "", "", (6,)),
               (ex + ew // 2, ry[3] + 66, ex + ew // 2, ry[4] - 2, "", "", (6,)),
               (mx + mw + 16, ry[4] + 32, mx + mw + 16, ry[1] + 50, "again", "", (4,), (mx + mw + 26, ry[2] + 60)),
               (mx + mw + 2, ry[1] + 22, 1018, 265, "", "", (7,)), (mx + mw + 2, ry[3] + 32, 1018, 472, "", "", (7,)),
               (1382, 275, 1478, 260, "", "", (8,)), (1382, 460, 1478, 415, "", "", (8,)), (1382, 490, 1478, 545, "", "", (8,))]
    steps = [["start", "model"], ["ask"], ["run"], ["lim"], ["hard"], ["ans", "gate", "done"], ["sm", "st", "sid"], ["maas", "mcp", "kn"], ["eval"]]
    diagram(page, "turnflow", "One turn, end to end",
            "the loop and its exits inside the agent pod; every call out through the supervisor",
            boxes, arrows, steps, big="mid")


def trustdomain(page):
    boxes = [
        B("g1", 30, 110, 590, 200, "SPIFFE · the standard", "Secure Production Identity Framework For Everyone: an identity software can prove."),
        B("g2", 640, 110, 590, 200, "SVID · the document", "SPIFFE Verifiable Identity Document: a signed X.509 certificate or JWT. 303 uses a JWT, 5 minutes."),
        B("g3", 1250, 110, 590, 200, "SPIRE · the runtime", "A server that signs SVIDs, an agent per node that checks which pod asks. On OpenShift: ZTWIM."),
        B("p1", 30, 360, 250, 210, "spiffe://", "the scheme"),
        B("p2", 300, 360, 500, 210, "rome.narlabs.io", "Trust domain: the root of trust, one SPIRE server's keys. Usually one per cluster or organisation."),
        B("p3", 820, 360, 500, 210, "/ns/openshell-303", "The namespace: the tenant shows up here, in the path."),
        B("p4", 1340, 360, 500, 210, "/sandbox/default--sbx-a", "The sandbox: one ID per agent."),
        B("n1", 30, 620, 890, 200, "Authorize by the path", "A rule such as: anything under /ns/tenant-a may call this tool. Keycloak and the gateway read the ID, not the namespace."),
        B("n2", 950, 620, 890, 200, "Hard separation between tenants", "Give each tenant its own trust domain and SPIRE server, so one tenant's keys can never vouch for another; federate where they must trust each other."),
    ]
    steps = [["g1"], ["g2"], ["g3"], ["p1", "p2"], ["p3"], ["p4"], ["n1"], ["n2"]]
    diagram(page, "trustdomain", "Reading a SPIFFE ID",
            "the trust domain is the root of trust; the tenant boundary is in the path",
            boxes, [], steps, big="mid")


def multiagent(page):
    boxes = [
        B("sa", 30, 110, 560, 250, "Sandbox A · agent A", g=True),
        B("la", 50, 150, 240, 190, "Agent pod", "the loop, no egress"),
        B("supa", 330, 150, 240, 190, "Supervisor A", "policy A, token for A"),
        B("idn", 30, 410, 530, 120, "SPIRE + Keycloak", "One SVID per sandbox, one token per SVID."),
        B("sb", 30, 580, 560, 250, "Sandbox B · agent B", g=True),
        B("lb", 50, 620, 240, 190, "Agent pod", "the loop, no egress"),
        B("supb", 330, 620, 240, 190, "Supervisor B", "policy B, token for B"),
        B("ai", 1040, 110, 360, 260, "AI gateway", "Quotas per team, routes each request to a model, guardrails, failover, metering.", "Praxis in front of MaaS"),
        B("mem", 1040, 400, 360, 160, "Shared memory", "Task state, case memory, scoped by token."),
        B("mcp", 1040, 590, 360, 240, "MCP gateway", "One URL and a catalog; checks the token; allows per tool, per agent."),
        B("mods", 1470, 110, 370, 260, "Models", "Qwen3.6 and Gemma 4 on vLLM, a small CPU model."),
        B("tools", 1470, 590, 370, 240, "MCP servers", "Telemetry, runbooks, playbooks."),
    ]
    arrows = [(292, 245, 328, 245, "", "", (1,)), (292, 715, 328, 715, "", "", (1,)),
              (450, 408, 450, 342, "", "", (2,)), (450, 532, 450, 618, "", "", (2,)),
              (572, 200, 1038, 200, "", "", (3,)), (572, 660, 1038, 320, "", "", (3,)),
              (572, 300, 1038, 650, "", "", (4,)), (572, 760, 1038, 760, "", "", (4,)),
              (1402, 240, 1468, 240, "", "", (3,)), (1402, 710, 1468, 710, "", "", (4,)),
              (1220, 588, 1220, 562, "", "", (5,))]
    steps = [["sa", "sb"], ["idn"], ["ai", "mods"], ["mcp", "tools"], ["mem"]]
    diagram(page, "multiagent", "Many agents, shared gateways (target design)",
            "each supervisor guards its agent's way out; the gateways guard the shared services' way in",
            boxes, arrows, steps, big="mid")


def guards(page):
    w = 590
    cols = [("sv", "Supervisor", "the agent's side, one per sandbox", "One agent: its programs, hosts and credentials.", "Where this agent may go, with which key or token."),
            ("aig", "AI gateway", "the models' side, shared", "Every agent's model traffic.", "Quotas, which model serves a request, guardrails, cost."),
            ("mcg", "MCP gateway", "the tools' side, shared", "Every agent's tool calls.", "Which tools each identity may call, at what rate.")]
    boxes = []
    for i, (k, t, sits, sees, dec) in enumerate(cols):
        x = 30 + i * (w + 20)
        boxes.append(B(k, x, 110, w, 520, t, "<b>Sits on</b> " + sits + "<br><br><b>Sees</b> " + sees + "<br><br><b>Decides</b> " + dec))
    boxes.append(B("both", 30, 670, 1810, 150, "You need both kinds",
                   "The supervisor alone cannot do quotas, routing or per-tool rules. The gateways alone cannot stop a compromised agent going anywhere else."))
    steps = [["sv"], ["aig"], ["mcg"], ["both"]]
    diagram(page, "guards", "Who guards what", "three policy points, each on a different side of the call",
            boxes, [], steps, big="mid")


def memory(page):
    boxes = [
        B("k1", 30, 110, 590, 260, "Shared task state", "Where a job stands and what each step produced. 301's four agents keep nothing locally and write stage records to Redis.", "301 · externalized state store"),
        B("k2", 640, 110, 590, 260, "Long-term memory", "What past runs learned: diagnoses, decisions, outcomes. A database or vector index the agents search.", "401 · module 2, planned"),
        B("k3", 1250, 110, 590, 260, "Shared knowledge", "Runbooks and specs: read-only retrieval, not really memory.", "201 · rca-rag"),
        B("d1", 30, 420, 890, 220, "State the harness owns: direct", "Checkpoints and session state go straight to the store with the harness's own credentials. In a sandbox, still through the supervisor, with its own rule."),
        B("d2", 950, 420, 890, 220, "Memory the model reads and writes: behind a service", "A memory MCP server behind the MCP gateway: scoped by identity, who wrote what, validated, audited."),
        B("risk", 30, 680, 1810, 140, "Shared memory is shared attack surface",
          "Course 304: a directive saved in one session came back in a later one, until each session started from a reviewed copy. Control who may write, keep guidance apart from evidence, and record where every entry came from."),
    ]
    steps = [["k1"], ["k2"], ["k3"], ["d1"], ["d2"], ["risk"]]
    diagram(page, "memory", "Memory and context shared between agents",
            "the agent pod keeps nothing; what it must remember lives outside, and is governed",
            boxes, [], steps, big="mid")


ALL = (("layers", layers), ("protocols", protocols), ("skillpick", skillpick), ("wiring", wiring),
       ("egress", egress), ("policies", policies), ("whyos", whyos), ("isolation", isolation),
       ("turnflow", turnflow), ("trustdomain", trustdomain), ("multiagent", multiagent),
       ("guards", guards), ("memory", memory))
