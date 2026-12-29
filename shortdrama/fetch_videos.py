#!/usr/bin/env python3
"""CYCU 视频频道 · 从 B站公开 API 抓取真实高清视频数据（多分区 + wbi 搜索扩充版）

- 综合排行榜(100) + 热门推荐(6页) + 多分区榜单（含风控重试）
- wbi 签名搜索：公开课/大学课程/动漫番剧等关键词（真实标题/封面/UP主）
- 番剧 season 详情：拿每集真实 bvid + 封面 + 评分（可站内播放）
- 输出 public/data.js（window.SITE_DATA = {...}），供 index/watch/channel.html 加载
- 不下载视频文件，仅外链引用；不含任何外部跳转地址
"""
import json
import pathlib
import re
import time
import urllib.parse
import urllib.request
import hashlib
import gzip
import subprocess

try:
    import brotli  # B站部分接口(br)需 brotli 解压
    _HAVE_BROTLI = True
except ImportError:
    _HAVE_BROTLI = False

OUT = pathlib.Path(__file__).parent / "public" / "data.js"
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
COOKIE = ("buvid3=0A2F8A2A-7E2D-4C4E-8B0A-1E2F3A4B5C6Dinfoc; "
          "b_nut=1; CURRENT_FNVAL=4048; "
          "buvid4=7E2D4C4E-8B0A-1E2F-3A4B-5C6D7E8F9A0Binfoc")
HDR = {"User-Agent": UA, "Referer": "https://www.bilibili.com",
       "Origin": "https://www.bilibili.com", "Cookie": COOKIE}

KEEP = 520
POPULAR_PAGES = 6
RETRY = 3
SPECIAL_TNAMES = {"动漫番剧", "知识公开课"}  # 始终保留，不被截断
PER_REGION_LIMIT = 40  # 每分区最多取多少条，减少冗余

REGIONS = {
    119: "舞蹈", 129: "生活", 160: "亲子", 181: "影视", 188: "数码", 234: "娱乐",
    211: "汽车", 223: "美食", 217: "动物圈", 155: "鬼畜", 177: "电视剧",
    1: "动画", 3: "音乐", 36: "知识", 4: "游戏", 138: "时尚", 5: "科技",
    167: "纪录片", 13: "番剧", 176: "电影",
}

# wbi 搜索关键词（公开课 / 大学课程 / 知识向 UP主）
SEARCH_KEYWORDS = [
    "公开课", "大学公开课", "李永乐", "罗翔说刑法", "考研数学", "高等数学",
    "纪录片", "历史", "科普", "编程教程", "英语学习", "心理学",
]


def _maybe_decompress(raw, enc):
    """按 Content-Encoding 或魔数解压，兜底返回原字节。"""
    if enc == "gzip":
        try:
            return gzip.decompress(raw)
        except Exception:
            return raw
    if enc == "br":
        if _HAVE_BROTLI:
            try:
                return brotli.decompress(raw)
            except Exception:
                return raw
        return raw
    # 无 header：尝试魔数检测
    if raw[:2] == b"\x1f\x8b":
        try:
            return gzip.decompress(raw)
        except Exception:
            return raw
    return raw


def get(url, hdr=None, timeout=20):
    h = dict(HDR)
    h["Accept"] = "application/json, text/plain, */*"
    h["Accept-Language"] = "zh-CN,zh;q=0.9"
    h["Accept-Encoding"] = "gzip, deflate, br"
    if hdr:
        h.update(hdr)
    req = urllib.request.Request(url, headers=h)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = _maybe_decompress(r.read(), r.headers.get("Content-Encoding"))
        return json.loads(raw.decode("utf-8"))


