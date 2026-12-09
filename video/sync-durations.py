#!/usr/bin/env python3
"""Sync course walkthrough durations after (re)producing the mp4s.

Reads each course mp4's duration (ffprobe if installed, else the mp4's own
moov/mvhd header, so CI needs no ffmpeg) and rewrites:
  - docs/index.html      COURSES[].len values (card badge + walkthrough button)
  - docs/tests/site.test.js   expected-duration map
  - <course>/README.md   the "A narrated walkthrough (M:SS)" line

Run from the repo root after `python3 video/produce.py video/specs/<c>.json`:
  python3 video/sync-durations.py          # apply
  python3 video/sync-durations.py --check  # verify only (exit 1 on drift)
"""
import json, re, shutil, subprocess, sys
from pathlib import Path

DIRS = {'101': '101-noc-assistant', '102': '102-noc-assistant-sandboxed', '201': '201-rca-investigator', '202': '202-fraud-triage',
        '301': '301-closed-loop-netops', '302': '302-energy-optimizer',
        '303': '303-constrained-identified', '304': '304-agent-secops', '401': '401-skilled-governed'}

def mvhd_seconds(path):
    """Duration from the MP4's own movie header (moov/mvhd), no ffprobe needed."""
    import struct
    with open(path, 'rb') as f:
        data = f.read()
    def boxes(buf, start, end):
        i = start
        while i + 8 <= end:
            size, kind = struct.unpack('>I4s', buf[i:i + 8])
            head = 8
            if size == 1:
                size = struct.unpack('>Q', buf[i + 8:i + 16])[0]; head = 16
            elif size == 0:
                size = end - i
            if size < head:
                break
            yield kind, i + head, i + size
            i += size
    for kind, s0, e0 in boxes(data, 0, len(data)):
        if kind == b'moov':
            for k, s1, _ in boxes(data, s0, e0):
                if k == b'mvhd':
                    if data[s1] == 1:   # version 1: 64-bit times
                        scale, dur = struct.unpack('>IQ', data[s1 + 20:s1 + 32])
                    else:
                        scale, dur = struct.unpack('>II', data[s1 + 12:s1 + 20])
                    return dur / scale
    raise SystemExit(f'FATAL: no moov/mvhd box in {path}')

def seconds(path):
    if shutil.which('ffprobe'):
        out = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration',
                              '-of', 'json', path], capture_output=True, text=True, check=True)
        return float(json.loads(out.stdout)['format']['duration'])
    return mvhd_seconds(path)

def mmss(path):
    sec = seconds(path)
    return f"{int(sec // 60)}:{int(sec % 60):02d}"

def read(p):
    return Path(p).read_text(encoding='utf-8')

def write(p, s):
    Path(p).write_text(s, encoding='utf-8')

def main():
    check = '--check' in sys.argv
    durs = {c: mmss(f"{d}/images/{d}.mp4") for c, d in DIRS.items()}
    print('measured:', durs)
    drift = False

    p = 'docs/index.html'; s = read(p)
    for c, v in durs.items():
        pat = re.compile(r'(\{id:"%s",dir:"[^"]+",title:"[^"]+",len:")([0-9:]+)(")' % c)
        m = pat.search(s)
        if not m: sys.exit(f'FATAL: course {c} len not found in {p}')
        if m.group(2) != v:
            drift = True
            print(f'{p}: {c} {m.group(2)} -> {v}')
            if not check: s = pat.sub(r'\g<1>%s\g<3>' % v, s)
    if not check: write(p, s)

    p = 'docs/tests/site.test.js'; s = read(p)
    for c, v in durs.items():
        pat = re.compile(r"('%s': '▶ )([0-9:]+)(')" % c)
        m = pat.search(s)
        if not m: sys.exit(f'FATAL: course {c} expectation not found in {p}')
        if m.group(2) != v:
            drift = True
            print(f'{p}: {c} {m.group(2)} -> {v}')
            if not check: s = pat.sub(r'\g<1>%s\g<3>' % v, s)
    # the 301 detail-view literal (F1 walkthrough button check)
    pat = re.compile(r"(walk\.includes\(')([0-9:]+)('\))")
    m = pat.search(s)
    if m and m.group(2) != durs['301']:
        drift = True
        print(f"{p}: 301 button literal {m.group(2)} -> {durs['301']}")
        if not check: s = pat.sub(r'\g<1>%s\g<3>' % durs['301'], s)
    if not check: write(p, s)

    for c, d in DIRS.items():
        p = f'{d}/README.md'; s = read(p)
        pat = re.compile(r'(A narrated walkthrough \()([0-9]+:[0-9]{2})(\))')
        m = pat.search(s)
        if not m: sys.exit(f'FATAL: walkthrough duration not found in {p}')
        if m.group(2) != durs[c]:
            drift = True
            print(f'{p}: {m.group(2)} -> {durs[c]}')
            if not check:
                s = pat.sub(r'\g<1>%s\g<3>' % durs[c], s, count=1)
                write(p, s)

    if check and drift: sys.exit('DRIFT: site/tests/READMEs out of sync with mp4 durations')
    print('check OK: site, tests, and READMEs match mp4 durations' if check else 'synced.')

if __name__ == '__main__':
    main()
