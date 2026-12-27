#!/usr/bin/env python3
"""CYCU 短剧频道 · 从 B站公开 API 抓取真实高清视频数据

- 热门推荐（5 页×20）+ 综合排行榜（100 条）去重后取前 N 条
- 输出 public/data.js（window.SITE_DATA = {...}），供 index.html / watch.html 加载
- 不下载视频文件，仅引用外链（封面 + 播放器地址），不占用服务器存储
"""
import json
import pathlib
import re
import urllib.request

OUT = pathlib.Path("/workspace/shortdrama/public/data.js")
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
HDR = {
    "User-Agent": UA,
    "Referer": "https://www.bilibili.com",
    "Origin": "https://www.bilibili.com",
}
KEEP = 120
POPULAR_PAGES = 6


def get(url):
    req = urllib.request.Request(url, headers=HDR)
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode("utf-8"))


def ranking_items():
    """综合排行榜，字段最完整（含封面/播放量/时长/UP主）。"""
    try:
        d = get("https://api.bilibili.com/x/web-interface/ranking/v2?rid=0&type=all")
    except Exception as e:
        print(f"[warn] ranking 抓取失败: {e}")
        return []
    return d.get("data", {}).get("list", []) or []


def popular_items():
    """热门推荐，多页抓取以获得更大真实样本。"""
    out = []
    for pn in range(1, POPULAR_PAGES + 1):
        try:
            d = get(f"https://api.bilibili.com/x/web-interface/popular?ps=20&pn={pn}")
            out.extend(d.get("data", {}).get("list", []) or [])
        except Exception as e:
            print(f"[warn] popular p{pn} 抓取失败: {e}")
    return out


def norm(it, source):
    bvid = it.get("bvid")
    title = (it.get("title") or "").strip()
    pic = (it.get("pic") or "").strip()
    if not bvid or not title or not pic:
        return None
    stat = it.get("stat", {}) or {}
    owner = it.get("owner", {}) or {}
    return {
        "bvid": bvid,
        "title": re.sub(r"\s+", " ", title),
        "pic": pic.replace("http://", "https://"),
        "owner": (owner.get("name") or "").strip(),
        "tname": (it.get("tname") or "综合").strip(),
        "view": stat.get("view", 0),
        "like": stat.get("like", 0),
        "danmaku": stat.get("danmaku", 0),
        "duration": it.get("duration", 0),
        "pubdate": it.get("pubdate") or it.get("ctime") or 0,
        "desc": re.sub(r"\s+", " ", (it.get("desc") or "")).strip()[:220],
        "src": source,
    }


def fmt_watch(v):
    if v >= 10000:
        return f"{v/10000:.1f}万"
    return str(v)


def main():
    pool, seen = [], set()
    for it in popular_items():
        n = norm(it, "热门")
        if n and n["bvid"] not in seen:
            seen.add(n["bvid"]); pool.append(n)
    for it in ranking_items():
        n = norm(it, "排行榜")
        if n and n["bvid"] not in seen:
            seen.add(n["bvid"]); pool.append(n)

    pool = [x for x in pool if x["duration"]]
    if not pool:
        print("[error] 未抓到任何视频数据")
        raise SystemExit(1)
    pool = pool[:KEEP]

    data = {
        "total": len(pool),
        "videos": pool,
        "sources": {
            "player": "https://player.bilibili.com/player.html?bvid={bvid}&autoplay=1",
            "page": "https://www.bilibili.com/video/{bvid}",
            "cover_https": "https://",
        },
    }
    OUT.write_text(
        "// 由 fetch_videos.py 自动生成 · 数据来源 B站公开 API\n"
        "window.SITE_DATA = " + json.dumps(data, ensure_ascii=False, indent=1) + ";\n",
        encoding="utf-8",
    )
    print(f"[ok] {len(pool)} 条真实视频 -> {OUT} ({OUT.stat().st_size} bytes)")
    for i, v in enumerate(pool[:8], 1):
        print(f"  {i}. [{v['tname']}] {v['title'][:34]} | {v['owner']} | "
              f"{fmt_watch(v['view'])} 播放 | {v['duration']}s")


if __name__ == "__main__":
    main()
