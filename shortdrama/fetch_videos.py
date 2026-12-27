#!/usr/bin/env python3
"""CYCU 短剧频道 · 从 B站公开 API 抓取真实高清视频数据（多分区扩充版）

- 综合排行榜(100) + 热门推荐(6页) + 多分区榜单（含风控重试）
- 输出 public/data.js（window.SITE_DATA = {...}），供 index.html / watch.html / channel.html 加载
- 不下载视频文件，仅引用外链（封面 + 播放器地址），不占用服务器存储
- 不含任何外部跳转地址（sources.page 已移除）
"""
import json
import pathlib
import re
import time
import urllib.request

OUT = pathlib.Path("/workspace/shortdrama/public/data.js")
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
HDR = {
    "User-Agent": UA,
    "Referer": "https://www.bilibili.com",
    "Origin": "https://www.bilibili.com",
}
KEEP = 400
POPULAR_PAGES = 6
RETRY = 3

# 分区 rid -> 名称（来自 B站分区，稳定可拉取）
REGIONS = {
    119: "舞蹈", 129: "生活", 160: "亲子", 181: "影视",
    188: "数码", 234: "娱乐", 211: "汽车", 223: "美食",
    217: "动物圈", 155: "鬼畜", 177: "电视剧",
    1: "动画", 3: "音乐", 36: "知识", 4: "游戏", 138: "时尚",
    5: "科技", 167: "纪录片", 13: "番剧", 176: "电影",
}


def get(url):
    req = urllib.request.Request(url, headers=HDR)
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode("utf-8"))


def get_retry(url, tries=RETRY):
    """带重试，规避 B站间歇性 -352 风控。"""
    for i in range(tries):
        try:
            d = get(url)
            if d.get("code") == 0:
                return d
            if d.get("code") in (-352,):
                time.sleep(1.2 + i * 0.8)
                continue
            return d  # 其它 code 不重试
        except Exception as e:
            if i == tries - 1:
                print(f"[warn] {url.split('?')[0].split('/')[-1]} 重试{i+1}次后失败: {str(e)[:50]}")
            time.sleep(0.6)
    return None


def norm(it, source, tname_fallback=""):
    bvid = it.get("bvid")
    title = (it.get("title") or "").strip()
    pic = (it.get("pic") or "").strip()
    if not bvid or not title or not pic:
        return None
    stat = it.get("stat", {}) or {}
    owner = it.get("owner", {}) or {}
    tname = (it.get("tname") or tname_fallback or "综合").strip()
    return {
        "bvid": bvid,
        "title": re.sub(r"\s+", " ", title),
        "pic": pic.replace("http://", "https://"),
        "owner": (owner.get("name") or "").strip(),
        "tname": tname,
        "view": stat.get("view", 0),
        "like": stat.get("like", 0),
        "danmaku": stat.get("danmaku", 0),
        "duration": it.get("duration", 0),
        "pubdate": it.get("pubdate") or it.get("ctime") or 0,
        "desc": re.sub(r"\s+", " ", (it.get("desc") or "")).strip()[:220],
        "src": source,
    }


def add(pool, seen, items, source, fb=""):
    n = 0
    for it in items:
        v = norm(it, source, fb)
        if v and v["bvid"] not in seen:
            seen.add(v["bvid"]); pool.append(v); n += 1
    return n


def main():
    pool, seen = [], set()

    # 1) 综合排行榜
    d = get_retry("https://api.bilibili.com/x/web-interface/ranking/v2?rid=0&type=all")
    if d:
        add(pool, seen, d.get("data", {}).get("list", []) or [], "排行榜")
    print(f"[fetch] 排行榜后累计 {len(pool)}")

    # 2) 热门推荐（多页）
    for pn in range(1, POPULAR_PAGES + 1):
        d = get_retry(f"https://api.bilibili.com/x/web-interface/popular?ps=20&pn={pn}")
        if d:
            add(pool, seen, d.get("data", {}).get("list", []) or [], "热门")
    print(f"[fetch] 热门后累计 {len(pool)}")

    # 3) 多分区榜单（含风控重试，多轮以最大化覆盖率）
    ok_regions = 0
    for rid, name in REGIONS.items():
        got = False
        for _ in range(4):
            d = get_retry(f"https://api.bilibili.com/x/web-interface/ranking/v2?rid={rid}&type=all")
            if d and d.get("data"):
                add(pool, seen, d.get("data", {}).get("list", []) or [], f"分区·{name}", name)
                got = True
                break
        if got:
            ok_regions += 1
        else:
            print(f"[warn] 分区 {name}(rid={rid}) 抓取失败（风控）")
        time.sleep(0.25)
    print(f"[fetch] 分区成功 {ok_regions}/{len(REGIONS)} · 累计 {len(pool)}")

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
            "cover_https": "https://",
            # 注意：不再提供外部跳转 page 地址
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
              f"{v['view']} 播放 | {v['duration']}s")


if __name__ == "__main__":
    main()
