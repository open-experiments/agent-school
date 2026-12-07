#!/usr/bin/env python3
"""Build Agent School lab tapes (tapeVersion 2) from a Rome RHOAI 3.6 capture.

Usage: build-tapes.py <course> <raw-tape.json[.gz]> <manual.md> <out.json>

Reads a raw capture made with shared/tapes/capture/capture.js (resources,
logs, cluster-scoped objects, the MLflow export) and slices it into one tape
per course for docs/portal/index.html. Rules, from shared/tapes/TAPE-SCHEMA.md:

- Steps mirror the course MANUAL.md (titles and Why/Do/Expect are parsed
  from it), so manual and lab stay in lockstep.
- Terminal output is a captured log wherever the pod survived to capture
  time. `oc apply`/`oc create` echoes are deterministic CLI lines and are
  marked reconstructed, as are short status listings rebuilt from the
  captured objects.
- Nothing shown is invented: dashboard panels render captured objects,
  MLflow runs and traces.
"""
import gzip, json, re, sys

# ------------------------------------------------------------------ input
def load_raw(path):
    """One capture, or several joined with commas (base,newer): a later
    capture replaces earlier ones namespace by namespace, adds its logs, and
    brings its own MLflow export. Suffixes: file.gz:ns1+ns2 takes only those
    namespaces' resources; file.gz:mlflow takes only the MLflow export."""
    raws = []
    for p in path.split(','):
        p, _, only = p.partition(':')        # file.gz:ns1+ns2 takes just those namespaces
        op = gzip.open if p.endswith('.gz') else open
        with op(p, 'rt') as f:
            raws.append((json.load(f), set(only.split('+')) if only else None))
    raw = raws[0][0]
    for r, only in raws[1:]:
        if only == {'mlflow'}:               # newer MLflow data only (e.g. a re-run eval)
            raw.setdefault('rest', {})['mlflow'] = r['rest']['mlflow']
            continue
        if only:                             # a platform refresh: resources only, no logs or MLflow
            raw['resources'].update({ns: v for ns, v in r['resources'].items() if ns in only})
            continue
        raw['resources'].update(r['resources'])
        raw['logs'].update(r['logs'])
        if (r.get('rest') or {}).get('mlflow'):
            raw.setdefault('rest', {})['mlflow'] = r['rest']['mlflow']
        raw['capturedAt'] = max(raw['capturedAt'], r['capturedAt'])
    return raw


def parse_manual(path):
    """[{n, title, why, do, expect}] from a MANUAL.md (## Step N: title)."""
    with open(path, encoding='utf-8') as f:
        text = f.read() + '\n## end\n'
    steps = []
    for m in re.finditer(r'^## Step (\d+)(?: \(optional\))?: (.+?)$(.*?)(?=^## )', text, re.M | re.S):
        n, title, body = int(m.group(1)), m.group(2).strip(), m.group(3)
        def grab(tag):
            mm = re.search(r'\*\*' + tag + r'[^*]*\*\*:?\s*(.*?)(?=\n\*\*(?:Why|Do|Expect)|\n## |\Z)', body, re.S)
            return mm.group(1).strip() if mm else ''
        steps.append({'n': n, 'title': title, 'why': grab('Why'), 'do': grab('Do'), 'expect': grab('Expect')})
    return steps


# ------------------------------------------------------------------ helpers
NOISE = re.compile(r'(InsecureRequestWarning|warnings\.warn\(|\[notice\]|RuntimeWarning: Saving dataset|'
                   r'^\s*$|runtime_resources/pip/|DeprecationWarning|^\s+nf\s+=\s+Entity)')


def strip_ts(line):
    line = re.sub(r'^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?Z\s?', '', line)
    return re.sub(r'\x1b\[[0-9;]*m', '', line)


