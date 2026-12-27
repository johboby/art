#!/usr/bin/env python3
"""Generate minimalist research-style SVG posters for the short-drama showcase page."""
import os

# palette: (num, title, subtitle, accent)
items = [
    ("01", "《破晓》", "都市悬疑 · 12 集", "1f2937"),
    ("02", "《潮汐》", "现实主义 · 8 集", "334155"),
    ("03", "《拾光》", "青春治愈 · 10 集", "52525b"),
    ("04", "《回声》", "科幻实验 · 6 集", "71717a"),
    ("05", "《渡口》", "人文纪实 · 9 集", "a1a1aa"),
    ("06", "《白噪》", "心理剧场 · 7 集", "e4e4e7"),
]

TPL = """<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" width="800" height="450" viewBox="0 0 800 450">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" stop-color="#f8fafc"/>
      <stop offset="1" stop-color="#e4e4e7"/>
    </linearGradient>
    <linearGradient id="band" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0" stop-color="{accent}"/>
      <stop offset="1" stop-color="#f4f4f5"/>
    </linearGradient>
  </defs>
  <rect width="800" height="450" fill="url(#bg)"/>
  <g>
    <rect x="56" y="332" width="64" height="20" fill="#d4d4d8"/>
    <rect x="56" y="332" width="{bw}" height="20" fill="{accent}"/>
    <circle cx="688" cy="356" r="34" fill="none" stroke="#a1a1aa" stroke-width="2"/>
    <circle cx="688" cy="356" r="34" fill="rgba(24,24,27,0.04)"/>
    <polygon points="676,342 702,356 676,370" fill="#27272a"/>
    <text x="56" y="74" font-family="Helvetica, Arial, 'PingFang SC', sans-serif" font-size="30" font-weight="700" fill="#18181b">{num}</text>
    <text x="56" y="132" font-family="Helvetica, Arial, 'PingFang SC', sans-serif" font-size="56" font-weight="800" fill="#18181b">{title}</text>
    <text x="58" y="170" font-family="Helvetica, Arial, sans-serif" font-size="22" letter-spacing="2" fill="#52525b">{sub}</text>
    <text x="56" y="368" font-family="Helvetica, Arial, sans-serif" font-size="16" letter-spacing="3" fill="#71717a">CYCU · SHORT DRAMA</text>
    <text x="56" y="392" font-family="Helvetica, Arial, sans-serif" font-size="14" fill="#a1a1aa">Season 01 · 2026</text>
  </g>
</svg>
"""

out = "/workspace/drama/assets"
os.makedirs(out, exist_ok=True)
for i, (num, title, sub, accent) in enumerate(items, start=1):
    bw = 64 + (i * 60)
    svg = TPL.format(num=num, title=title, sub=sub, accent=accent, bw=bw)
    with open(os.path.join(out, f"poster-{i}.svg"), "w", encoding="utf-8") as f:
        f.write(svg)
    print("wrote", f"poster-{i}.svg")