def curl_get(url, timeout=20):
    """用 curl 子进程请求（HTTP/2 指纹更接近浏览器，搜索接口更稳）。"""
    cmd = [
        "curl", "-s", "--compressed", "--max-time", str(timeout),
        "-H", f"User-Agent: {UA}",
        "-H", "Referer: https://www.bilibili.com/video",
        "-H", "Origin: https://www.bilibili.com",
        "-H", "Accept: application/json, text/plain, */*",
        "-H", "Accept-Language: zh-CN,zh;q=0.9",
        "-H", "Accept-Encoding: gzip, deflate, br",
        "-H", f"Cookie: {COOKIE}",
        url,
    ]
    try:
        out = subprocess.run(cmd, capture_output=True, timeout=timeout + 5)
        return json.loads(out.stdout.decode("utf-8"))
    except Exception:
        return None


def get_retry(url, tries=RETRY, require_result=True, use_curl=False):
    """请求并重试；require_result=True 时把"code=0 但 result 空"也视为风控重试。"""
    fetcher = curl_get if use_curl else get
    for i in range(tries):
        try:
            d = fetcher(url)
            if not d:
                time.sleep(1.2 + i * 0.8)
                continue
            if d.get("code") == 0:
                if require_result and d.get("data") is None:
                    time.sleep(1.5 + i)
                    continue
                return d
            if d.get("code") in (-352, -412):
                time.sleep(1.2 + i * 0.8)
                continue
            return d
        except Exception as e:
            if i == tries - 1:
                print(f"[warn] {url.split('?')[0].split('/')[-1]} 重试{i+1}次后失败: {str(e)[:50]}")
            time.sleep(0.6)
    return None


# ---- wbi 签名 ----
_wbi = {"img_key": "", "sub_key": ""}


def load_wbi():
    try:
        nav = get("https://api.bilibili.com/x/web-interface/nav")
        wbi = (nav.get("data") or {}).get("wbi_img", {})
        _wbi["img_key"] = wbi.get("img_url", "").rsplit("/", 1)[-1].split(".")[0]
        _wbi["sub_key"] = wbi.get("sub_url", "").rsplit("/", 1)[-1].split(".")[0]
        return bool(_wbi["img_key"] and _wbi["sub_key"])
    except Exception as e:
        print(f"[warn] wbi 键获取失败: {str(e)[:60]}")
        return False


def wbi_url(path, params):
    p = dict(params)
    p["wts"] = int(time.time())
    p = {k: ("".join(c for c in str(v) if c not in "!'()*") if isinstance(v, str) else v)
         for k, v in p.items()}
    qs = urllib.parse.urlencode(sorted(p.items()))
    p["w_rid"] = hashlib.md5((qs + _wbi["img_key"] + _wbi["sub_key"]).encode()).hexdigest()
    return "https://api.bilibili.com" + path + "?" + urllib.parse.urlencode(p)


