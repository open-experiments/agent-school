#!/usr/bin/env python3
"""Draw red highlight boxes on a screenshot or architecture PNG for video cuts.

    python3 video/highlight.py IN.png OUT.png X Y W H [X Y W H ...] [--scale 2]

X Y W H are in the source's own units; --scale multiplies them (use 2 for the
architecture PNGs, which are rendered at twice their SVG viewBox). The box is a
6 px red frame drawn 8 px outside the area, the style used across the videos.
"""
import argparse
from PIL import Image, ImageDraw

p = argparse.ArgumentParser()
p.add_argument("src")
p.add_argument("out")
p.add_argument("box", nargs="+", type=float)
p.add_argument("--scale", type=float, default=1.0)
a = p.parse_args()
if len(a.box) % 4:
    p.error("boxes come in groups of four: X Y W H")
im = Image.open(a.src).convert("RGB")
d = ImageDraw.Draw(im)
for i in range(0, len(a.box), 4):
    x, y, w, h = (v * a.scale for v in a.box[i:i + 4])
    d.rectangle([x - 8, y - 8, x + w + 8, y + h + 8], outline=(255, 34, 0), width=6)
im.save(a.out)
