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

KEEP = 900
MIN_DURATION = 60  # 剔除 <60s 的"几秒介绍"短视频，只保留真实内容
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

# 搜索关键词（公开课 / 大学课程 / 知识向 UP主 / 各学科 / 技能教程）
SEARCH_KEYWORDS = [
    "公开课", "大学公开课", "李永乐", "罗翔说刑法", "考研数学", "高等数学",
    "纪录片", "历史", "科普", "编程教程", "英语学习", "心理学",
    # —— 学科扩充 ——
    "微积分", "线性代数", "概率论", "数据结构", "操作系统", "机器学习",
    "深度学习", "经济学原理", "金融学", "会计学", "法考", "教师资格证",
    "英语四级", "英语六级", "雅思", "托福", "日语学习", "韩语学习",
    # —— 技能 / 艺术 / 生活 ——
    "素描教程", "钢琴教程", "健身教程", "营养学", "哲学", "文学",
    "临床医学", "护理学", "中医学", "针灸", "考古", "故宫",
    "书法", "围棋", "前端开发", "Python教程", "Java教程", "PR剪辑",
    "AE特效", "影视后期", "摄影教程", "无人机", "美食教程", "烘焙",
    # —— 基础教育 / 考试 ——
    "早教", "小学奥数", "初中数学", "高中物理", "考研政治", "英语口语",
    "俄语", "法语",
    # —— 第二轮扩充：更多学科 / 职业 / 兴趣分区 ——
    "大学物理", "大学化学", "有机化学", "无机化学", "生物化学", "细胞生物学",
    "分子生物学", "遗传学", "生理学", "病理学", "药理学", "解剖学",
    "大学英语", "英语语法", "英语词汇", "英语听力", "英语写作",
    "德语学习", "西班牙语", "意大利语", "阿拉伯语", "葡萄牙语",
    "会计实操", "注册会计师", "初级会计", "税务师", "审计", "财务管理",
    "证券从业", "基金从业", "银行从业", "公务员考试", "事业单位考试",
    "申论", "行测", "面试技巧", "简历", "职场技能", "办公软件",
    "Excel教程", "Word教程", "PPT教程", "SQL", "数据库", "Linux",
    "Git教程", "Docker", "Kubernetes", "网络安全", "渗透测试",
    "C语言", "C++", "Rust", "Go语言", "Swift", "Kotlin", "Vue", "React",
    "Unity", "Unreal", "游戏开发", "三维建模", "Blender", "C4D", "3Dmax",
    "Maya", "绘画教程", "插画", "水彩", "油画", "国画", "漫画", "漫画教程",
    "乐理", "吉他教程", "尤克里里", "架子鼓", "小提琴", "古筝", "二胡",
    "声乐", "合唱", "播音主持", "配音", "相声", "京剧", "越剧", "昆曲",
    "游泳", "羽毛球", "篮球教学", "足球教学", "乒乓球", "网球", "瑜伽",
    "太极", "武术", "搏击", "跑步", "马拉松", "滑雪", "攀岩",
    "天文", "地理", "气象", "地质", "海洋", "生态", "环境科学",
    "农业", "园艺", "宠物", "养猫", "养狗", "汽车维修", "驾照", "摩托车",
    "收纳", "家政", "育儿", "母婴", "手工", "编织", "刺绣", "陶艺",
    "咖啡", "茶艺", "调酒", "西餐", "甜品", "面包", "蛋糕", "川菜", "粤菜",
    "旅行", "攻略", "自驾", "露营", "徒步", "骑行", "摄影后期",
    "视频剪辑", "短视频制作", "自媒体", "直播带货", "电商", "跨境电商",
    "广告设计", "UI设计", "平面设计", "包装设计", "字体设计",
    "室内设计", "建筑设计", "园林景观", "装修", "家装", "房产",
    "法律", "合同法", "婚姻法", "公司法", "刑法", "民法", "劳动法",
    "军事", "国际关系", "政治学", "社会学", "人类学", "新闻学",
    "传播学", "教育学", "心理学导论", "认知科学", "哲学导论",
    "数学竞赛", "物理竞赛", "化学竞赛", "生物竞赛", "信息学奥赛",
    "英语启蒙", "少儿编程", "STEAM", "机器人", "乐高", "绘本",
    "围棋入门", "象棋", "国际象棋", "桥牌", "魔方",
    "考研英语", "考研专业课", "四六级", "专四", "专八",
    "日语N1", "日语N2", "托福阅读", "雅思写作", "GRE", "GMAT",
    "公务员", "选调生", "军队文职", "教师资格", "护士资格", "执业医师",
    "一级建造师", "二级建造师", "造价工程师", "消防工程师", "监理工程师",
    "人力资源", "心理咨询师", "社会工作师",
    "量子力学", "相对论", "弦论", "天体物理", "黑洞", "宇宙",
    "人工智能", "大模型", "ChatGPT", "提示词", "AIGC", "AI绘画", "AI视频",
    "数字孪生", "区块链", "比特币", "量化交易", "股票", "基金", "理财",
    "期货", "外汇", "保险", "宏观经济", "微观经济", "国际贸易", "市场营销",
    "管理", "创业", "商业模式", "供应链", "物流", "人力资源课",
    "写作", "小说创作", "剧本杀", "辩论", "演讲", "逻辑学", "批判性思维",
    "记忆法", "速读", "思维导图", "时间管理", "习惯养成", "个人成长",
    "情商", "沟通", "谈判", "销售", "客户服务", "领导力", "团队管理",
    "项目管理", "产品经理", "运营", "数据分析", "数据可视化", "爬虫",
    "人工智能数学", "深度学习入门", "强化学习", "自然语言处理", "计算机视觉",
    "编译原理", "计算机网络", "组成原理", "数字电路", "模拟电路",
    "电工", "电子", "单片机", "嵌入式", "Arduino", "树莓派",
    "机械设计", "机械制图", "AutoCAD", "SolidWorks", "UG", "3D打印",
    "新能源", "光伏", "风电", "储能", "电池", "电动车", "氢能",
    "航空", "航天", "火箭", "卫星", "飞行员", "民航",
    "医学考研", "口腔医学", "眼科", "耳鼻喉", "皮肤科", "精神医学",
    "康复医学", "预防医学", "中药学", "方剂学", "推拿", "气功",
    "护理考研", "健康管理", "公共营养师", "食品安全", "体检",
    "生物信息", "基因组", "蛋白质", "神经科学", "脑科学",
    "数学建模", "统计", "计量经济", "博弈论", "运筹学", "密码学",
    "天文学", "星座", "占星", "风水", "八字", "紫微",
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


def to_sec(dur):
    """把 duration 统一转成秒：数字秒 / "MM:SS" / "H:MM:SS" / 数字字符串 / 毫秒。"""
    if dur is None:
        return 0
    if isinstance(dur, str) and ":" in dur:
        parts = [int(x) for x in dur.split(":")]
        sec = 0
        for p in parts:
            sec = sec * 60 + p
        return sec
    if isinstance(dur, (int, float)):
        d = int(dur)
        if d > 1000000:  # 毫秒
            return d // 1000
        return d
    try:
        return int(dur)
    except Exception:
        return 0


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
    dur = to_sec(it.get("duration", 0))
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
           "轻音少女", "辉夜大小姐", "命运石之门",
           # —— 经典 / 热门扩充 ——
           "排球少年", "我推的孩子", "蓝锁", "电锯人", "无职转生",
           "关于我转生变成史莱姆", "从零开始的异世界生活", "刀剑神域", "一拳超人",
           "齐木楠雄", "黑子的篮球", "灌篮高手", "龙珠", "火影忍者", "海贼王",
           "死神", "银魂", "名侦探柯南", "蜡笔小新", "哆啦A梦", "精灵宝可梦",
           "奥特曼", "机动战士高达", "新世纪福音战士",
           # —— 第三轮扩充：经典老番 / 神作 / 治愈 ——
           "夏目友人帐", "虫师", "少女终末旅行", "天元突破", "斩服少女",
           "CLANNAD", "Angel Beats", "未闻花名", "声之形", "你的名字",
           "天气之子", "铃芽之旅", "千与千寻", "龙猫", "哈尔的移动城堡",
           "天空之城", "幽灵公主", "侧耳倾听", "萤火之森", "狼的孩子雨和雪",
           "攻壳机动队", "星际牛仔", "混沌武士", "钢之炼金术师", "全职猎人",
           "Fate stay night", "魔法少女小圆", "物语系列", "凉宫春日",
           "幸运星", "冰菓", "青春猪头少年", "为美好的世界献上祝福",
           "Overlord", "记录的地平线", "游戏人生", "擅长捉弄的高木同学",
           "月刊少女野崎君", "龙与虎", "中二病也要谈恋爱", "日常",
           "银之匙", "食戟之灵", "中华小当家", "孤独的美食家",
           "深夜食堂", "玉子市场", "小林家的龙女仆", "干物妹小埋",
           "摇曳露营", "吹响吧上低音号", "欢迎来到实力至上主义的教室",
           "五等分的花嫁", "堀与宫村", "租借女友", "魔法禁书目录",
           "某科学的超电磁炮", "灼眼的夏娜", "零之使魔", "问题儿童都来自异世界",
           "文豪野犬", "驱魔少年", "家庭教师", "石纪元", "约定的梦幻岛",
           "地狱乐", "怪兽8号", "胆大党", "肌肉魔法使马修", "药屋少女的呢喃",
           "香格里拉边境", "迷宫饭", "无职转生第二季", "我推的孩子第二季",
           "咒术回战怀玉", "鬼灭之刃无限列车", "进击的巨人最终季",
           "排球少年垃圾场决战", "Blue Lock", "MyGO", "GBC",
           "吹响吧上低音号第三季", "紫罗兰永恒花园外传", "紫罗兰永恒花园剧场版"]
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
            dur = to_sec(r.get("duration", 0))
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
        # 课程/教学类关键词归类到「知识公开课」，其余按搜索结果的真实分区
        is_course = any(k in kw for k in ["公开课", "考研", "数学", "课程", "教程", "学习",
                                          "微积分", "线性代数", "概率论", "数据结构", "操作系统",
                                          "机器学习", "深度学习", "法考", "教师资格",
                                          "雅思", "托福", "奥数", "早教", "学", "导论",
                                          "原理", "会计", "金融", "经济学", "护理", "中医"])
        for r in res:
            items.append({
                "bvid": r.get("bvid"),
                "title": r.get("title", ""),
                "pic": r.get("pic"),
                "owner": {"name": r.get("author", "")},
                "tname": "知识公开课" if is_course else r.get("tname", "知识"),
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

    pool = [x for x in pool if x["duration"] >= MIN_DURATION]
    if not pool:
        print("[error] 未抓到任何视频")
        raise SystemExit(1)
    # 重点栏目按配额保留（动漫番剧 / 知识公开课），其余补足，避免单一分类刷屏
    bangumi = [x for x in pool if x["tname"] == "动漫番剧"]
    course = [x for x in pool if x["tname"] == "知识公开课"]
    rest = [x for x in pool if x["tname"] not in SPECIAL_TNAMES]
    BANGUMI_QUOTA = min(len(bangumi), 300)
    COURSE_QUOTA = min(len(course), 380)
    bangumi = bangumi[:BANGUMI_QUOTA]
    course = course[:COURSE_QUOTA]
    pool = (bangumi + course + rest)[:KEEP]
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
