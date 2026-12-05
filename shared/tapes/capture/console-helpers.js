// Console helpers for running course steps and tape captures from a
// logged-in OpenShift console tab (paste into DevTools, or run through a
// browser-automation tool). Everything goes through the console's own
// Kubernetes API proxy with the console session; nothing is installed.
//
//   K(path, {method, ct, body})   raw API call -> {s: status, j: parsed JSON}
//   applyDoc(obj)                 server-side apply (POST when generateName is set)
//   jobLog(name, ns, maxWaitMs)   wait for a Job to finish, return {s, f, a, pod, log}
//   clean(text)                   mask sk-oai-... keys for display
//   runExport()                   (re)run the MLflow export Job that capture.js reads
//
// Load capture.js too for tapeCapture() / tapeDownload().
(() => {
  const csrf = () => document.cookie.split('; ').find(c => c.startsWith('csrf-token')).split('=')[1];

  window.K = async (path, { method = 'GET', ct, body } = {}) => {
    const headers = { 'X-CSRFToken': csrf() };
    if (ct) headers['Content-Type'] = ct;
    const r = await fetch('/api/kubernetes' + path, { method, headers, body });
    const t = await r.text();
    let j = null; try { j = JSON.parse(t); } catch (e) { /* not JSON */ }
    return { s: r.status, j };
  };

  // kind -> plural, from API discovery (cached per group/version)
  const disco = {};
  const plural = async (apiVersion, kind) => {
    if (!disco[apiVersion]) {
      const p = apiVersion.includes('/') ? `/apis/${apiVersion}` : `/api/${apiVersion}`;
      disco[apiVersion] = (await K(p)).j.resources;
    }
    const r = disco[apiVersion].find(x => x.kind === kind && !x.name.includes('/'));
    if (!r) throw new Error(`no resource for ${apiVersion} ${kind}`);
    return { name: r.name, namespaced: r.namespaced };
  };

  window.applyDoc = async (d) => {
    const { name, namespaced } = await plural(d.apiVersion, d.kind);
    const base = d.apiVersion.includes('/') ? `/apis/${d.apiVersion}` : `/api/${d.apiVersion}`;
    const nsPart = namespaced ? `/namespaces/${d.metadata.namespace || 'agent-school'}` : '';
    const coll = `${base}${nsPart}/${name}`;
    const r = d.metadata.generateName && !d.metadata.name
      ? await K(coll, { method: 'POST', ct: 'application/json', body: JSON.stringify(d) })
      : await K(`${coll}/${d.metadata.name}?fieldManager=agent-school&force=true`,
                { method: 'PATCH', ct: 'application/apply-patch+yaml', body: JSON.stringify(d) });
    return { s: `${d.kind}/${(r.j && r.j.metadata && r.j.metadata.name) || d.metadata.name} ${r.s}`, j: r.j };
  };

  window.jobLog = async (name, ns = 'agent-school', maxWait = 40000) => {
    const t0 = Date.now(); let st;
    for (;;) {
      st = ((await K(`/apis/batch/v1/namespaces/${ns}/jobs/${name}`)).j || {}).status || {};
      if (st.succeeded || st.failed || Date.now() - t0 > maxWait) break;
      await new Promise(r => setTimeout(r, 4000));
    }
    const pods = (await K(`/api/v1/namespaces/${ns}/pods?labelSelector=job-name%3D${name}`)).j.items
      .sort((a, b) => (a.metadata.creationTimestamp < b.metadata.creationTimestamp ? 1 : -1));
    const p = pods[0]; let log = '';
    if (p) log = await fetch(`/api/kubernetes/api/v1/namespaces/${ns}/pods/${p.metadata.name}/log`,
                             { headers: { 'X-CSRFToken': csrf() } }).then(r => r.text());
    return { s: st.succeeded, f: st.failed, a: st.active, pod: p && p.metadata.name, log };
  };

  window.clean = (t) => t.replace(/sk-oai-[A-Za-z0-9_-]+/g, 'sk-oai-***');

  // The export Job runs mlflow_export.py (ConfigMap tape-mlflow-export-src)
  // on the 101 image under the noc-assistant SA; capture.js reads its log.
  window.runExport = async (ns = 'agent-school') => {
    await K(`/apis/batch/v1/namespaces/${ns}/jobs/tape-mlflow-export?propagationPolicy=Background`, { method: 'DELETE' });
    for (let i = 0; i < 15 && (await K(`/apis/batch/v1/namespaces/${ns}/jobs/tape-mlflow-export`)).s === 200; i++)
      await new Promise(r => setTimeout(r, 2000));
    const job = {
      apiVersion: 'batch/v1', kind: 'Job',
      metadata: { name: 'tape-mlflow-export', namespace: ns },
      spec: { backoffLimit: 0, ttlSecondsAfterFinished: 7200, template: { spec: {
        restartPolicy: 'Never', serviceAccountName: 'noc-assistant',
        volumes: [{ name: 'src', configMap: { name: 'tape-mlflow-export-src' } }],
        containers: [{
          name: 'export',
          image: `image-registry.openshift-image-registry.svc:5000/${ns}/noc-assistant:latest`,
          command: ['python', '/src/mlflow_export.py'],
          envFrom: [{ configMapRef: { name: 'mlflow-tracking' } }],
          volumeMounts: [{ name: 'src', mountPath: '/src' }],
          securityContext: { allowPrivilegeEscalation: false, capabilities: { drop: ['ALL'] },
                             runAsNonRoot: true, seccompProfile: { type: 'RuntimeDefault' } },
        }],
      } } },
    };
    const r = await K(`/apis/batch/v1/namespaces/${ns}/jobs`, { method: 'POST', ct: 'application/json', body: JSON.stringify(job) });
    if (r.s !== 201) throw new Error(`export job: HTTP ${r.s}`);
    return jobLog('tape-mlflow-export', ns, 120000);
  };
})();
