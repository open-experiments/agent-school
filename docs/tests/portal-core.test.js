// Portal player against the Rome (RHOAI 3.6) tapes.
// P1  every tape runs end to end: each step replays, its "Take me there" verifies, course completes
// P2  gating: what a step creates is hidden before that step runs and visible after
// P3  Deployments lists the shared MaaS models on every tape, plus each course's own predictor
// P4  102: project openshell in the terminal bar, sandbox noc on the Agents page
// P5  bogus tape message; no page or console errors anywhere
// Run via docs/tests/run.sh, or standalone with BASE_URL / CHROMIUM_PATH.
const { chromium } = require('playwright');
const BASE = process.env.BASE_URL || 'http://localhost:8777';
const TAPES = { '101-rome': 8, '102-rome': 6, '201-rome': 3, '202-rome': 8, '301-rome': 8, '302-rome': 6,
                '303-rome': 7, '304-rome': 6, '401-rome': 4 };
const OWN_MODEL = { '202-rome': 'fraud-detector', '301-rome': 'netops-remediation-risk', '302-rome': 'sustainability-scorer' };
const SHARED = ['gemma4-26b-a4b-it-fp8', 'redhataiqwen36-35b-a3b-fp8', 'small-cpu'];

(async () => {
  const browser = await chromium.launch(process.env.CHROMIUM_PATH ? { executablePath: process.env.CHROMIUM_PATH, args: ['--no-sandbox'] } : {});
  const results = [];
  const errs = [];
  const check = (n, c, x = '') => results.push(`${c ? 'PASS' : 'FAIL'} | ${n}${x ? ' | ' + x : ''}`);
  const load = async (tape) => {
    const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
    page.on('pageerror', e => errs.push(`${tape} pageerror: ${String(e).slice(0, 120)}`));
    page.on('console', m => { if (m.type() === 'error') errs.push(`${tape} console: ${m.text().slice(0, 120)}`); });
    await page.goto(`${BASE}/portal/index.html?tape=${tape}&pace=instant`, { waitUntil: 'domcontentloaded' });
    await page.waitForFunction(() => typeof TAPE !== 'undefined' && TAPE !== null, null, { timeout: 15000 });
    return page;
  };
  const runCur = async (page) => {
    await page.evaluate(() => runStep());
    await page.waitForFunction(() => !playing && ran.has(cur), null, { timeout: 120000 });
  };
  const content = (page, p, tab) => page.evaluate(([p, tab]) => { if (tab) tabs[p] = tab; go(p); return document.getElementById('content').innerText; }, [p, tab]);

  // P1 + P3: full run of every tape
  for (const [tape, n] of Object.entries(TAPES)) {
    const page = await load(tape);
    const steps = await page.evaluate(() => TAPE.steps.length);
    check(`P1 ${tape} has ${n} steps`, steps === n, String(steps));
    for (let i = 0; i < steps; i++) {
      if (i > 0) await page.click('#gnext');
      await runCur(page);
      await page.click('#gnav');
    }
    const done = await page.evaluate(() => ({ txt: document.getElementById('gnext').textContent, found: found.size }));
    check(`P1 ${tape} complete, every step verified`, done.txt.includes('Course complete') && done.found === n, JSON.stringify(done));
    const dep = await content(page, 'models', 'deployments');
    const want = SHARED.concat(OWN_MODEL[tape] ? [OWN_MODEL[tape]] : []);
    check(`P3 ${tape} deployments list ${want.length} models`, want.every(m => dep.includes(m)), want.filter(m => !dep.includes(m)).join(','));
    const proj = await content(page, 'projects');
    check(`P1 ${tape} projects page has no null/ entries`, !proj.includes('null/'));
    await page.close();
  }

  // P2: gating, before vs after the step that creates the object
  {
    const page = await load('101-rome');
    await page.evaluate(() => setStep(5));                       // step 6, earlier steps marked done
    await runCur(page);
    let xp = await content(page, 'experiments', 'runs');
    check('P2 101 sweep experiment hidden before step 7', !xp.includes('5gprod-anomaly-sweep'));
    await page.click('#gnav');                                   // verify step 6, which enables Next
    await page.click('#gnext');
    await runCur(page);
    xp = await content(page, 'experiments', 'runs');
    check('P2 101 sweep experiment visible after step 7', xp.includes('5gprod-anomaly-sweep'));
    await page.close();
  }
  {
    const page = await load('202-rome');
    let reg = await content(page, 'models', 'registry');
    check('P2 202 registry empty before step 5', !reg.includes('fraud'));
    await page.evaluate(() => setStep(4));
    await runCur(page);
    reg = await content(page, 'models', 'registry');
    check('P2 202 registry lists the model after step 5', reg.includes('fraud'));
    await page.close();
  }

  // P4: 102 lives in project openshell and shows its sandbox as an agent
  {
    const page = await load('102-rome');
    const bar = await page.evaluate(() => document.getElementById('termproj').textContent);
    check('P4 102 terminal bar says project openshell', bar === 'openshell', bar);
    let ag = await content(page, 'agents');
    check('P4 102 no agent before step 4', !ag.includes('default--noc'));
    await page.evaluate(() => setStep(3));
    await runCur(page);
    ag = await content(page, 'agents');
    check('P4 102 sandbox noc listed after step 4', ag.includes('noc') && ag.includes('openshell') && ag.includes('OpenShell'));
    await page.evaluate(() => setStep(4));
    await runCur(page);
    const term = await page.evaluate(() => document.getElementById('tout').innerText);
    check('P4 102 step 5 shows the placeholder, never a key', term.includes('openshell:resolve') && !/sk-oai-/.test(term));
    check('P4 102 step 5 shows the denied egress', term.includes('DENIED EACCES'));
    await page.close();
  }
  {
    const page = await load('101-rome');
    const bar = await page.evaluate(() => document.getElementById('termproj').textContent);
    check('P4 other courses keep project agent-school', bar === 'agent-school', bar);
    await page.close();
  }

  // P5: bogus tape, and errors across the suite
  {
    const page = await browser.newPage();
    await page.goto(`${BASE}/portal/index.html?tape=nope`, { waitUntil: 'domcontentloaded' });
    await page.waitForTimeout(1200);
    const txt = await page.evaluate(() => document.getElementById('loading').textContent);
    check('P5 bogus tape message', txt.includes('not found'), txt);
    await page.close();
  }
  check('P5 no page or console errors across suite', errs.length === 0, errs.slice(0, 3).join('; '));

  console.log(results.join('\n'));
  console.log(`\n${results.filter(r => r.startsWith('PASS')).length}/${results.length} passed`);
  await browser.close();
  process.exit(results.some(r => r.startsWith('FAIL')) ? 1 : 0);
})();