def norm(it, source, tname_fallback=""):
    bvid = it.get("bvid")
    title = (it.get("title") or "").strip()
    title = re.sub(r"<[^>]+>", "", title)  # 去掉搜索结果里的 <em> 高亮
    pic = (it.get("pic") or "").strip()
    if not bvid or not title or not pic:
        return None
    stat = it.get("stat", {}) or {}
    owner = it.get("owner", {}) or {}
    if isinstance(owner, str):
        owner = {"name": owner}
    tname = (it.get("tname") or tname_fallback or "综合").strip()
    # duration 可能是数字秒，也可能是 "MM:SS" / "H:MM:SS" 字符串（搜索结果）
    dur = it.get("duration", 0)
    if isinstance(dur, str) and ":" in dur:
        parts = [int(x) for x in dur.split(":")]
        sec = 0
        for p in parts:
            sec = sec * 60 + p
        dur = sec
    if isinstance(dur, (int, float)) and dur > 1000000:
        # 番剧 season 详情 duration 为毫秒（如一集 1421000ms ≈ 23.7min）
        dur = int(dur // 1000)
    return {
        "bvid": bvid,
        "title": re.sub(r"\s+", " ", re.sub(r"&lt;|&gt;|&amp;|&quot;|&#39;", " ", title)).strip(),
        "pic": pic.replace("http://", "https://").replace("//i", "https://i", 1)
        if pic.startswith("//") else pic.replace("http://", "https://"),
        "owner": (owner.get("name") or "").strip(),
        "tname": tname,
        "view": stat.get("view", 0),
        "like": stat.get("like", 0),
        "danmaku": stat.get("danmaku", 0),
        "duration": dur,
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


# ---- 番剧 / 动漫（双通道：season 名 + video 正片搜索） ----
def fetch_bangumi(pool, seen):
    """番剧接入：
    通道A media_bangumi 搜索拿 season 名（正片封面来源，season 详情 eps 免登录常被锁）；
    通道B video 搜索番剧名拿可播放的 bvid，按时长/标题筛选正片（≥4分钟且含剧名/第X话）。
    """
    kws = ["间谍过家家", "葬送的芙莉莲", "鬼灭之刃", "孤独摇滚", "咒术回战",
           "我的青春恋爱物语", "紫罗兰永恒花园", "进击的巨人", "四月是你的谎言",
           "轻音少女", "辉夜大小姐", "命运石之门"]
    n = 0
    for i, kw in enumerate(kws):
        # 通道A：media_bangumi 拿封面 & 校验 season 存在
        cover = ""
        d = get_retry(plain_search_url("media_bangumi", kw), tries=2,
                      require_result=True, use_curl=True)
        bres = (d or {}).get("data", {}).get("result") or []
        if bres:
            cover = (bres[0].get("cover") or "").replace("http://", "https://")
            if cover.startswith("//"):
                cover = "https:" + cover
        # 通道B：video 搜索拿可播放 bvid（正片筛选）
        d = get_retry(plain_search_url("video", kw), tries=2,
                      require_result=True, use_curl=True)
        vres = (d or {}).get("data", {}).get("result") or []
        picked = 0
        for r in vres:
            if picked >= 6:
                break
            dur = r.get("duration", 0)
            if isinstance(dur, str) and ":" in dur:
                parts = [int(x) for x in dur.split(":")]
                sec = 0
                for p in parts:
                    sec = sec * 60 + p
                dur = sec
            title = re.sub(r"<[^>]+>", "", r.get("title", "")).strip()
            # 正片判定：时长≥4分钟 且 (标题含剧名 或 含"第X话/集/话")
            has_ep = bool(re.search(r"第\s*\d+\s*[话集]", title))
            has_name = kw in title
            if dur >= 240 and (has_ep or has_name):
                v = norm({
                    "bvid": r.get("bvid"),
                    "title": title,
                    "pic": r.get("pic") or cover,
                    "owner": {"name": "番剧·" + kw},
                    "tname": "动漫番剧",
                    "stat": {"view": r.get("play", 0), "like": r.get("like", 0), "danmaku": r.get("danmaku", 0)},
                    "duration": dur,
                    "pubdate": r.get("pubdate", 0),
                    "desc": f"{kw} · 番剧精选，站内播放",
                }, "番剧·" + kw, "动漫番剧")
                if v and v["bvid"] not in seen:
                    seen.add(v["bvid"]); pool.append(v); n += 1; picked += 1
        # 番剧搜索同样频率敏感，关键词间留缓冲
        if i < len(kws) - 1:
            time.sleep(2.2)
    print(f"[fetch] 番剧接入 +{n}")
    return n


def plain_search_url(st, kw, page=1, size=20):
    """非 wbi 签名搜索接口：/x/web-interface/search/type（未被风控，稳定可用）"""
    p = {"search_type": st, "keyword": kw, "page": page}
    if st == "video":
        p["page_size"] = size
    return "https://api.bilibili.com/x/web-interface/search/type?" + urllib.parse.urlencode(p)


# ---- 公开课 / 知识向搜索 ----
def fetch_searches(pool, seen):
    n = 0
    for i, kw in enumerate(SEARCH_KEYWORDS):
        d = get_retry(plain_search_url("video", kw), tries=2,
                      require_result=True, use_curl=True)
        res = (d or {}).get("data", {}).get("result") or []
        items = []
        for r in res:
            items.append({
                "bvid": r.get("bvid"),
                "title": r.get("title", ""),
                "pic": r.get("pic"),
                "owner": {"name": r.get("author", "")},
                "tname": "知识公开课" if any(k in kw for k in ["公开课", "考研", "数学", "课程"]) else r.get("tname", "知识"),
                "stat": {"view": r.get("play", 0), "like": r.get("like", 0), "danmaku": r.get("danmaku", 0)},
                "duration": r.get("duration", 0),
                "pubdate": r.get("pubdate", 0),
                "desc": r.get("description", ""),
            })
        n += add(pool, seen, items, "知识·" + kw, "知识")
        # 关键：搜索接口频率敏感，关键词间必须留 ≥2.2s 缓冲
        if i < len(SEARCH_KEYWORDS) - 1:
            time.sleep(2.2)
    print(f"[fetch] 关键词搜索 +{n}")
    return n


def main():
    pool, seen = [], set()
    load_wbi()

    # 1) 综合排行榜
    d = get_retry("https://api.bilibili.com/x/web-interface/ranking/v2?rid=0&type=all")
    if d:
        add(pool, seen, d.get("data", {}).get("list", []) or [], "排行榜")
    print(f"[fetch] 排行榜后累计 {len(pool)}")

    # 2) 热门
    for pn in range(1, POPULAR_PAGES + 1):
        d = get_retry(f"https://api.bilibili.com/x/web-interface/popular?ps=20&pn={pn}")
        if d:
            add(pool, seen, d.get("data", {}).get("list", []) or [], "热门")
    print(f"[fetch] 热门后累计 {len(pool)}")

    # 3) 多分区
    ok = 0
    for rid, name in REGIONS.items():
        got = False
        for _ in range(4):
            d = get_retry(f"https://api.bilibili.com/x/web-interface/ranking/v2?rid={rid}&type=all")
            if d and d.get("data"):
                add(pool, seen, d.get("data", {}).get("list", []) or [], f"分区·{name}", name)
                got = True
                break
        if got:
            ok += 1
        time.sleep(0.25)
    print(f"[fetch] 分区成功 {ok}/{len(REGIONS)} · 累计 {len(pool)}")

    # 4) 关键词搜索（公开课/知识）
    fetch_searches(pool, seen)
    # 5) 番剧/动漫
    fetch_bangumi(pool, seen)

    pool = [x for x in pool if x["duration"]]
    if not pool:
        print("[error] 未抓到任何视频")
        raise SystemExit(1)
    # 保证"动漫番剧 / 知识公开课"始终保留（置于列表前部，不会被截断）
    specials = [x for x in pool if x["tname"] in SPECIAL_TNAMES]
    rest = [x for x in pool if x["tname"] not in SPECIAL_TNAMES]
    pool = (specials + rest)[:KEEP]
    # 每分区限额：避免单一分类刷屏（热门/日常/搞笑过多）
    seen_cat = {}
    limited = []
    for x in pool:
        c = x["tname"]
        seen_cat[c] = seen_cat.get(c, 0) + 1
        if c in SPECIAL_TNAMES or seen_cat[c] <= PER_REGION_LIMIT:
            limited.append(x)
    pool = limited[:KEEP]
    print(f"[fetch] 截断后 {len(pool)}（动漫番剧 {sum(1 for x in pool if x['tname']=='动漫番剧')} / 知识公开课 {sum(1 for x in pool if x['tname']=='知识公开课')}）")

    data = {
        "total": len(pool),
        "videos": pool,
        "sources": {
            "player": "https://player.bilibili.com/player.html?bvid={bvid}&autoplay=1",
            "cover_https": "https://",
        },
    }
    OUT.write_text(
        "// 由 fetch_videos.py 自动生成 · 数据来源 B站公开 API\n"
        "window.SITE_DATA = " + json.dumps(data, ensure_ascii=False, indent=1) + ";\n",
        encoding="utf-8")
    print(f"[ok] {len(pool)} 条真实视频 -> {OUT} ({OUT.stat().st_size} bytes)")
    for i, v in enumerate(pool[:10], 1):
        print(f"  {i}. [{v['tname']}] {v['title'][:30]} | {v['owner']} | {v['view']} 播放")


if __name__ == "__main__":
    main()
