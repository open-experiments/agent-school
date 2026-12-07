// Tape capture for Agent School, run in a logged-in OpenShift console tab.
// Reads through the console's Kubernetes API proxy only (nothing installed),
// plus the MLflow export Job (mlflow_export.py) whose pod log carries the
// workspace data. Produces the raw-tape shape docs/portal/build_rome36.py reads:
//   {cluster, capturedAt, resources:{ns:{plural:[obj]}}, cluster_scoped:{plural:[obj]},
//    logs:{"ns/pod/container": text}, rest:{mlflow:{...}, ...}, errors:[]}
// Secrets are never read; credential-like env values and ConfigMap keys,
// API keys, tokens and e-mail addresses are redacted before anything leaves the browser.
(() => {
  const csrf = () => document.cookie.split('; ').find(c => c.startsWith('csrf-token')).split('=')[1];
  const get = async (p) => {
    const r = await fetch('/api/kubernetes' + p, { headers: { 'X-CSRFToken': csrf() } });
    const t = await r.text();
    return { s: r.status, t, j: (() => { try { return JSON.parse(t); } catch (e) { return null; } })() };
  };
  // [group/version (or v1 for core), plural] for namespaced kinds worth replaying.
  const KINDS = [
    ['v1', 'pods'], ['v1', 'services'], ['v1', 'configmaps'], ['v1', 'serviceaccounts'], ['v1', 'persistentvolumeclaims'],
    ['apps/v1', 'deployments'], ['apps/v1', 'statefulsets'], ['batch/v1', 'jobs'], ['batch/v1', 'cronjobs'],
    ['build.openshift.io/v1', 'buildconfigs'], ['build.openshift.io/v1', 'builds'], ['image.openshift.io/v1', 'imagestreams'],
    ['route.openshift.io/v1', 'routes'], ['rbac.authorization.k8s.io/v1', 'roles'], ['rbac.authorization.k8s.io/v1', 'rolebindings'],
    ['networking.k8s.io/v1', 'networkpolicies'], ['ray.io/v1', 'rayjobs'], ['ray.io/v1', 'rayclusters'],
    ['kueue.x-k8s.io/v1beta1', 'localqueues'], ['kueue.x-k8s.io/v1beta1', 'workloads'], ['feast.dev/v1', 'featurestores'],
    ['datasciencepipelinesapplications.opendatahub.io/v1', 'datasciencepipelinesapplications'], ['argoproj.io/v1alpha1', 'workflows'],
    ['serving.kserve.io/v1beta1', 'inferenceservices'], ['serving.kserve.io/v1alpha1', 'servingruntimes'],
    ['serving.kserve.io/v1alpha2', 'llminferenceservices'], ['serving.kserve.io/v1alpha2', 'llminferenceserviceconfigs'],
    ['gateway.networking.k8s.io/v1', 'gateways'], ['gateway.networking.k8s.io/v1', 'httproutes'],
    ['kuadrant.io/v1', 'authpolicies'], ['kuadrant.io/v1', 'ratelimitpolicies'],
    ['mcp.x-k8s.io/v1alpha1', 'mcpservers'], ['agents.x-k8s.io/v1beta1', 'sandboxes'], ['mcp.kuadrant.io/v1alpha1', 'mcpserverregistrations'],
    ['maas.opendatahub.io/v1alpha1', 'maasmodelrefs'], ['maas.opendatahub.io/v1alpha1', 'maassubscriptions'],
    ['maas.opendatahub.io/v1alpha1', 'maasauthpolicies'], ['modelregistry.opendatahub.io/v1beta1', 'modelregistries'],
    ['opendatahub.io/v1alpha', 'odhdashboardconfigs'],
  ];
  const CLUSTER = {
    clusterqueues: '/apis/kueue.x-k8s.io/v1beta1/clusterqueues', resourceflavors: '/apis/kueue.x-k8s.io/v1beta1/resourceflavors',
    datascienceclusters: '/apis/datasciencecluster.opendatahub.io/v2/datascienceclusters',
    dscinitializations: '/apis/dscinitialization.opendatahub.io/v2/dscinitializations',
    mlflows: '/apis/mlflow.opendatahub.io/v1/mlflows', gatewayclasses: '/apis/gateway.networking.k8s.io/v1/gatewayclasses',
    imageregistryconfig: '/apis/imageregistry.operator.openshift.io/v1/configs',
    clusterserviceversions: '/apis/operators.coreos.com/v1alpha1/namespaces/redhat-ods-operator/clusterserviceversions',
  };
  const SECRETISH = /(key|token|secret|password|passwd|credential|auth)/i;
  const scrubObj = (o) => {
    if (!o || typeof o !== 'object') return o;
    if (o.metadata) {
      delete o.metadata.managedFields;
      const a = o.metadata.annotations || {};
      delete a['kubectl.kubernetes.io/last-applied-configuration'];
    }
    const walk = (x) => {
      if (Array.isArray(x)) return x.forEach(walk);
      if (x && typeof x === 'object') {
        if (typeof x.name === 'string' && 'value' in x && SECRETISH.test(x.name) && typeof x.value === 'string') x.value = '***REDACTED***';
        Object.values(x).forEach(walk);
      }
    };
    walk(o);
    // ConfigMap values under credential-like keys (some operators keep tokens
    // in ConfigMaps, e.g. Feast's <name>-intra-comm 'token').
    for (const f of ['data', 'binaryData']) {
      if (o[f] && typeof o[f] === 'object') {
        for (const k of Object.keys(o[f])) if (SECRETISH.test(k)) o[f][k] = '***REDACTED***';
      }
    }
    return o;
  };
  // Last line of defence on the whole serialized tape.
  const scrubText = (t) => t
    .replace(/sk-[A-Za-z0-9_-]{16,}/g, 'sk-***REDACTED***')
    .replace(/eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}/g, '***JWT-REDACTED***')
    .replace(/-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----/g, '***PRIVATE-KEY-REDACTED***')
    .replace(/(Bearer\s+)[A-Za-z0-9._~+\/=-]{16,}/g, '$1***REDACTED***')
    .replace(/[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.(?:com|org|net|edu|gov|io|dev|ai|co|us|uk|de|fr|tr|in)\b/g,
      (e) => (e.endsWith('@example.com') || e === 'noreply@github.com') ? e : '***EMAIL-REDACTED***');

  window.tapeCapture = async ({ cluster, namespaces, tailOnly = [], maxLogBytes = 400000, tailLines = 300, mlflowJob }) => {
    const raw = { cluster, capturedAt: new Date().toISOString(), resources: {}, cluster_scoped: {}, logs: {}, rest: {}, errors: [] };
    for (const ns of namespaces) {
      raw.resources[ns] = {};
      for (const [gv, plural] of KINDS) {
        const base = gv === 'v1' ? '/api/v1' : '/apis/' + gv;
        const r = await get(`${base}/namespaces/${ns}/${plural}`);
        if (r.s === 200 && r.j && r.j.items && r.j.items.length) raw.resources[ns][plural] = r.j.items.map(scrubObj);
        else if (r.s !== 200 && r.s !== 404) raw.errors.push(`${ns}/${plural}: HTTP ${r.s}`);
      }
      for (const pod of raw.resources[ns].pods || []) {
        const cs = [...(pod.spec.initContainers || []), ...(pod.spec.containers || [])].map(c => c.name);
        for (const c of cs) {
          const q = tailOnly.includes(ns) ? `tailLines=${tailLines}` : `limitBytes=${maxLogBytes}`;
          const r = await get(`/api/v1/namespaces/${ns}/pods/${pod.metadata.name}/log?container=${c}&timestamps=true&${q}`);
          if (r.s === 200 && r.t.trim()) raw.logs[`${ns}/${pod.metadata.name}/${c}`] = r.t;
        }
      }
    }
    for (const [k, p] of Object.entries(CLUSTER)) {
      const r = await get(p);
      if (r.s === 200 && r.j) raw.cluster_scoped[k] = (r.j.items || [r.j]).map(scrubObj);
      else raw.errors.push(`cluster ${k}: HTTP ${r.s}`);
    }
    if (mlflowJob) {
      const p = await get(`/api/v1/namespaces/${mlflowJob.ns}/pods?labelSelector=${encodeURIComponent('job-name=' + mlflowJob.name)}`);
      const pod = p.j && p.j.items && p.j.items[0];
      if (pod) {
        const lg = await get(`/api/v1/namespaces/${mlflowJob.ns}/pods/${pod.metadata.name}/log`);
        const m = lg.t.match(/===MLFLOW-EXPORT-BEGIN===\n([\s\S]*?)\n===MLFLOW-EXPORT-END===/);
        if (m) raw.rest.mlflow = JSON.parse(m[1]); else raw.errors.push('mlflow export markers not found');
      } else raw.errors.push('mlflow export pod not found');
    }
    const text = scrubText(JSON.stringify(raw));
    return { text, raw: JSON.parse(text) };
  };

  // Save a capture to the browser's Downloads folder as gzip.
  window.tapeDownload = async (text, filename) => {
    const gz = new Blob([text]).stream().pipeThrough(new CompressionStream('gzip'));
    const blob = await new Response(gz).blob();
    const a = Object.assign(document.createElement('a'), { href: URL.createObjectURL(blob), download: filename });
    document.body.appendChild(a); a.click(); a.remove();
    return blob.size;
  };
})();
