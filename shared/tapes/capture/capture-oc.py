#!/usr/bin/env python3
"""Tape capture with the oc CLI, for courses whose labs run outside the console.

Same raw shape and scrub rules as capture.js (the console capture):
  {cluster, capturedAt, resources:{ns:{plural:[obj]}}, cluster_scoped:{plural:[obj]},
   logs:{"ns/pod/container": text}, rest:{}, errors:[]}

It reads the cluster with `oc get --raw` under your current login. Secrets are
never read. Lab Jobs expire, so a course can also bring the logs it committed
under QA/ as log streams: --qa-log name=path adds logs["qa/<name>"].

Usage:
  capture-oc.py --cluster rome --ns openshell-303,tools-303 \
      --qa-log lab303-identity=303-constrained-identified/QA/lab303-identity.log \
      -o shared/tapes/rome36-tape-303.json.gz
"""
import argparse, datetime, gzip, json, re, subprocess

# [group/version (v1 = core), plural]: capture.js's list plus identity and gateway kinds.
KINDS = [
    ('v1', 'pods'), ('v1', 'services'), ('v1', 'configmaps'), ('v1', 'serviceaccounts'), ('v1', 'persistentvolumeclaims'),
    ('apps/v1', 'deployments'), ('apps/v1', 'statefulsets'), ('apps/v1', 'daemonsets'), ('batch/v1', 'jobs'),
    ('batch/v1', 'cronjobs'), ('build.openshift.io/v1', 'buildconfigs'), ('image.openshift.io/v1', 'imagestreams'),
    ('route.openshift.io/v1', 'routes'), ('rbac.authorization.k8s.io/v1', 'roles'),
    ('rbac.authorization.k8s.io/v1', 'rolebindings'), ('networking.k8s.io/v1', 'networkpolicies'),
    ('serving.kserve.io/v1beta1', 'inferenceservices'), ('serving.kserve.io/v1alpha2', 'llminferenceservices'),
    ('gateway.networking.k8s.io/v1', 'gateways'), ('gateway.networking.k8s.io/v1', 'httproutes'),
    ('gateway.networking.k8s.io/v1beta1', 'referencegrants'),
    ('kuadrant.io/v1', 'authpolicies'), ('kuadrant.io/v1', 'ratelimitpolicies'),
    ('mcp.x-k8s.io/v1alpha1', 'mcpservers'), ('agents.x-k8s.io/v1beta1', 'sandboxes'),
    ('k8s.keycloak.org/v2alpha1', 'keycloaks'), ('k8s.keycloak.org/v2alpha1', 'keycloakrealmimports'),
    ('operators.coreos.com/v1alpha1', 'subscriptions'), ('operators.coreos.com/v1alpha1', 'clusterserviceversions'),
]
CLUSTER = {
    'clusterspiffeids': '/apis/spire.spiffe.io/v1alpha1/clusterspiffeids',
    'zerotrustworkloadidentitymanagers': '/apis/operator.openshift.io/v1alpha1/zerotrustworkloadidentitymanagers',
    'spireservers': '/apis/operator.openshift.io/v1alpha1/spireservers',
    'spireagents': '/apis/operator.openshift.io/v1alpha1/spireagents',
    'gatewayclasses': '/apis/gateway.networking.k8s.io/v1/gatewayclasses',
}
# Public CA bundles every namespace carries, and CSVs OLM copies into every
# namespace: large and not about the lab.
SKIP_CM = re.compile(r'^(kube-root-ca\.crt|openshift-service-ca\.crt|.*trusted-ca.*|.*-ca-bundle)$')
SECRETISH = re.compile(r'(key|token|secret|password|passwd|credential|auth)', re.I)
SCRUB = [
    (re.compile(r'sk-[A-Za-z0-9_-]{16,}'), 'sk-***REDACTED***'),
    (re.compile(r'eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}'), '***JWT-REDACTED***'),
    (re.compile(r'-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----'), '***PRIVATE-KEY-REDACTED***'),
    (re.compile(r'(Bearer\s+)[A-Za-z0-9._~+/=-]{16,}'), r'\1***REDACTED***'),
    (re.compile(r'[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.(?:com|org|net|edu|gov|io|dev|ai|co|us|uk|de|fr|tr|in)\b'),
     lambda m: m.group(0) if m.group(0).endswith('@example.com') or m.group(0) == 'noreply@github.com'
     else '***EMAIL-REDACTED***'),
]


