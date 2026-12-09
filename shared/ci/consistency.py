#!/usr/bin/env python3
"""Consistency gate: every course carries the same parts, and every list of
courses in the repo names the same courses.

  C1  each course folder has README.md, MANUAL.md, QA/README.md, an
      architecture image, its walkthrough mp4 and poster, a video spec, a
      site poster and a portal tape
  C2  every list of courses agrees: the curriculum table in README.md, the
      site's COURSES and LABS, the portal's LABS, the duration sync, the tape
      rebuild loop in docs/tests/run.sh and the test expectations
  C3  each MANUAL.md follows the template (Just look at it, What you will
      build, Prerequisites, Steps with Why / Do / Expect, Troubleshooting,
      Cleanup), and its tape has one step per MANUAL step
  C4  each README.md opens with a status block and has a Walkthrough video
      section
  C5  every relative link and image in the repo's Markdown resolves
  C6  no link to a retired capture (the Venice tapes) and no "proposed" for
      a course that ships

  python3 shared/ci/consistency.py      # exit 1 on any finding
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
COURSE_RX = re.compile(r'^(\d{3})-[a-z0-9-]+$')
findings = []


def fail(check, msg):
    findings.append(f'{check} | {msg}')


def read(p):
    return (ROOT / p).read_text(encoding='utf-8')


courses = {m.group(1): d.name for d in sorted(ROOT.iterdir())
           if d.is_dir() and (m := COURSE_RX.match(d.name)) and (d / 'README.md').exists()}
ids = sorted(courses)

# C1 parts of a course
for c, d in courses.items():
    for part in ('README.md', 'MANUAL.md', 'QA/README.md', 'images/architecture.png',
                 f'images/{d}.mp4', 'images/walkthrough-poster.png'):
        if not (ROOT / d / part).exists():
            fail('C1', f'{d}/{part} missing')
    for part in (f'video/specs/{c}.json', f'docs/posters/{c}.png', f'docs/portal/tapes/{c}-rome.json'):
        if not (ROOT / part).exists():
            fail('C1', f'{part} missing')

# C2 every list of courses agrees
def agree(name, found):
    found = sorted(set(found))
    if found != ids:
        fail('C2', f'{name} lists {",".join(found)}; the course folders are {",".join(ids)}')

agree('README.md curriculum', re.findall(r'^\| \[(\d{3})\]\(\./', read('README.md'), re.M))
site = read('docs/index.html')
agree('docs/index.html COURSES', re.findall(r'\{id:"(\d{3})",dir:"', site))
agree('docs/index.html LABS', re.findall(r'"(\d{3})"', re.search(r'const LABS=\[([^\]]*)\]', site).group(1)))
for c, d in re.findall(r'\{id:"(\d{3})",dir:"([^"]+)"', site):
    if courses.get(c) != d:
        fail('C2', f'docs/index.html COURSES {c} points at {d}')
agree('docs/portal/index.html LABS', re.findall(r"'(\d{3})'", re.search(r'const LABS=\[([^\]]*)\]', read('docs/portal/index.html')).group(1)))
agree('video/sync-durations.py DIRS', re.findall(r"'(\d{3})': '", re.search(r'DIRS = \{(.*?)\}', read('video/sync-durations.py'), re.S).group(1)))
agree('docs/tests/run.sh tape loop', re.search(r'for c in ([\d ]+); do', read('docs/tests/run.sh')).group(1).split())
agree('docs/tests/site.test.js durations', re.findall(r"'(\d{3})': '▶", read('docs/tests/site.test.js')))
agree('docs/tests/portal-core.test.js TAPES', re.findall(r"'(\d{3})-rome': \d+", read('docs/tests/portal-core.test.js')))
agree('docs/tests/extended.test.js IDS', re.findall(r"'(\d{3})'", re.search(r'const IDS = \[([^\]]*)\]', read('docs/tests/extended.test.js')).group(1)))

# C3 manual template, and the tape mirrors it
for c, d in courses.items():
    m = read(f'{d}/MANUAL.md')
    for h in ('## Just look at it', '## What you will build', '## Prerequisites', '## Step 1:',
              '## Troubleshooting', '## Cleanup'):
        if not re.search('^' + re.escape(h), m, re.M):
            fail('C3', f'{d}/MANUAL.md has no "{h}" section')
    steps = re.findall(r'^## Step (\d+)(?: \(optional\))?: (.+)$', m, re.M)
    if [int(n) for n, _ in steps] != list(range(1, len(steps) + 1)):
        fail('C3', f'{d}/MANUAL.md steps are not numbered 1..{len(steps)}')
    for n, title in steps:
        body = re.search(r'^## Step ' + n + r'\b.*?$(.*?)(?=^## |\Z)', m, re.M | re.S).group(1)
        for tag in ('Why', 'Do', 'Expect'):
            if not re.search(r'\*\*' + tag + r'\b', body):
                fail('C3', f'{d}/MANUAL.md Step {n} has no **{tag}**')
    tp = ROOT / f'docs/portal/tapes/{c}-rome.json'
    if tp.exists():
        tape = json.loads(tp.read_text(encoding='utf-8'))
        if [s['title'] for s in tape['steps']] != [t.strip() for _, t in steps]:
            fail('C3', f'tape {c}-rome.json steps differ from {d}/MANUAL.md: rebuild the tape')

# C4 README opening and walkthrough
for c, d in courses.items():
    r = read(f'{d}/README.md').split('\n')
    first = next((l for l in r[1:] if l.strip()), '')
    if not first.startswith('> **'):
        fail('C4', f'{d}/README.md does not open with a status block (> **...)')
    if '## Walkthrough video' not in r:
        fail('C4', f'{d}/README.md has no "## Walkthrough video" section')

# C5 relative links resolve
LINK = re.compile(r'!?\[[^\]]*\]\(([^)\s]+)(?:\s+"[^"]*")?\)')
for md in sorted(ROOT.rglob('*.md')):
    rel = md.relative_to(ROOT)
    if any(p.startswith('.') or p == 'node_modules' for p in rel.parts):
        continue
    text = re.sub(r'`[^`\n]*`', '', re.sub(r'```.*?```', '', md.read_text(encoding='utf-8'), flags=re.S))
    for target in LINK.findall(text):
        if re.match(r'^[a-z]+:', target) or target.startswith('#'):
            continue
        path = target.split('#')[0]
        if path and not (md.parent / path).resolve().exists():
            fail('C5', f'{rel}: link to {target} does not resolve')

# C6 retired captures, stale status words
for md in sorted(ROOT.rglob('*.md')):
    rel = md.relative_to(ROOT)
    if any(p.startswith('.') or p == 'node_modules' for p in rel.parts):
        continue
    t = md.read_text(encoding='utf-8')
    if re.search(r'tapes/\d{3}-venice\.json', t):
        fail('C6', f'{rel} links a retired Venice tape')
    for c in ids:
        if re.search(r'proposed (?:course )?' + c + r'\b', t):
            fail('C6', f'{rel} calls shipped course {c} proposed')

for f in findings:
    print('FAIL |', f)
print(f'consistency: {len(ids)} courses, {len(findings)} findings')
sys.exit(1 if findings else 0)