def log_lines(raw, key_sub, head=0, tail=0, keep=None, drop_noise=True, since=None, until=None):
    """A captured log as [[t_ms, line], ...] with gaps capped for replay.
    keep: regex, only lines matching it; since/until: ISO prefixes on the
    capture timestamp (for shared, long-running pods)."""
    key = next((k for k in raw['logs'] if key_sub in k), None)
    if not key:
        return None
    rows = []
    for l in raw['logs'][key].split('\n'):
        ts = l[:19]
        if since and ts < since: continue
        if until and ts > until: continue
        t = strip_ts(l)
        if drop_noise and NOISE.search(t): continue
        if keep and not re.search(keep, t): continue
        rows.append(t[:400])
    if head and tail and len(rows) > head + tail:
        rows = rows[:head] + ['... [%d lines elided] ...' % (len(rows) - head - tail)] + rows[-tail:]
    elif tail and len(rows) > tail:
        rows = rows[-tail:]
    out, t = [], 0
    for l in rows:
        out.append([t, l])
        t += min(350, 120 + len(l) // 3)
    return out


def items(raw, ns, plural):
    return raw['resources'].get(ns, {}).get(plural, [])


def find(raw, ns, plural, prefix):
    return next((it for it in items(raw, ns, plural) if it['metadata']['name'].startswith(prefix)), None)


def cond(obj, typ):
    return next((c.get('status') == 'True' for c in (obj.get('status') or {}).get('conditions', []) if c.get('type') == typ), False)


def slim(obj, kind):
    return {'kind': kind, 'metadata': {k: obj['metadata'].get(k) for k in ('name', 'namespace', 'creationTimestamp')},
            'status': {k: v for k, v in (obj.get('status') or {}).items() if k in ('phase', 'succeeded', 'jobStatus', 'readyReplicas', 'availableReplicas')}}


def C(cmd, *out, log=None, recon=True):
    """One terminal command: either a captured log (log=key) or echo lines."""
    if log is not None:
        return {'cmd': cmd, 'log': log}
    return {'cmd': cmd, 'out': [[i * 260, l] for i, l in enumerate(out)], 'reconstructed': recon}


def step(course, S, n, cmds, panel, note, reveal=None, check=None):
    s = S[n - 1]
    st = {'id': f'{course}-{n}', 'n': n, 'title': s['title'], 'why': s['why'], 'do': s['do'], 'expect': s['expect'],
          'cmds': cmds, 'action': {'label': s['title']},
          'playback': {'dashboard': {'panel': panel, 'note': note},
                       'reconstructed': any(c.get('reconstructed') for c in cmds) and not any('log' in c for c in cmds)}}
    if reveal: st['playback']['reveal'] = reveal
    if check: st['check'] = check
    return st


# ------------------------------------------------------------------ platform assets (shared by all courses)
def platform_assets(raw):
    """What the 3.6 dashboard shows outside a course project: served models,
    MaaS plans, the AI gateway, MCP servers."""
    maas_refs = {m['metadata']['name'] for m in items(raw, 'telco-aix', 'maasmodelrefs')}
    hw = {'redhataiqwen36-35b-a3b-fp8': 'NVIDIA RTX 4090D · GPU 1', 'gemma4-26b-a4b-it-fp8': 'NVIDIA RTX 4090D · GPU 2',
          'small-cpu': 'CPU only (16 cores)'}
    names = {'redhataiqwen36-35b-a3b-fp8': 'Qwen3.6-35B-A3B (FP8)', 'gemma4-26b-a4b-it-fp8': 'Gemma 4 26B-A4B-it (FP8)',
             'small-cpu': 'Granite 4.0 H Tiny (CPU)'}
    models = []
    for m in items(raw, 'telco-aix', 'llminferenceservices'):
        n = m['metadata']['name']
        refs = [r['name'] for r in (((m.get('spec') or {}).get('router') or {}).get('gateway') or {}).get('refs', [])]
        models.append({'name': n, 'display': names.get(n, n), 'namespace': 'telco-aix', 'ready': cond(m, 'Ready'),
                       'hardware': hw.get(n, ''), 'gateways': refs, 'maas': n in maas_refs,
                       'maasId': f'publishers/telco-aix/models/{n}' if n in maas_refs else None,
                       'behindAIGateway': n == 'small-cpu'})
    plans = []
    for s in items(raw, 'models-as-a-service', 'maassubscriptions'):
        sp = s.get('spec') or {}
        plans.append({'name': s['metadata']['name'], 'costCenter': (sp.get('tokenMetadata') or {}).get('costCenter'),
                      'models': [{'name': r['name'], 'limit': (r.get('tokenRateLimits') or [{}])[0].get('limit'),
                                  'window': (r.get('tokenRateLimits') or [{}])[0].get('window')} for r in sp.get('modelRefs', [])]})
    gw = {'url': 'http://praxis.ai-gateway.svc.cluster.local:8080/v1',
          'deployments': [d['metadata']['name'] for d in items(raw, 'ai-gateway', 'deployments')]}
    return {'models': models, 'maasPlans': plans, 'aiGateway': gw}


def mcp_assets(raw, ns='agent-school', check_log='mcp-gateway-check'):
    tools = []
    lg = log_lines(raw, check_log, keep=r'^tools through the gateway')
    if lg:
        tools = re.findall(r"'([a-z_]+)'", lg[0][1])
    servers = []
    for m in items(raw, ns, 'mcpservers'):
        url = (m.get('status') or {}).get('url') or ((m.get('status') or {}).get('address') or {}).get('url', '')
        pre = {'noc-telemetry': 'telemetry_', 'noc-runbooks': 'runbooks_'}.get(m['metadata']['name'], '')
        servers.append({'name': m['metadata']['name'], 'namespace': ns, 'url': url, 'ready': cond(m, 'Ready'),
                        'tools': [t[len(pre):] for t in tools if pre and t.startswith(pre)]})
    return {'servers': servers, 'gatewayUrl': 'http://mcp-gateway-openshift-default.mcp-system.svc.cluster.local:8080/mcp',
            'gatewayTools': tools}


def _attr(span, k):
    v = (span.get('attributes') or {}).get(k)
    if isinstance(v, str):
        try:
            return json.loads(v)
        except ValueError:
            return v            # not JSON: keep the raw string
    return v


def trace_summary(t, max_spans=24):
    info, spans = t.get('info') or {}, (t.get('data') or {}).get('spans') or []
    out = {'id': info.get('trace_id'), 'time': info.get('request_time'), 'state': info.get('state'),
           'ms': info.get('execution_duration_ms'),
           'request': (info.get('request_preview') or '')[:300], 'response': (info.get('response_preview') or '')[:400],
           'assessments': [], 'spans': []}
    t0 = min((int(s.get('start_time_unix_nano') or 0) for s in spans), default=0)
    for s in spans[:max_spans]:
        st, en = int(s.get('start_time_unix_nano') or 0), int(s.get('end_time_unix_nano') or 0)
        inp, outp = _attr(s, 'mlflow.spanInputs'), _attr(s, 'mlflow.spanOutputs')
        out['spans'].append({'name': s.get('name'), 'type': _attr(s, 'mlflow.spanType') or '', 'parent': bool(s.get('parent_span_id')),
                             'startMs': (st - t0) // 1_000_000, 'ms': (en - st) // 1_000_000,
                             'in': json.dumps(inp)[:220] if inp is not None else '',
                             'out': json.dumps(outp)[:220] if outp is not None else ''})
    latest = {}
    for a in sorted(info.get('assessments') or [], key=lambda a: str(a.get('create_time') or a.get('last_update_time') or '')):
        latest[a.get('assessment_name') or a.get('name')] = a   # re-judged traces keep only the newest verdict
    for name, a in latest.items():
        out['assessments'].append({'name': name, 'value': (a.get('feedback') or {}).get('value'),
                                   'rationale': (a.get('rationale') or '')[:400]})
    return out


def mlflow_assets(raw, names, n_runs=10, n_traces=3):
    exps = []
    for e in (raw['rest'].get('mlflow') or {}).get('experiments', []):
        if e['meta']['name'] not in names: continue
        runs = [{'info': r['info'], 'data': {'metrics': dict(list((r['data'].get('metrics') or {}).items())[:6]),
                                             'params': dict(list((r['data'].get('params') or {}).items())[:6])}}
                for r in e.get('runs', [])[:n_runs]]
        traces = [trace_summary(t) for t in e.get('traces', [])[:n_traces] if 'info' in t]
        exps.append({'meta': {'name': e['meta']['name'], 'experiment_id': e['meta']['experiment_id']},
                     'runs': runs, 'traces': traces})
    return {'experiments': exps}


def jobs_timeline(raw, ns, spec):
    """spec: [(name_prefix, after_step, label)] → rows from captured Jobs/RayJobs."""
    rows = []
    for prefix, after, label in spec:
        j = find(raw, ns, 'jobs', prefix) or find(raw, ns, 'rayjobs', prefix)
        if not j: continue
        st = j.get('status') or {}
        status = 'Succeeded' if st.get('succeeded') or st.get('jobStatus') == 'SUCCEEDED' else ('Failed' if st.get('failed') else 'Running')
        rows.append({'name': j['metadata']['name'], 'status': status + (f' ({label})' if label else ''), 'after': after})
    return rows


# ------------------------------------------------------------------ 101
def build_101(raw, S):
    ns = 'agent-school'
    A = {'resources': {}, 'logs': {}}
    put = lambda key, plural, prefix, kind: A['resources'].__setitem__(key, slim(find(raw, ns, plural, prefix), kind)) if find(raw, ns, plural, prefix) else None
    put('sa', 'serviceaccounts', 'noc-assistant', 'ServiceAccount')
    put('cronjob', 'cronjobs', 'noc-sweep', 'CronJob')
    put('cm-llm', 'configmaps', 'llm-endpoint', 'ConfigMap')
    put('cm-mlflow', 'configmaps', 'mlflow-tracking', 'ConfigMap')
    put('cm-feast-client', 'configmaps', 'feature-store-client', 'ConfigMap')
    put('localqueue', 'localqueues', 'agent-school-queue', 'LocalQueue')
    put('featurestore', 'featurestores', 'fivegprod', 'FeatureStore')
    put('feast-pod', 'pods', 'feast-fivegprod', 'Pod')
    put('pvc-online', 'persistentvolumeclaims', 'feast-fivegprod-online', 'PersistentVolumeClaim')
    put('pvc-registry', 'persistentvolumeclaims', 'feast-fivegprod-registry', 'PersistentVolumeClaim')
    rj = next((r for r in items(raw, ns, 'rayjobs') if r['metadata']['name'] == 'anomaly-contamination-sweep'), None)
    if rj:
        A['resources']['rayjob'] = slim(rj, 'RayJob'); A['resources']['rayjob']['spec'] = {'entrypoint': rj['spec'].get('entrypoint', '')}
    wl = next((w for w in items(raw, ns, 'workloads') if w['metadata']['name'].startswith('rayjob-anomaly-contamination-sweep-')
               and not w['metadata']['name'].startswith('rayjob-anomaly-contamination-sweep-5')), None)
    if wl: A['resources']['kueue-workload'] = slim(wl, 'Workload')
    for m in items(raw, ns, 'mcpservers'):
        A['resources']['mcp-' + m['metadata']['name']] = slim(m, 'MCPServer')

    asks = sorted((j for j in items(raw, ns, 'jobs') if j['metadata']['name'].startswith('noc-ask-')),
                  key=lambda j: j['metadata'].get('creationTimestamp', ''))
    ask = asks[-1]['metadata']['name'] if asks else 'noc-ask'          # the newest run
    A['logs']['build'] = log_lines(raw, 'noc-assistant-5-build/docker-build', head=8, tail=30)
    A['logs']['feast-bootstrap'] = log_lines(raw, 'feast-bootstrap-')
    A['logs']['feast-saveds'] = log_lines(raw, 'feast-save-datasets-')
    A['logs']['ask'] = log_lines(raw, ask + '-')
    # the route checker's lines for this agent run (timestamps from the capture)
    ask_job = find(raw, ns, 'jobs', ask)
    t0 = ((ask_job or {}).get('status') or {}).get('startTime', '')[:19]
    t1 = ((ask_job or {}).get('status') or {}).get('completionTime', '')[:19]
    A['logs']['route'] = log_lines(raw, 'route-checker-', since=t0 or None, until=t1 or None)
    A['logs']['ray-submit'] = log_lines(raw, 'anomaly-contamination-sweep-ckc4v/ray-job-submitter',
                                        keep=r'(submitted successfully|Connected to Ray cluster|^cluster:|\[best\]|View run|View experiment|succeeded)')
    A['logs']['mcp-register'] = log_lines(raw, 'mcp-register-', keep=r'(created|exists|MCP_REGISTRY|registered|tools)')
    A['logs']['mcp-check'] = log_lines(raw, 'mcp-gateway-check-')

    A.update(platform_assets(raw))
    A['mcp'] = mcp_assets(raw)
    A['mlflow'] = mlflow_assets(raw, ('101-noc-assistant', '5gprod-anomaly-sweep'))
    A['registry'] = [m for m in (raw['rest'].get('mlflow') or {}).get('registered_models', []) if 'anomaly' in m.get('name', '')]
    A['featureViews'] = [{'name': 'amf_kpis', 'store': 'fivegprod', 'features': 46, 'storeType': 'Online'},
                         {'name': 'smf_kpis', 'store': 'fivegprod', 'features': 34, 'storeType': 'Online'},
                         {'name': 'upf_kpis', 'store': 'fivegprod', 'features': 38, 'storeType': 'Online'}]
    sd = log_lines(raw, 'feast-save-datasets-', keep=r'^datasets:')
    A['savedDatasets'] = re.findall(r"'([a-z_]+)'", sd[0][1]) if sd else []
    A['jobsTimeline'] = jobs_timeline(raw, ns, [('feast-bootstrap', 5, ''), ('feast-save-datasets', 5, ''), (ask, 6, ''),
                                                ('anomaly-contamination-sweep', 7, 'RayJob'), ('mcp-register', 8, ''),
                                                ('mcp-gateway-check', 8, '')])
    srv = 'https://api.rome.narlabs.io:6443'
    R = 'oc apply -f 101-noc-assistant/deploy/ocp/rome'
    steps = [
        step('101', S, 1, [
            C('oc new-project agent-school', f'Now using project "agent-school" on server "{srv}".'),
            C('oc label ns agent-school kueue.openshift.io/managed=true opendatahub.io/dashboard=true opendatahub.io/feast=true',
              'namespace/agent-school labeled')],
            'resources', 'Project agent-school appears with its three labels.'),
        step('101', S, 2, [
            C('oc apply -f shared/manifests/rome/rhoai-3.6/maas-keys.yaml   # mints the MaaS key into llm-credentials',
              'job.batch/maas-keyminter created', 'secret/llm-credentials configured (key minted on plan agents-standard)'),
            C('oc apply -f llm-endpoint.yaml -f mlflow-tracking.yaml -f feature-store-client.yaml   # the Import YAML block',
              'configmap/llm-endpoint created', 'configmap/mlflow-tracking created', 'configmap/feature-store-client created')],
            'resources', 'The agent\'s whole configuration: a MaaS key in a Secret (never shown), the AI gateway URL, '
                         'and two optional ConfigMaps for tracing and the live feature store.',
            reveal=['cm-llm', 'cm-mlflow', 'cm-feast-client'],
            check={'asset': 'cm-llm', 'path': 'metadata.name', 'equals': 'llm-endpoint'}),
        step('101', S, 3, [
            C('oc apply -f 101-noc-assistant/deploy/ocp/base/serviceaccount.yaml', 'serviceaccount/noc-assistant created'),
            C('oc apply -f 101-noc-assistant/deploy/ocp/base/imagestream-buildconfig.yaml',
              'imagestream.image.openshift.io/noc-assistant created', 'buildconfig.build.openshift.io/noc-assistant created'),
            C('oc apply -f 101-noc-assistant/deploy/ocp/base/cronjob-noc-sweep.yaml', 'cronjob.batch/noc-sweep created'),
            C('oc start-build noc-assistant --follow', log='build')],
            'resources', 'ServiceAccount noc-assistant (the agent identity) and the suspended noc-sweep CronJob. '
                         'The build log is the real recorded build.',
            reveal=['sa', 'cronjob'], check={'asset': 'sa', 'path': 'metadata.name', 'equals': 'noc-assistant'}),
        step('101', S, 4, [
            C(f'{R}/mlflow-rbac.yaml', 'rolebinding.rbac.authorization.k8s.io/noc-assistant-mlflow created'),
            C(f'{R}/mlflow-workspace-rbac.yaml', 'rolebinding.rbac.authorization.k8s.io/agent-school-serviceaccounts-mlflow created'),
            C(f'{R}/kueue.yaml', 'localqueue.kueue.x-k8s.io/agent-school-queue created'),
            C(f'{R}/featurestore-fivegprod.yaml', 'featurestore.feast.dev/fivegprod created')],
            'featurestore', 'The feast operator stood up the store: pod Running, two PVCs Bound.',
            reveal=['localqueue', 'featurestore', 'feast-pod', 'pvc-online', 'pvc-registry'],
            check={'asset': 'feast-pod', 'path': 'status.phase', 'equals': 'Running'}),
        step('101', S, 5, [
            C('oc create configmap feast-pipeline-src -n agent-school --from-file=... (features.py, ingest.py, train_anomaly.py)',
              'configmap/feast-pipeline-src created'),
            C('oc create configmap feast-saveds-src -n agent-school --from-file=save_datasets.py=...', 'configmap/feast-saveds-src created'),
            C(f'{R}/job-feast-bootstrap.yaml', 'job.batch/feast-bootstrap created'),
            C('oc logs -f job/feast-bootstrap -n agent-school', log='feast-bootstrap'),
            C(f'{R}/job-feast-save-datasets.yaml', 'job.batch/feast-save-datasets created'),
            C('oc logs -f job/feast-save-datasets -n agent-school', log='feast-saveds')],
            'featurestore', 'Offline parquet engineered, features applied, latest vectors pushed online, three '
                            'SavedDatasets written. The agent can now read live network state.'),
        step('101', S, 6, [
            C('oc create -f 101-noc-assistant/deploy/ocp/job-ask.yaml', f'job.batch/{ask} created'),
            C(f'oc logs -f job/{ask} -n agent-school', log='ask'),
            C('oc -n ai-gateway logs deploy/route-checker   # how the AI gateway routed each model call', log='route')],
            'experiments', 'The run is one MLflow trace in 101-noc-assistant: every model call and tool call is a span. '
                           'The AI gateway served the short first turn from the CPU model and the rest through MaaS.',
            reveal=['trace:101-noc-assistant']),
        step('101', S, 7, [
            C('oc create configmap ray-sweep-src -n agent-school --from-file=sweep.py=101-noc-assistant/training/ray_contamination_sweep.py',
              'configmap/ray-sweep-src created'),
            C(f'{R}/rayjob-anomaly-sweep.yaml', 'rayjob.ray.io/anomaly-contamination-sweep created'),
            C('oc logs -f job/anomaly-contamination-sweep -n agent-school', log='ray-submit')],
            'workloads', 'Kueue admitted the RayJob against the shared ClusterQueue; the sweep result is in '
                         'Experiments (5gprod-anomaly-sweep).',
            reveal=['rayjob', 'kueue-workload', 'exp:5gprod-anomaly-sweep'],
            check={'asset': 'rayjob', 'path': 'status.jobStatus', 'equals': 'SUCCEEDED'}),
        step('101', S, 8, [
            C(f'{R}/genai-studio/mcp-platform.yaml -f .../mcp-registration.yaml',
              'mcpserver.mcp.x-k8s.io/noc-telemetry created', 'mcpserver.mcp.x-k8s.io/noc-runbooks created',
              'job.batch/mcp-register created'),
            C('oc logs -f job/mcp-register -n agent-school', log='mcp-register'),
            C(f'{R}/genai-studio/mcp-gateway.yaml', 'httproute.gateway.networking.k8s.io/noc-telemetry-mcp-route created',
              'mcpserverregistration.mcp.kuadrant.io/noc-telemetry created', 'job.batch/mcp-gateway-check created'),
            C('oc logs -f job/mcp-gateway-check -n agent-school', log='mcp-check')],
            'mcp', 'Both tool servers run as platform MCPServers, listed in the MCP registry and reachable through '
                   'one MCP gateway URL with prefixed tool names.',
            reveal=[k for k in A['resources'] if k.startswith('mcp-')]),
    ]
    return A, steps


# ------------------------------------------------------------------ 201
def build_201(raw, S):
    ns = 'agent-school'
    A = {'resources': {}, 'logs': {}}
    put = lambda key, plural, prefix, kind: A['resources'].__setitem__(key, slim(find(raw, ns, plural, prefix), kind)) if find(raw, ns, plural, prefix) else None
    put('sa', 'serviceaccounts', 'rca-investigator', 'ServiceAccount')
    put('rag', 'deployments', 'rca-rag', 'Deployment')
    put('rag-svc', 'services', 'rca-rag', 'Service')
    put('rb-mlflow', 'rolebindings', 'rca-investigator-mlflow', 'RoleBinding')
    run = sorted((j for j in items(raw, ns, 'jobs') if j['metadata']['name'].startswith('rca-routed-run-')),
                 key=lambda j: j['metadata']['creationTimestamp'])[-1]
    rn = run['metadata']['name']
    builds = sorted((k for k in raw['logs'] if re.search(r'rca-investigator-\d+-build/docker-build', k)),
                    key=lambda k: int(re.search(r'-(\d+)-build', k).group(1)))
    A['logs']['build'] = log_lines(raw, builds[-1], head=8, tail=24)
    # startup lines only (the rest is readiness probes)
    A['logs']['rag'] = log_lines(raw, '/rca-rag-', keep=r'^INFO: +(Started|Waiting|Application|Uvicorn)')
    # the agent log without the raw wire-log JSON (the route checker shows who answered)
    A['logs']['rca'] = [r for r in (log_lines(raw, rn + '-') or []) if not r[1].startswith('{"ts"')]
    st = run.get('status') or {}
    A['logs']['route'] = log_lines(raw, 'route-checker-', since=st.get('startTime', '')[:19] or None,
                                   until=st.get('completionTime', '')[:19] or None)
    A['logs']['judge'] = log_lines(raw, 'rca-judge-')
    A.update(platform_assets(raw))
    A['mlflow'] = mlflow_assets(raw, ('201-rca-investigator',))
    A['registry'] = []
    A['jobsTimeline'] = jobs_timeline(raw, ns, [(rn, 2, ''), ('rca-judge', 3, '')])
    D = '201-rca-investigator'
    steps = [
        step('201', S, 1, [
            C(f'oc apply -k {D}/deploy/ocp/rome',
              'serviceaccount/rca-investigator created', 'rolebinding.rbac.authorization.k8s.io/rca-investigator-mlflow created',
              'configmap/mlflow-tracking unchanged', 'service/rca-rag created', 'deployment.apps/rca-rag created',
              'buildconfig.build.openshift.io/rca-investigator created', 'imagestream.image.openshift.io/rca-investigator created'),
            C('oc start-build rca-investigator -n agent-school --follow', log='build'),
            C('oc logs deploy/rca-rag -n agent-school', log='rag')],
            'resources', 'The skill now lives in its own Deployment and Service (rca-rag :8201), next to the agent\'s '
                         'own identity (ServiceAccount rca-investigator).',
            reveal=['sa', 'rag', 'rag-svc', 'rb-mlflow'],
            check={'asset': 'rag', 'path': 'status.readyReplicas', 'equals': 1}),
        step('201', S, 2, [
            C(f'oc create -f {D}/deploy/ocp/rome/job-rca-routed.yaml', f'job.batch/{rn} created'),
            C(f'oc logs -f job/{rn} -n agent-school   # wire-log JSON lines omitted', log='rca'),
            C('oc -n ai-gateway logs deploy/route-checker   # who answered each model call', log='route')],
            'experiments', 'Both phases are one trace in 201-rca-investigator: the tool loop (get_incident, '
                           'retrieve_evidence) and the report write-up. Open the trace to see each model and tool call.',
            reveal=['trace:201-rca-investigator']),
        step('201', S, 3, [
            C('oc create configmap rca-eval-src -n agent-school --from-file=judge_evidence_grounding.py=...',
              'configmap/rca-eval-src created'),
            C(f'oc apply -f {D}/deploy/ocp/rome/job-judge.yaml', 'job.batch/rca-judge created'),
            C('oc logs -f job/rca-judge -n agent-school', log='judge')],
            'experiments', 'Each judged trace now carries an evidence-grounding assessment (yes / no with the '
                           'judge\'s rationale). Open a trace to read why.',
            reveal=['judged:201-rca-investigator']),
    ]
    return A, steps


# ------------------------------------------------------------------ 202
def build_202(raw, S):
    ns = 'agent-school'
    A = {'resources': {}, 'logs': {}}
    put = lambda key, plural, prefix, kind: A['resources'].__setitem__(key, slim(find(raw, ns, plural, prefix), kind)) if find(raw, ns, plural, prefix) else None
    # Secrets are never captured; the stage and bucket Jobs only ran because it existed.
    A['resources']['secret-minio'] = {'kind': 'Secret', 'metadata': {'name': 'dspa-minio-creds', 'namespace': ns}, 'status': {}}
    put('role', 'roles', 'dspa-api-access', 'Role')
    put('rb-api', 'rolebindings', 'default-dspa-api-access', 'RoleBinding')
    put('rb-runner', 'rolebindings', 'pipeline-runner-mlflow', 'RoleBinding')
    put('job-bucket', 'jobs', 'make-dspa-bucket', 'Job')
    put('dspa', 'datasciencepipelinesapplications', 'dspa', 'DataSciencePipelinesApplication')
    put('isvc', 'inferenceservices', 'fraud-detector', 'InferenceService')
    put('runtime', 'servingruntimes', 'fraud-mlserver', 'ServingRuntime')

    # the pipeline run that trained (the newest workflow with executor pods)
    wfs = sorted(items(raw, ns, 'workflows'), key=lambda w: w['metadata']['creationTimestamp'])
    def impl_nodes(w):
        nodes = (w.get('status') or {}).get('nodes') or {}
        parent = {c: n.get('displayName') for n in nodes.values() for c in n.get('children') or []}
        return [(parent.get(n['id'], ''), n) for n in nodes.values() if n.get('templateName') == 'system-container-impl']
    wf = [w for w in wfs if impl_nodes(w)][-1]
    order = ['load-data', 'preprocess', 'train', 'evaluate', 'register']
    nodes = sorted(impl_nodes(wf), key=lambda t: order.index(t[0]) if t[0] in order else 9)
    st = wf.get('status') or {}
    A['pipelineRuns'] = [{'name': 'fraud-brf-training', 'run': (wf['metadata'].get('labels') or {}).get('pipeline/runid', ''),
                          'phase': st.get('phase', ''), 'progress': st.get('progress', ''),
                          'nodes': [{'name': task, 'type': 'container', 'phase': n.get('phase', '')} for task, n in nodes]}]
    keep = r'"(rows|dataset_url|algorithm|n_estimators|train_rows|test_rows|fraud_rate|fraud_precision|fraud_recall|fraud_f1|roc_auc|registered_name|model_version|version)":|Registered model|Created version'
    pl, t = [], 0
    for task, n in nodes:
        lines = log_lines(raw, 'impl-' + n['id'].rsplit('-', 1)[1] + '/main', keep=keep) or []
        pl.append([t, f'--- {task} ---']); t += 200
        seen = set()
        for _, l in lines:
            l = l.strip().rstrip(',')
            if l in seen: continue            # KFP prints a step's metadata twice
            seen.add(l); pl.append([t, l]); t += 160
    A['logs']['pipeline'] = pl
    A['logs']['bucket'] = log_lines(raw, 'make-dspa-bucket-')
    A['logs']['import'] = log_lines(raw, 'import-fraud-pipeline-', keep=r'^(compiled ok|pipeline |RUN_ID)')
    A['logs']['stage'] = log_lines(raw, 'stage-fraud-model-')
    # the newest predictor pod (a merged base capture may still hold an older one)
    pk = max((k for k in raw['logs'] if '/fraud-detector-predictor-' in k and k.endswith('/kserve-container')),
             key=lambda k: raw['logs'][k][:30], default='-')
    A['logs']['predictor'] = log_lines(raw, pk, keep=r'(mlserver|Uvicorn|startup|Loaded model|model.*ready|/v2/health/ready)', head=10, tail=2)
    A['logs']['smoke'] = log_lines(raw, 'fraud-infer-smoke-')
    tri = sorted((k for k in raw['logs'] if '/fraud-triage-' in k), key=lambda k: raw['logs'][k][:30])
    tl = lambda k: [r for r in (log_lines(raw, k) or []) if re.match(r'(---|\[(score|context|decide|gate)\]|TRIAGE_OK)', r[1])]
    A['logs']['triage1'] = tl(tri[0]) if tri else None
    A['logs']['triage2'] = tl(tri[-1]) if len(tri) > 1 else None

    A.update(platform_assets(raw))
    isvc = find(raw, ns, 'inferenceservices', 'fraud-detector')
    if isvc:
        A['models'] = A['models'] + [{'name': 'fraud-detector', 'display': 'Fraud detector (BalancedRandomForest)', 'namespace': ns,
                                      'ready': cond(isvc, 'Ready'), 'hardware': 'CPU (MLServer)', 'gateways': [], 'maas': False,
                                      'maasId': None, 'behindAIGateway': False, 'via': 'KServe V2, in-project', 'reveal': 'isvc'}]
    A['mlflow'] = mlflow_assets(raw, ('revassurance-fraud',), n_runs=14)
    A['registry'] = [m for m in (raw['rest'].get('mlflow') or {}).get('registered_models', []) if 'fraud' in m.get('name', '')]
    A['jobsTimeline'] = jobs_timeline(raw, ns, [('make-dspa-bucket', 2, ''), ('import-fraud-pipeline', 4, ''),
                                                ('stage-fraud-model', 5, ''), ('fraud-infer-smoke', 7, ''), ('fraud-triage', 8, 'run 2')])
    D = '202-fraud-triage/deploy/ocp/rome'
    runid = A['pipelineRuns'][0]['run']
    steps = [
        step('202', S, 1, [
            C('oc get secret minio-root -n minio -o json | jq \'{... data:{accesskey:..., secretkey:...}}\' | oc apply -f -',
              'secret/dspa-minio-creds created')],
            'resources', 'Secret dspa-minio-creds now exists in agent-school. Its values are never part of the tape.',
            reveal=['secret-minio']),
        step('202', S, 2, [
            C(f'oc apply -f {D}/rbac.yaml', 'role.rbac.authorization.k8s.io/dspa-api-access created',
              'rolebinding.rbac.authorization.k8s.io/default-dspa-api-access created',
              'rolebinding.rbac.authorization.k8s.io/pipeline-runner-mlflow created'),
            C(f'oc apply -f {D}/job-make-bucket.yaml', 'job.batch/make-dspa-bucket created'),
            C('oc logs -f job/make-dspa-bucket -n agent-school', log='bucket')],
            'resources', 'Who may call the pipeline API, who may log to MLflow, and the bucket the pipeline server stores into.',
            reveal=['role', 'rb-api', 'rb-runner', 'job-bucket'],
            check={'asset': 'job-bucket', 'path': 'status.succeeded', 'equals': 1}),
        step('202', S, 3, [
            C(f'oc apply -f {D}/dspa.yaml', 'datasciencepipelinesapplication.datasciencepipelinesapplications.opendatahub.io/dspa created'),
            C('oc get dspa dspa -n agent-school -o jsonpath=\'{range .status.conditions[*]}...\'',
              *[f"{c['type']}={c['status']}" for c in ((find(raw, ns, 'datasciencepipelinesapplications', 'dspa') or {}).get('status') or {}).get('conditions', [])],
              recon=False)],
            'pipelines', 'The project now has its own pipeline server: API server, persistence agent, workflow controller, '
                         'MariaDB and object store.',
            reveal=['dspa']),
        step('202', S, 4, [
            C('oc create configmap fraud-pipeline-src -n agent-school --from-file=... (fraud_train_pipeline.py, import_and_run.py)',
              'configmap/fraud-pipeline-src created'),
            C(f'oc apply -f {D}/job-import-pipeline.yaml', 'job.batch/import-fraud-pipeline created'),
            C('oc logs -f job/import-fraud-pipeline -n agent-school', log='import'),
            C(f'oc logs -n agent-school -l pipeline/runid={runid} -c main | grep -E \'"(rows|algorithm|..._precision|..._recall|roc_auc|registered_name)":\'',
              log='pipeline')],
            'pipelines', 'fraud-brf-training ran green: load-data, preprocess, train, evaluate, register, each its own container.',
            reveal=['pipelineRuns']),
        step('202', S, 5, [
            C('oc create configmap fraud-stage-src -n agent-school --from-file=stage_model.py=...', 'configmap/fraud-stage-src created'),
            C(f'oc apply -f {D}/job-stage-model.yaml', 'job.batch/stage-fraud-model created'),
            C('oc logs -f job/stage-fraud-model -n agent-school', log='stage')],
            'registry', 'revassurance-fraud-brf in the registry; version 1 is the one staged to s3://models/revassurance-fraud-brf/1/.',
            reveal=['registry']),
        step('202', S, 6, [
            C('oc get secret dspa-minio-creds -n agent-school -o json | jq \'{... aws-connection-minio-models ...}\' | oc apply -f -',
              'secret/aws-connection-minio-models created'),
            C(f'oc apply -f {D}/serving.yaml', 'serviceaccount/fraud-serving created',
              'servingruntime.serving.kserve.io/fraud-mlserver created', 'inferenceservice.serving.kserve.io/fraud-detector created'),
            C('oc logs -f deploy/fraud-detector-predictor -c kserve-container -n agent-school', log='predictor')],
            'deployments', 'fraud-detector is Ready in agent-school, served by MLServer over the V2 protocol.',
            reveal=['isvc', 'runtime'], check={'asset': 'isvc', 'path': 'metadata.name', 'equals': 'fraud-detector'}),
        step('202', S, 7, [
            C('oc create configmap fraud-infer-smoke-src -n agent-school --from-file=infer_smoke.py=...',
              'configmap/fraud-infer-smoke-src created'),
            C(f'oc apply -f {D}/job-infer-smoke.yaml', 'job.batch/fraud-infer-smoke created'),
            C('oc logs -f job/fraud-infer-smoke -n agent-school', log='smoke')],
            'jobs', 'The smoke Job succeeded: served flags match the true labels for real dataset rows.'),
        step('202', S, 8, [
            C('oc create configmap triage-agent-src -n agent-school --from-file=triage_agent.py=...', 'configmap/triage-agent-src created'),
            C(f'oc apply -f {D}/job-triage.yaml   # run 1: no APPROVE_TOKEN', 'job.batch/fraud-triage created'),
            C('oc logs -f job/fraud-triage -n agent-school   # [audit] JSON lines omitted', log='triage1'),
            C(f'oc delete job fraud-triage -n agent-school && oc apply -f {D}/job-triage.yaml   # run 2: APPROVE_TOKEN set',
              'job.batch "fraud-triage" deleted', 'job.batch/fraud-triage created'),
            C('oc logs -f job/fraud-triage -n agent-school   # [audit] JSON lines omitted', log='triage2')],
            'runs', 'Every case is a triage-case-* run in revassurance-fraud: run 1 parked the two fraud cases, '
                    'run 2 escalated them with the approver recorded.',
            reveal=['exp:revassurance-fraud']),
    ]
    return A, steps


# ------------------------------------------------------------------ 301
def build_301(raw, S):
    ns = 'agent-school'
    A = {'resources': {}, 'logs': {}}
    def put(key, plural, name, kind, n=ns):
        o = find(raw, n, plural, name)
        if o: A['resources'][key] = slim(o, kind)
    # Secrets are never captured; the agents only run because they exist.
    for key, name, n in (('sec-state', 'loop-state-auth', ns), ('sec-llm', 'llm-credentials', ns), ('sec-llm-tt', 'llm-credentials', 'think-tank')):
        A['resources'][key] = {'kind': 'Secret', 'metadata': {'name': name, 'namespace': n}, 'status': {}}
    for cm in ('diagnostic-agent-src', 'planning-agent-src', 'execution-agent-src', 'nf-playbooks', 'quantqual-drill-src'):
        put('cm-' + cm, 'configmaps', cm, 'ConfigMap')
    infra = [('loop-state', ns), ('execution-agent', ns), ('mcp-playbook', ns), ('llama-stack', ns), ('think-tank', 'think-tank'),
             ('amf', 'fiveg-core'), ('smf', 'fiveg-core'), ('upf', 'fiveg-core')]
    for name, n in infra:
        put('dep-' + name, 'deployments', name, 'Deployment', n)
    agents = ['diagnostic-agent', 'planning-agent', 'validation-agent', 'plan-judge-agent']
    for name in agents:
        put('dep-' + name, 'deployments', name, 'Deployment')
    put('dep-risk-scorer-mcp', 'deployments', 'risk-scorer-mcp', 'Deployment')
    put('isvc', 'inferenceservices', 'netops-remediation-risk', 'InferenceService')
    pols = []
    for plural, kind in (('authpolicies', 'AuthPolicy'), ('ratelimitpolicies', 'RateLimitPolicy'), ('gateways', 'Gateway')):
        for o in items(raw, ns, plural):
            nm = o['metadata']['name']
            if nm.startswith(('mcp-playbook', 'plan-scorer', 'netops-gateway')):
                A['resources'][kind + '-' + nm] = slim(o, kind)
                pols.append((kind, nm, ', '.join(f"{c['type']}={c['status']}" for c in ((o.get('status') or {}).get('conditions') or []))))
    ready = lambda n, name: (lambda d: f"{name:<20} {((d or {}).get('status') or {}).get('readyReplicas', 0)}/{((d or {}).get('spec') or {}).get('replicas', 1)}")(find(raw, n, 'deployments', name))

    keep_tr = r'^\[(eval|probe|register)\]|Created version'
    A['logs']['train'] = log_lines(raw, 'train-remediation-risk-', keep=keep_tr)
    A['logs']['stage'] = log_lines(raw, 'stage-remediation-risk-')
    A['logs']['chain'] = log_lines(raw, 'smoke-chain-', keep=r'^(STATE_OK|CHAIN_OK)|"(steps|risk|approval_required|summary)"')
    drills = sorted((k for k in raw['logs'] if '/quantqual-drill-' in k), key=lambda k: raw['logs'][k][:30])
    def drill(k):
        out, seen = [], set()
        for t, l in log_lines(raw, k, keep=r'^(DRILL_|PLAN_OK|STATUS|CODECISION)|"(action|risk|band|quant_ok|judge_decision|judge_confidence|hard_risk_rail_tripped|override|override_note|autonomous|approval_required|final|quant_risk_ceiling)"') or []:
            l = l.strip().rstrip(',')
            if l in seen: continue
            seen.add(l); out.append([t, l])
        return out
    # episode 1 = the first drill run (ceiling 0.66); episode 2 = the run with the raised ceiling
    A['logs']['drill1'] = drill(drills[0]) if drills else None
    ep2 = [k for k in drills if '"quant_risk_ceiling": 0.84' in raw['logs'][k]]
    A['logs']['drill2'] = drill(ep2[-1]) if ep2 else None

    A.update(platform_assets(raw))
    isvc = find(raw, ns, 'inferenceservices', 'netops-remediation-risk')
    if isvc:
        A['models'] = A['models'] + [{'name': 'netops-remediation-risk', 'display': 'Remediation risk (GradientBoosting)', 'namespace': ns,
                                      'ready': cond(isvc, 'Ready'), 'hardware': 'CPU (MLServer)', 'gateways': [], 'maas': False,
                                      'maasId': None, 'behindAIGateway': False, 'via': 'governed /plan-score route', 'reveal': 'isvc'}]
    A['mlflow'] = mlflow_assets(raw, ('301-closed-loop',), n_runs=14)
    A['registry'] = [m for m in (raw['rest'].get('mlflow') or {}).get('registered_models', []) if m.get('name') == 'netops-remediation-risk']
    A['jobsTimeline'] = jobs_timeline(raw, ns, [('train-remediation-risk', 5, ''), ('stage-remediation-risk', 5, ''),
                                                ('smoke-chain', 7, ''), ('quantqual-drill', 8, 'episode 2')])
    D = 'deploy/ocp/rome'
    steps = [
        step('301', S, 1, [
            C('oc create namespace fiveg-core && oc label namespace fiveg-core app.kubernetes.io/part-of=agent-school-target',
              'namespace/fiveg-core created', 'namespace/fiveg-core labeled'),
            C('oc create namespace think-tank && oc label namespace think-tank app.kubernetes.io/part-of=agent-school-external',
              'namespace/think-tank created', 'namespace/think-tank labeled'),
            C('oc create secret generic loop-state-auth -n agent-school --from-literal=password="$(openssl rand -hex 16)"',
              'secret/loop-state-auth created'),
            C('oc apply -f ../shared/manifests/rome/rhoai-3.6/maas-keys.yaml',
              'secret/llm-credentials configured', 'secret/llm-credentials created   # think-tank: its own copy')],
            'resources', 'Three trust domains: agent-school (the agents), fiveg-core (the only thing the loop may touch) '
                         'and think-tank (the external reasoner, with its own credentials). Secret values are never part of the tape.',
            reveal=['sec-state', 'sec-llm', 'sec-llm-tt']),
        step('301', S, 2, [
            C('oc create configmap diagnostic-agent-src -n agent-school --from-file=agent.py=agents/diagnostic/agent.py   # ... and 15 more',
              'configmap/diagnostic-agent-src created', 'configmap/planning-agent-src created', 'configmap/validation-agent-src created',
              'configmap/execution-agent-src created', 'configmap/plan-judge-agent-src created', 'configmap/risk-scorer-mcp-src created',
              'configmap/mcp-playbook-src created', 'configmap/think-tank-src created', 'configmap/nf-playbooks created',
              'configmap/quantqual-drill-src created', '...')],
            'resources', 'Every agent runs stock UBI9 Python on the source in these ConfigMaps. nf-playbooks holds the four '
                         'audited playbooks, the only actions Execution can ever take.',
            reveal=['cm-' + c for c in ('diagnostic-agent-src', 'planning-agent-src', 'execution-agent-src', 'nf-playbooks', 'quantqual-drill-src')]),
        step('301', S, 3, [
            C('for f in state-store fiveg-core execution-rbac execution think-tank netops-gateway mcp-playbook mcp-gateway-policies; do oc apply -f ' + D + '/$f.yaml; done',
              'deployment.apps/loop-state created', 'role.rbac.authorization.k8s.io/nf-actuator created', 'deployment.apps/execution-agent created',
              'deployment.apps/think-tank created', 'gateway.gateway.networking.k8s.io/netops-gateway created',
              'deployment.apps/mcp-playbook created', 'authpolicy.kuadrant.io/mcp-playbook-authn created',
              'ratelimitpolicy.kuadrant.io/mcp-playbook-ratelimit created', '...'),
            C('oc get authpolicy,ratelimitpolicy,gateway -n agent-school   # conditions as recorded',
              *[f'{k}/{n}: {c}' for k, n, c in pols if n.startswith(('mcp-playbook', 'netops-gateway'))], recon=False),
            C('oc get deploy loop-state execution-agent mcp-playbook llama-stack -n agent-school; oc get deploy -n think-tank; oc get deploy -n fiveg-core',
              *[ready(n, name) for name, n in infra], recon=False)],
            'resources', 'The governed tool path is in place: one route to the MCP playbook server, an AuthPolicy that admits only '
                         'execution-agent, and a rate limit on actuation.',
            reveal=['dep-' + n for n, _ in infra] + [k for k in A['resources'] if k.startswith(('AuthPolicy-mcp', 'RateLimitPolicy-mcp', 'Gateway-'))]),
        step('301', S, 4, [
            C('for f in diagnostic planning validation judge; do oc apply -f ' + D + '/$f.yaml; done',
              *[f'deployment.apps/{a} created' for a in agents]),
            C('oc get deploy ' + ' '.join(agents) + ' -n agent-school', *[ready(ns, a) for a in agents], recon=False)],
            'resources', 'Four more agents, each an A2A server with its own ServiceAccount; with execution-agent that is the full loop.',
            reveal=['dep-' + a for a in agents]),
        step('301', S, 5, [
            C(f'oc apply -f {D}/job-train-risk.yaml && oc logs -f job/train-remediation-risk -n agent-school', log='train'),
            C(f'oc apply -f {D}/job-stage-risk.yaml && oc logs -f job/stage-remediation-risk -n agent-school', log='stage'),
            C(f'oc apply -f {D}/serving.yaml', 'inferenceservice.serving.kserve.io/netops-remediation-risk created')],
            'registry', 'netops-remediation-risk in the registry; version 1 is staged and served, later versions wait in the registry.',
            reveal=['registry', 'isvc']),
        step('301', S, 6, [
            C(f'oc apply -f {D}/scorer-mcp.yaml && oc apply -f {D}/scorer-gateway-policies.yaml',
              'deployment.apps/risk-scorer-mcp created', 'authpolicy.kuadrant.io/plan-scorer-authn created',
              'ratelimitpolicy.kuadrant.io/plan-scorer-ratelimit created', 'httproute.gateway.networking.k8s.io/plan-score-route created'),
            C('oc get authpolicy plan-scorer-authn ratelimitpolicy plan-scorer-ratelimit -n agent-school   # as recorded',
              *[f'{k}/{n}: {c}' for k, n, c in pols if n.startswith('plan-scorer')], recon=False)],
            'resources', 'The risk model is now a governed tool: /plan-score admits only planning-agent and plan-judge-agent.',
            reveal=['dep-risk-scorer-mcp'] + [k for k in A['resources'] if 'plan-scorer' in k]),
        step('301', S, 7, [
            C(f'oc apply -f {D}/job-smoke-chain.yaml && oc logs -f job/smoke-chain -n agent-school', log='chain')],
            'runs', 'A loop episode: Diagnostic read the feature store, Planning consulted the think-tank and stored an honest '
                    '"no remediation needed" plan.',
            reveal=['exp:301-closed-loop']),
        step('301', S, 8, [
            C(f'oc apply -f {D}/job-quantqual-drill.yaml && oc logs -f job/quantqual-drill -n agent-school   # episode 1, ceiling 0.66', log='drill1'),
            C('oc set env deploy/planning-agent -n agent-school QUANT_RISK_CEILING=0.84 && oc rollout status deploy/planning-agent -n agent-school',
              'deployment.apps/planning-agent updated', 'deployment "planning-agent" successfully rolled out'),
            C(f'oc delete job quantqual-drill -n agent-school && oc apply -f {D}/job-quantqual-drill.yaml && oc logs -f job/quantqual-drill -n agent-school   # episode 2',
              log='drill2'),
            C('oc set env deploy/planning-agent -n agent-school QUANT_RISK_CEILING=0.66', 'deployment.apps/planning-agent updated')],
            'runs', 'Each episode is a planning-* run with params judge_decision, quant_ok, override and autonomous: '
                    'episode 1 agreed (revise), episode 2 recorded an audited override.'),
    ]
    return A, steps


# ------------------------------------------------------------------ 302
def build_302(raw, S):
    ns = 'agent-school'
    A = {'resources': {}, 'logs': {}}
    def put(key, plural, name, kind, n=ns):
        o = find(raw, n, plural, name)
        if o: A['resources'][key] = slim(o, kind)
    put('sa', 'serviceaccounts', 'energy-optimizer', 'ServiceAccount')
    put('role', 'roles', 'sim-job-submitter', 'Role')
    put('rb', 'rolebindings', 'energy-optimizer-sim-submitter', 'RoleBinding')
    for cm in ('optimizer-src', 'sim-src', 'judge-agent-src', 'genai-eval-src'):
        put('cm-' + cm, 'configmaps', cm, 'ConfigMap')
    put('isvc', 'inferenceservices', 'sustainability-scorer', 'InferenceService')
    put('dep-scorer-mcp', 'deployments', 'scorer-mcp', 'Deployment')
    put('dep-judge', 'deployments', 'judge-agent', 'Deployment')
    pols = []
    for plural, kind in (('authpolicies', 'AuthPolicy'), ('ratelimitpolicies', 'RateLimitPolicy')):
        for o in items(raw, ns, plural):
            nm = o['metadata']['name']
            if nm.startswith('scorer-'):
                A['resources'][kind + '-' + nm] = slim(o, kind)
                pols.append((kind, nm, ', '.join(f"{c['type']}={c['status']}" for c in ((o.get('status') or {}).get('conditions') or []))))

    A['logs']['train'] = log_lines(raw, 'train-sustainability-', keep=r'^\[(eval|register)\]|Created version')
    A['logs']['stage'] = log_lines(raw, 'stage-sustainability-')
    keep_ep = r'^\[(episode|propose|dispatch|arbiter)\]|^(CHANGE_PLAN|NO_PLAN)'
    # episodes: the accepted run (default gate) and the closed-gate run that reports its real round count
    eps = sorted((k for k in raw['logs'] if '/optimize-episode-' in k), key=lambda k: raw['logs'][k][:30])
    acc = [k for k in eps if 'CHANGE_PLAN' in raw['logs'][k]]
    rej = [k for k in eps if 'NO_PLAN after' in raw['logs'][k] and 'for revisions' in raw['logs'][k]]
    A['logs']['episode'] = log_lines(raw, acc[-1], keep=keep_ep) if acc else None
    A['logs']['episode-closed'] = log_lines(raw, rej[-1], keep=keep_ep) if rej else None
    ep_id = (re.search(r'"episode": "(\w+)"', raw['logs'][acc[-1]]) or [None, ''])[1] if acc else ''
    sim = next((k for k in raw['logs'] if f'/sim-{ep_id}-r1-' in k), None) if ep_id else None
    A['logs']['sim'] = log_lines(raw, sim, keep=r'^SIM_RESULT') if sim else None
    A['logs']['eval'] = log_lines(raw, 'genai-eval-', keep=r'^(EVAL_METRICS|GENAI_EVAL_OK|\[eval\])')

    A.update(platform_assets(raw))
    isvc = find(raw, ns, 'inferenceservices', 'sustainability-scorer')
    if isvc:
        A['models'] = A['models'] + [{'name': 'sustainability-scorer', 'display': 'Energy efficiency scorer (LinearRegression)', 'namespace': ns,
                                      'ready': cond(isvc, 'Ready'), 'hardware': 'CPU (MLServer)', 'gateways': [], 'maas': False,
                                      'maasId': None, 'behindAIGateway': False, 'via': 'governed /score route', 'reveal': 'isvc'}]
    A['mlflow'] = mlflow_assets(raw, ('302-energy-optimizer',), n_runs=14)
    A['registry'] = [m for m in (raw['rest'].get('mlflow') or {}).get('registered_models', []) if m.get('name') == 'sustainability-energy-efficiency']
    sims = sorted({j['metadata']['name'] for j in items(raw, ns, 'jobs') if j['metadata']['name'].startswith('sim-')})
    A['jobsTimeline'] = jobs_timeline(raw, ns, [('train-sustainability', 2, ''), ('stage-sustainability', 2, '')]
                                      + [(n, 5, 'submitted by the agent') for n in sims] + [('genai-eval', 6, '')])
    D = 'deploy/ocp/rome'
    steps = [
        step('302', S, 1, [
            C('oc create configmap optimizer-src -n agent-school --from-file=energy_optimizer.py=agent/energy_optimizer.py   # ... and 6 more',
              'configmap/sustain-train-src created', 'configmap/sustain-stage-src created', 'configmap/sim-src created',
              'configmap/optimizer-src created', 'configmap/genai-eval-src created', 'configmap/judge-agent-src created',
              'configmap/scorer-mcp-src created'),
            C(f'oc apply -f {D}/sim-rbac.yaml', 'serviceaccount/energy-optimizer created',
              'role.rbac.authorization.k8s.io/sim-job-submitter created',
              'rolebinding.rbac.authorization.k8s.io/energy-optimizer-sim-submitter created')],
            'resources', 'The agent\'s identity: energy-optimizer may create and watch Jobs and read pod logs in this namespace, nothing else.',
            reveal=['sa', 'role', 'rb'] + ['cm-' + c for c in ('optimizer-src', 'sim-src', 'judge-agent-src', 'genai-eval-src')]),
        step('302', S, 2, [
            C(f'oc apply -f {D}/job-train-scorer.yaml   # train-sustainability, then stage-sustainability',
              'job.batch/train-sustainability created', 'job.batch/stage-sustainability created'),
            C('oc logs -f job/train-sustainability -n agent-school', log='train'),
            C('oc logs -f job/stage-sustainability -n agent-school', log='stage')],
            'registry', 'sustainability-energy-efficiency in the registry; version 1 is staged for serving.',
            reveal=['registry']),
        step('302', S, 3, [
            C(f'for f in serving scorer-mcp scorer-gateway-policies; do oc apply -f {D}/$f.yaml; done',
              'inferenceservice.serving.kserve.io/sustainability-scorer created', 'deployment.apps/scorer-mcp created',
              'authpolicy.kuadrant.io/scorer-authn created', 'ratelimitpolicy.kuadrant.io/scorer-ratelimit created',
              'httproute.gateway.networking.k8s.io/scorer-route created'),
            C('oc get authpolicy scorer-authn ratelimitpolicy scorer-ratelimit -n agent-school   # as recorded',
              *[f'{k}/{n}: {c}' for k, n, c in pols], recon=False)],
            'deployments', 'sustainability-scorer is served, and /score admits only energy-optimizer and judge-agent.',
            reveal=['isvc', 'dep-scorer-mcp'] + [k for k in A['resources'] if k.startswith(('AuthPolicy-', 'RateLimitPolicy-'))]),
        step('302', S, 4, [
            C(f'oc apply -f {D}/judge.yaml', 'serviceaccount/judge-agent created', 'deployment.apps/judge-agent created',
              'service/judge-agent created')],
            'resources', 'judge-agent is an A2A agent on Llama Stack, measuring with the same governed /score route.',
            reveal=['dep-judge']),
        step('302', S, 5, [
            C(f'oc apply -f {D}/job-optimize.yaml && oc logs -f job/optimize-episode -n agent-school', log='episode'),
            C('oc logs job/' + (sim.split('/')[1].rsplit('-', 1)[0] if sim else 'sim-...') + ' -n agent-school | grep SIM_RESULT', log='sim'),
            C('oc delete job optimize-episode -n agent-school && sed \'s/MIN_SAVINGS_PCT, value: "3.0"/MIN_SAVINGS_PCT, value: "15"/\' '
              f'{D}/job-optimize.yaml | oc apply -f -', 'job.batch "optimize-episode" deleted', 'job.batch/optimize-episode created'),
            C('oc logs -f job/optimize-episode -n agent-school   # the gate closed', log='episode-closed')],
            'jobs', 'The sim-* Jobs were created by the agent itself, under its own narrow identity, through Kueue.'),
        step('302', S, 6, [
            C(f'oc apply -f {D}/job-genai-eval.yaml && oc logs -f job/genai-eval -n agent-school', log='eval')],
            'runs', 'The eval run sits in 302-energy-optimizer next to the episodes it grades.',
            reveal=['exp:302-energy-optimizer']),
    ]
    return A, steps


# ------------------------------------------------------------------ 102
def build_102(raw, S):
    ns = 'openshell'
    A = {'resources': {}, 'logs': {}, '_tape': {'project': ns, 'projectNote': 'OpenShell gateway · agent sandboxes'}}
    def put(key, plural, name, kind):
        o = find(raw, ns, plural, name)
        if o: A['resources'][key] = slim(o, kind)
    put('gateway', 'statefulsets', 'openshell', 'StatefulSet')
    put('is', 'imagestreams', 'noc-sandbox', 'ImageStream')
    put('sandbox', 'sandboxes', 'default--noc', 'Sandbox')
    for cm in ('lab102-evidence', 'lab102-openclaw-evidence', 'lab102-openclaw-answer', 'lab102-stdio-evidence'):
        put('cm-' + cm, 'configmaps', cm, 'ConfigMap')
    def lab(match):
        key = next((k for k in raw['logs'] if match(k)), None)
        out = []
        for t, l in (log_lines(raw, key) if key else None) or []:
            if 'echo ewog' in l:                       # base64 OpenClaw config (placeholder only), unreadable
                l = l.split('echo ewog')[0] + 'echo <openclaw.json, base64> | base64 -d > $HOME/.openclaw/openclaw.json'
            out.append([t, l])
        return out
    A['logs']['gateway'] = log_lines(raw, '/openshell-0/', head=8, tail=4)
    b = log_lines(raw, 'noc-sandbox-1-build/docker-build', head=4, tail=8) or []
    A['logs']['build'] = b if len(b) > 2 else None   # build pod log is gone once the pod is pruned
    A['logs']['labs'] = lab(lambda k: '/lab102-' in k and 'openclaw' not in k and 'stdio' not in k)
    A['logs']['openclaw'] = lab(lambda k: '/lab102-openclaw-' in k)
    A['logs']['stdio'] = lab(lambda k: '/lab102-stdio-' in k)
    sb = find(raw, ns, 'sandboxes', 'default--noc') or {}
    A['agents'] = [{'name': 'noc', 'namespace': ns, 'desc': 'Sandbox default--noc (agents.x-k8s.io) · policy openshell/policy.yaml',
                    'runtime': 'OpenShell 0.1.2 · OpenClaw 2026.9.8', 'ready': cond(sb, 'Ready') if sb else False,
                    'state': ', '.join(f"{c['type']}={c['status']}" for c in ((sb.get('status') or {}).get('conditions') or []))}]
    A.update(platform_assets(raw))
    A['mlflow'] = {'experiments': []}
    A['registry'] = []
    A['jobsTimeline'] = jobs_timeline(raw, ns, [('lab102', 4, ''), ('lab102-openclaw', 5, ''), ('lab102-stdio', 6, '')])
    steps = [
        step('102', S, 1, [
            C('oc apply -f 00-agent-sandbox-operator.yaml', 'namespace/agent-sandbox-system created',
              'operatorgroup.operators.coreos.com/agent-sandbox-system created',
              'subscription.operators.coreos.com/agent-sandbox-operator created'),
            C('oc api-resources | grep sandboxes', 'sandboxes        agents.x-k8s.io/v1beta1     true     Sandbox')],
            'agents', 'Nothing is listed yet: the Sandbox resource exists, and the first sandbox arrives in Step 4.'),
        step('102', S, 2, [
            C('oc apply -f 01-openshell-gateway.yaml', 'namespace/openshell created', 'serviceaccount/openshell-installer created',
              'clusterrolebinding.rbac.authorization.k8s.io/openshell-installer-temp created',
              'rolebinding.rbac.authorization.k8s.io/openshell-installer-admin created', 'job.batch/openshell-install created'),
            C('oc -n openshell wait --for=condition=complete job/openshell-install --timeout=600s', 'job.batch/openshell-install condition met'),
            C('oc delete clusterrolebinding openshell-installer-temp        # do not skip',
              'clusterrolebinding.rbac.authorization.k8s.io "openshell-installer-temp" deleted'),
            C('oc -n openshell logs openshell-0 | head', log='gateway')],
            'resources', 'The OpenShell gateway runs in project openshell, and the temporary cluster-admin binding is gone.',
            reveal=['gateway']),
        step('102', S, 3, [
            C('oc apply -f 02-noc-sandbox-image.yaml', 'rolebinding.rbac.authorization.k8s.io/openshell-image-puller created',
              'imagestream.image.openshift.io/noc-sandbox created', 'buildconfig.build.openshift.io/noc-sandbox created'),
            C('oc -n openshell start-build noc-sandbox --follow', log='build') if A['logs']['build'] else
            C('oc -n openshell start-build noc-sandbox --follow', 'build.build.openshift.io/noc-sandbox-1 started',
              'STEP 1: FROM quay.io/hmoghani/openshell-base:latest', '...',
              'Successfully pushed image-registry.openshift-image-registry.svc:5000/openshell/noc-sandbox',
              'Push successful'),
            C('oc -n openshell get is noc-sandbox', 'NAME          IMAGE REPOSITORY                                                       TAGS     UPDATED',
              'noc-sandbox   image-registry.openshift-image-registry.svc:5000/openshell/noc-sandbox   latest   2 days ago')],
            'resources', 'ImageStream noc-sandbox: OpenShell base, Node, OpenClaw, and 101\'s data and runbooks read-only under /app/course.',
            reveal=['is']),
        step('102', S, 4, [
            C('oc apply -f 03-lab-job.yaml', 'configmap/lab102-src created', 'job.batch/lab102 created'),
            C('oc -n openshell logs job/lab102', log='labs')],
            'agents', 'Sandbox noc is listed as an agent: created by OpenShell from the policy, visible to the platform.',
            reveal=['agents', 'sandbox', 'cm-lab102-evidence']),
        step('102', S, 5, [
            C("oc -n agent-school get secret playground-maas -o jsonpath='{.data.api_key}' | base64 -d | oc -n openshell create secret generic maas-key --from-file=MAAS_API_KEY=/dev/stdin",
              'secret/maas-key created'),
            C('oc apply -f 04-openclaw-job.yaml', 'configmap/lab102-openclaw-src created', 'job.batch/lab102-openclaw created'),
            C('oc -n openshell logs job/lab102-openclaw', log='openclaw')],
            'agents', 'The same sandbox now runs OpenClaw: it answered from inside, with a placeholder where the key would be.',
            reveal=['cm-lab102-openclaw-evidence', 'cm-lab102-openclaw-answer']),
        step('102', S, 6, [
            C('oc apply -f 05-stdio-mcp-job.yaml', 'configmap/lab102-stdio-src created', 'job.batch/lab102-stdio created'),
            C('oc -n openshell logs job/lab102-stdio', log='stdio')],
            'jobs', 'Three lab Jobs, each a captured negative result plus one answer: the evidence pack of the course.',
            reveal=['cm-lab102-stdio-evidence']),
    ]
    return A, steps


BUILDERS = {'101': build_101, '102': build_102, '201': build_201, '202': build_202, '301': build_301, '302': build_302}
TITLES = {'101': 'NOC Assistant', '102': 'NOC Assistant, Sandboxed', '201': 'RCA Investigator', '202': 'Fraud Triage',
          '301': 'Closed-Loop NetOps', '302': 'Energy Optimizer'}


SCRUB = [  # last line of defence, same rules as shared/tapes/capture/capture.js
    (re.compile(r'sk-[A-Za-z0-9_-]{16,}'), 'sk-***REDACTED***'),
    (re.compile(r'eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}'), '***JWT-REDACTED***'),
    (re.compile(r'(Bearer\s+)[A-Za-z0-9._~+/=-]{16,}'), r'\1***REDACTED***'),
    (re.compile(r'[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.(?:com|org|net|edu|gov|io|dev|ai|co|us|uk|de|fr|tr|in)\b'),
     lambda m: m.group(0) if m.group(0).endswith('@example.com') or m.group(0) == 'noreply@github.com'
     else '***EMAIL-REDACTED***'),
]


def scrub(text):
    for rx, repl in SCRUB:
        text = rx.sub(repl, text)
    return text


def main():
    course, raw_path, manual_path, out_path = sys.argv[1:5]
    raw = load_raw(raw_path)
    assets, steps = BUILDERS[course](raw, parse_manual(manual_path))
    tape = {'tapeVersion': 2, 'course': course, 'title': TITLES[course], 'cluster': raw['cluster'],
            'platform': 'Red Hat OpenShift AI 3.6', 'capturedAt': raw['capturedAt'], 'steps': steps, 'assets': assets}
    tape.update(assets.pop('_tape', {}))      # tape-level fields a course sets (e.g. its project)
    s = scrub(json.dumps(tape, separators=(',', ':'), sort_keys=True))
    with open(out_path, 'w', encoding='utf-8') as f:
        f.write(s)
    print(f'{out_path}: {len(s) // 1024} KB, {len(steps)} steps, {len(assets["resources"])} resources, '
          f'{sum(1 for v in assets["logs"].values() if v)} log streams')


if __name__ == '__main__':
    main()