def raw_get(path):
    p = subprocess.run(['oc', 'get', '--raw', path], capture_output=True, text=True)
    if p.returncode == 0:
        return 200, json.loads(p.stdout)
    return (404 if 'NotFound' in p.stderr or '(NotFound)' in p.stderr or 'the server could not find' in p.stderr
            else 500), p.stderr.strip()[:200]


def scrub_obj(o):
    md = o.get('metadata') or {}
    md.pop('managedFields', None)
    (md.get('annotations') or {}).pop('kubectl.kubernetes.io/last-applied-configuration', None)
    def walk(x):
        if isinstance(x, list):
            for v in x: walk(v)
        elif isinstance(x, dict):
            if isinstance(x.get('name'), str) and isinstance(x.get('value'), str) and SECRETISH.search(x['name']):
                x['value'] = '***REDACTED***'
            for v in x.values(): walk(v)
    walk(o)
    for f in ('data', 'binaryData'):           # ConfigMap values under credential-like keys
        for k in list((o.get(f) or {})):
            if SECRETISH.search(k): o[f][k] = '***REDACTED***'
    return o


def scrub_text(t):
    for rx, repl in SCRUB:
        t = rx.sub(repl, t)
    return t


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--cluster', required=True)
    ap.add_argument('--ns', required=True, help='comma-separated namespaces')
    ap.add_argument('--qa-log', action='append', default=[], help='name=path, repeatable')
    ap.add_argument('--no-pod-logs', default='', help='comma-separated namespaces whose pod logs to skip')
    ap.add_argument('--tail', type=int, default=300)
    ap.add_argument('-o', '--out', required=True)
    a = ap.parse_args()
    raw = {'cluster': a.cluster, 'capturedAt': datetime.datetime.now(datetime.timezone.utc).isoformat()[:23] + 'Z',
           'resources': {}, 'cluster_scoped': {}, 'logs': {}, 'rest': {}, 'errors': []}
    skip_logs = set(filter(None, a.no_pod_logs.split(',')))
    for ns in a.ns.split(','):
        raw['resources'][ns] = {}
        for gv, plural in KINDS:
            base = '/api/v1' if gv == 'v1' else '/apis/' + gv
            s, j = raw_get(f'{base}/namespaces/{ns}/{plural}')
            its = [i for i in ((j.get('items') if s == 200 else None) or [])
                   if not (plural == 'configmaps' and SKIP_CM.match(i['metadata']['name']))
                   and not (plural == 'clusterserviceversions' and (i.get('status') or {}).get('reason') == 'Copied')]
            if its:
                raw['resources'][ns][plural] = [scrub_obj(i) for i in its]
            elif s != 200 and s != 404:
                raw['errors'].append(f'{ns}/{plural}: {j}')
        if ns in skip_logs:
            continue
        for pod in raw['resources'][ns].get('pods', []):
            for c in [c['name'] for c in pod['spec'].get('initContainers', []) + pod['spec'].get('containers', [])]:
                p = subprocess.run(['oc', '-n', ns, 'logs', pod['metadata']['name'], '-c', c, '--timestamps',
                                    f'--tail={a.tail}'], capture_output=True, text=True)
                if p.returncode == 0 and p.stdout.strip():
                    raw['logs'][f"{ns}/{pod['metadata']['name']}/{c}"] = p.stdout
    for k, path in CLUSTER.items():
        s, j = raw_get(path)
        if s == 200:
            raw['cluster_scoped'][k] = [scrub_obj(i) for i in (j.get('items') or [j])]
        elif s != 404:
            raw['errors'].append(f'cluster {k}: {j}')
    for spec in a.qa_log:
        name, _, path = spec.partition('=')
        with open(path, encoding='utf-8') as f:
            raw['logs'][f'qa/{name}'] = f.read()
    text = scrub_text(json.dumps(raw, separators=(',', ':')))
    with gzip.open(a.out, 'wt', encoding='utf-8') as f:
        f.write(text)
    n = sum(len(v) for r in raw['resources'].values() for v in r.values())
    print(f"{a.out}: {len(text) // 1024} KB raw, {n} objects, {len(raw['logs'])} logs, errors: {raw['errors'] or 'none'}")


if __name__ == '__main__':
    main()
