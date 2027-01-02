#!/usr/bin/env python3
"""片羽视频 · 从 B站公开 API 抓取真实高清视频数据

- 综合排行榜 + 热门推荐(6页) + 多分区榜单（风控重试）
- 公开课/知识向关键词搜索（非 wbi 接口，curl 子进程稳定）
- 番剧双通道：media_bangumi 封面校验 + video 正片搜索（可站内播放）
- 全部 ≥ MIN_DURATION 秒，剔除“几秒介绍”类短视频
- 输出 public/data.js（window.SITE_DATA），仅外链引用，无任何外部跳转
"""
import gzip
import json
import pathlib
import re
import subprocess
import time
import urllib.parse
import urllib.request

try:
    import brotli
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

KEEP = 4000
POPULAR_PAGES = 8
RETRY = 3
# 正片标准：剔除所有 <10 分钟的短视频（用户反馈“只有几分钟，不对”）
MIN_DURATION = 600
SPECIAL_TNAMES = {"动漫番剧", "知识公开课"}
PER_REGION_LIMIT = 60
SEARCH_GAP = 2.2
BANGUMI_PER_KW = 10
UPL_PAGES = 2

# 分组配额（解决“知识公开课 69% / 纪录片 0”失衡）：按前端频道分组预留名额
GROUP_TARGETS = {
    "知识公开课": 950,
    "动漫番剧": 720,
    "知识·科普": 420,
    "生活·美食": 340,
    "纪录片": 320,
    "影视·剧集": 270,
    "音乐·舞蹈": 250,
    "游戏·电竞": 240,
    "动画·MAD": 210,
    "娱乐·时尚": 180,
    "数码·汽车": 170,
}

# B站子分区 → 站内统一分区名（前端 chips/tabs 只展示统一名，避免 44 个空壳分区）
CANON_MAP = [
    (r"纪录|探索|自然|地理|军事|古生物|考古|太空|航天", "纪录片"),
    (r"公开课|慕课|讲座|课堂|校园学习", "知识公开课"),
    (r"番剧|国创|国产原创|特摄|剧场版", "动漫番剧"),
    (r"MAD|AMV|MMD|手书|同人·|动画|动漫|二次元|卡通", "动画"),
    (r"舞蹈|宅舞|街舞|国风舞蹈", "舞蹈"),
    (r"音乐|演奏|演唱|VOCALOID|乐评|编曲|歌曲|MV", "音乐"),
    (r"电视剧|网剧|短剧", "电视剧"),
    (r"电影", "电影"),
    (r"影视|小剧场|预告|短片|解说|剪辑", "影视"),
    (r"游戏|电竞|网游|桌游棋牌", "游戏"),
    (r"美食|烹饪|料理|田园|餐|烘焙", "美食"),
    (r"动物|喵星人|汪星人|小宠|野生动物", "动物圈"),
    (r"亲子|三农|手工|出行|日常|家居|兴趣|宠物", "生活"),
    (r"时尚|美妆|穿搭|仿妆|颜值", "时尚"),
    (r"娱乐|明星|综艺|八卦|粉丝", "娱乐"),
    (r"鬼畜|搞笑", "鬼畜"),
    (r"健身|运动|体育|篮球|足球|竞技", "运动"),
    (r"数码|手机|电脑|硬件|软件应用|极客|科工机械|计算机技术", "数码"),
    (r"汽车|房车|摩托车|购车|新能源|改装玩车", "汽车"),
    (r"科技|科学|科普|技术|人工智能|工程|工业", "科技"),
    (r"知识|校园学习|人文历史|人文社科|社科|法律|心理|财经|商业|设计·创意|语言|考试|教育|学科", "知识"),
]


def canon(raw, fallback=""):
    raw = (raw or "").strip()
    if raw in SPECIAL_TNAMES:
        return raw
    for pat, name in CANON_MAP:
        if re.search(pat, raw):
            return name
    return (fallback or raw or "综合").strip()


# 与前端 groupOf() 保持一致的分组映射
FRONT_GROUPS = {
    "动漫番剧": {"动漫番剧"},
    "知识公开课": {"知识公开课"},
    "纪录片": {"纪录片"},
    "知识·科普": {"知识", "科技"},
    "动画·MAD": {"动画"},
    "音乐·舞蹈": {"音乐", "舞蹈"},
    "影视·剧集": {"电影", "电视剧", "影视"},
    "游戏·电竞": {"游戏"},
    "生活·美食": {"生活", "美食", "亲子", "动物圈"},
    "娱乐·时尚": {"娱乐", "时尚", "鬼畜"},
    "数码·汽车": {"数码", "汽车"},
    "运动·体育": {"运动"},
}


def group_of(tname):
    t = (tname or "").strip()
    for g in ("动漫番剧", "知识公开课", "纪录片", "知识·科普", "动画·MAD",
              "音乐·舞蹈", "影视·剧集", "游戏·电竞", "生活·美食",
              "娱乐·时尚", "数码·汽车", "运动·体育"):
        if t in FRONT_GROUPS[g]:
            return g
    if re.search(r"番剧|动漫|动画", t):
        return "动漫番剧"
    if re.search(r"公开课|课程|讲座|慕课", t):
        return "知识公开课"
    if re.search(r"纪录", t):
        return "纪录片"
    if re.search(r"舞|音乐|演奏|MV|翻唱|音频", t):
        return "音乐·舞蹈"
    if re.search(r"电影|电视剧|影视|短剧|戏剧", t):
        return "影视·剧集"
    if re.search(r"游戏|电竞", t):
        return "游戏·电竞"
    if re.search(r"美食|生活|亲子|动物|宠物|家居", t):
        return "生活·美食"
    if re.search(r"时尚|美妆|娱乐|鬼畜|搞笑|明星", t):
        return "娱乐·时尚"
    if re.search(r"科技|数码|汽车|手机|电脑", t):
        return "数码·汽车"
    return "知识·科普"

# 指定 UP 主（名字, mid, 默认分区）：搜索按作者精确过滤 + 合集接口直取投稿
UPLS = [
    ("樱花动漫4K", "3546557685172790", "动漫番剧"),
    ("言叶品番", "479188314", "动漫番剧"),
    ("咸鱼补番", "249895268", "动漫番剧"),
    ("哔哩大学-顶尖学府", "3537104546040088", "知识公开课"),
    ("世界课程精选站", "3546923621419032", "知识公开课"),
    ("常春藤名校课", "3706948794977252", "知识公开课"),
    # ---- 优质UP主（mid=auto：按用户名精确解析，防错采） ----
    ("罗翔说刑法", "auto", "知识·科普"),
    ("李永乐老师", "auto", "知识·科普"),
    ("3Blue1Brown", "auto", "知识·科普"),
    ("芳斯塔芙", "auto", "知识·科普"),
    ("小约翰可汗", "auto", "知识·科普"),
    ("安森垚", "auto", "知识·科普"),
    ("小Lin说", "auto", "知识·科普"),
    ("毕导", "auto", "知识·科普"),
    ("影视飓风", "auto", "数码·汽车"),
    ("极客湾Geekerwan", "auto", "数码·汽车"),
    ("老师好我叫何同学", "auto", "数码·汽车"),
    ("木鱼水心", "auto", "影视·剧集"),
    ("绵羊料理", "auto", "生活·美食"),
    ("盗月社食遇记", "auto", "生活·美食"),
    ("才疏学浅的才浅", "auto", "生活·美食"),
    ("雁鸿Aimee", "auto", "生活·美食"),
    ("泛式", "auto", "动画·MAD"),
    ("老番茄", "auto", "游戏·电竞"),
]

def resolve_mid(name):
    """按用户名精确匹配解析 mid（避免硬编码错误 mid 污染数据）"""
    url = "https://api.bilibili.com/x/web-interface/search/type?" + \
          urllib.parse.urlencode({"search_type": "bili_user", "keyword": name})
    d = get_retry(url, tries=2, require_result=True, use_curl=True)
    for u in ((d or {}).get("data") or {}).get("result") or []:
        if (u.get("uname") or "").strip() == name:
            return str(u.get("mid") or "")
    return ""

# 已实测可用 rid（rid 13/167/176/138 返回 -400；211=美食、223=汽车，此前标反）
# 值 = 强制归一的分区名，作为该榜单条目的兜底 tname
REGIONS = {
    1: "动画", 3: "音乐", 4: "游戏", 5: "娱乐", 23: "电影", 36: "知识",
    129: "舞蹈", 155: "时尚", 160: "生活", 168: "动漫番剧", 177: "纪录片",
    181: "影视", 188: "数码", 211: "美食", 217: "动物圈", 223: "汽车",
    234: "运动",
}

# 补齐非知识分组的搜索关键词：(关键词, 兜底分区)
EXTRA_KEYWORDS = [
    # 纪录片
    ("纪录片", "纪录片"), ("自然纪录片", "纪录片"), ("人文纪录片", "纪录片"),
    ("历史纪录片", "纪录片"), ("美食纪录片", "纪录片"), ("动物纪录片", "纪录片"),
    ("BBC 纪录片", "纪录片"), ("国家地理", "纪录片"), ("探索频道", "纪录片"),
    ("海洋 纪录片", "纪录片"), ("考古 纪录片", "纪录片"), ("战争 纪录片", "纪录片"),
    ("军事 纪录片", "纪录片"), ("刑侦 纪录片", "纪录片"), ("宇宙 纪录片", "纪录片"),
    ("太空 探索", "纪录片"), ("野生动物 世界", "纪录片"), ("恐龙 纪录片", "纪录片"),
    ("文明 纪录片", "纪录片"), ("丝绸之路", "纪录片"), ("非洲 草原", "纪录片"),
    ("亚马逊 雨林", "纪录片"), ("深海", "纪录片"), ("冰川", "纪录片"),
    ("火山", "纪录片"),
    # 游戏·电竞
    ("游戏实况", "游戏"), ("单机游戏 通关", "游戏"), ("游戏 剧情 解说", "游戏"),
    ("电竞比赛", "游戏"), ("英雄联盟 赛事", "游戏"), ("黑神话悟空", "游戏"),
    ("游戏 混剪", "游戏"), ("主机游戏", "游戏"), ("独立游戏", "游戏"),
    ("游戏速通", "游戏"), ("游戏史", "游戏"), ("游戏攻略", "游戏"),
    # 音乐·舞蹈
    ("演唱会 现场", "音乐"), ("音乐会", "音乐"), ("钢琴 演奏", "音乐"),
    ("吉他 演奏", "音乐"), ("古典音乐", "音乐"), ("交响乐", "音乐"),
    ("民乐", "音乐"), ("原创音乐", "音乐"), ("音乐 混剪", "音乐"),
    ("编曲 教程", "音乐"), ("唱歌 教学", "音乐"), ("舞蹈 教程", "舞蹈"),
    # 影视·剧集
    ("电影 解说", "影视"), ("电影 混剪", "影视"), ("电视剧 解说", "电视剧"),
    ("影视杂谈", "影视"), ("经典电影", "电影"), ("国产剧", "电视剧"),
    ("电影推荐", "影视"), ("短片", "影视"), ("拉片", "影视"),
    ("表演 教学", "影视"),
    # 生活·美食
    ("收纳整理", "生活"), ("家居 改造", "生活"), ("宠物 训练", "生活"),
    ("旅行 vlog", "生活"), ("露营", "生活"), ("手工 制作", "生活"),
    ("健身 教程", "运动"), ("瑜伽 教学", "运动"), ("跑步", "运动"),
    ("家常菜", "美食"), ("烘焙 教程", "美食"), ("咖啡 制作", "美食"),
    # 娱乐·时尚
    ("穿搭", "时尚"), ("美妆 教程", "时尚"), ("综艺 剪辑", "娱乐"),
    ("搞笑 合集", "鬼畜"), ("时尚 秀场", "时尚"), ("明星 混剪", "娱乐"),
    # 数码·汽车
    ("数码 评测", "数码"), ("手机 评测", "数码"), ("电脑 装机", "数码"),
    ("科技 科普", "科技"), ("汽车 评测", "汽车"), ("新能源车", "汽车"),
    ("自驾游", "汽车"), ("摩托车", "汽车"),
    # 动画·MAD
    ("MAD", "动画"), ("AMV", "动画"), ("MMD", "动画"), ("动画 混剪", "动画"),
    ("国创 动画", "动漫番剧"), ("手书", "动画"), ("新番 导视", "动画"),
    ("动画 解说", "动画"),
]

# 公开课 / 知识向搜索关键词（学科·编程·考证·语言·艺术·生活·科普）
SEARCH_KEYWORDS = [
    # 综合与基础学科
    "公开课", "大学公开课", "名师讲座", "高等数学", "线性代数", "概率论",
    "离散数学", "大学物理", "普通物理", "化学", "有机化学", "生物",
    "细胞生物学", "分子生物学", "遗传学", "生理学", "解剖学", "病理学",
    "药理学", "中医学", "针灸", "天文学", "地理", "气象学", "考古",
    "博物馆", "故宫", "哲学", "心理学", "心理学导论", "社会学", "文学",
    "诗词", "成语", "书法", "国画", "围棋", "象棋", "历史", "世界史",
    "中国史",
    # 计算机 / 编程
    "编程", "编程入门", "Python教程", "Java教程", "C语言", "前端开发",
    "Vue教程", "React教程", "数据结构", "算法", "操作系统",
    "计算机组成原理", "数据库", "SQL", "Linux", "Git", "Docker",
    "网络安全", "机器学习", "深度学习", "人工智能", "AI大模型",
    "自然语言处理", "计算机视觉", "Unity游戏开发", "Blender教程",
    "PR剪辑", "AE特效", "PS教程", "CAD教程", "影视后期", "摄影",
    "无人机", "航拍",
    # 考研 / 考证 / 财经
    "考研", "考研数学", "考研政治", "考研英语", "法考", "罗翔说刑法",
    "注册会计师", "会计", "经济学", "金融学", "公务员", "申论", "行测",
    "教师资格证", "执业医师", "护士资格", "一级建造师", "消防工程师",
    "心理咨询师",
    # 语言
    "英语学习", "英语四级", "英语六级", "雅思", "托福", "英语口语",
    "英语听力", "日语", "日语N1", "韩语", "法语", "德语", "西班牙语",
    "俄语", "阿拉伯语",
    # 艺术
    "素描", "油画", "水彩", "插画", "钢琴", "吉他", "古筝", "二胡",
    "声乐", "播音主持", "配音", "京剧", "相声", "街舞教学",
    # 生活
    "健身", "瑜伽", "游泳", "羽毛球", "太极", "滑雪", "烹饪",
    "美食教程", "做菜", "烘焙", "咖啡", "茶艺", "收纳整理", "育儿",
    "早教", "园艺", "宠物训练", "钓鱼", "徒步", "露营", "旅行",
    # 科普 / 医学
    "科普", "李永乐", "宇宙", "量子力学", "相对论", "进化论",
    "恐龙", "海洋", "动物世界", "植物百科", "航天", "火箭", "探月",
    "芯片", "机器人", "3D打印", "区块链", "金融科普", "经济学原理",
    "医学", "临床医学", "儿科", "妇产科", "眼科", "口腔", "护理",
    "药学", "营养学",
    # 名校公开课（指定 UP 主内容补充）
    "哈佛公开课", "耶鲁公开课", "斯坦福公开课", "MIT公开课", "名校公开课",
    "常春藤", "世界名校课程",
]

# 番剧 / 动画名单（日番 + 国漫 + 剧场版）
BANGUMI_KWS = [
    "间谍过家家", "葬送的芙莉莲", "鬼灭之刃", "孤独摇滚", "咒术回战",
    "我的青春恋爱物语", "紫罗兰永恒花园", "进击的巨人", "四月是你的谎言",
    "轻音少女", "辉夜大小姐", "命运石之门", "排球少年", "我推的孩子",
    "蓝锁", "电锯人", "无职转生", "关于我转生变成史莱姆",
    "从零开始的异世界生活", "刀剑神域", "一拳超人", "齐木楠雄的灾难",
    "日常", "黑子的篮球", "灌篮高手", "龙珠", "火影忍者", "海贼王",
    "死神", "银魂", "犬夜叉", "魔卡少女樱", "美少女战士", "名侦探柯南",
    "蜡笔小新", "哆啦A梦", "宝可梦", "数码宝贝", "奥特曼", "假面骑士",
    "机动战士高达", "新世纪福音战士", "天元突破", "斩服少女",
    "少女终末旅行", "虫师", "夏目友人帐", "萤火之森", "千与千寻",
    "龙猫", "哈尔的移动城堡", "天空之城", "幽灵公主", "侧耳倾听",
    "借东西的小人", "钢之炼金术师", "全职猎人", "Fate", "魔法少女小圆",
    "冰菓", "银之匙", "深夜食堂", "摇曳露营", "吹响吧上低音号",
    "实力至上主义的教室", "五等分的花嫁", "堀与宫村", "魔法禁书目录",
    "超电磁炮", "文豪野犬", "约定的梦幻岛", "地狱乐", "怪兽8号",
    "药屋少女的呢喃", "中二病也要谈恋爱", "龙与虎", "凉宫春日", "幸运星",
    "罗小黑战记", "时光代理人", "灵笼", "凡人修仙传", "斗罗大陆",
    "完美世界", "仙逆", "遮天", "斗破苍穹", "画江湖之不良人",
    "秦时明月", "一人之下", "雾山五行", "大理寺日志", "伍六七",
    "中国奇谭", "天官赐福", "魔道祖师",
]


def _maybe_decompress(raw, enc):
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
    if raw[:2] == b"\x1f\x8b":
        try:
            return gzip.decompress(raw)
        except Exception:
            return raw
    return raw


def get(url, timeout=20):
    h = dict(HDR)
    h["Accept"] = "application/json, text/plain, */*"
    h["Accept-Language"] = "zh-CN,zh;q=0.9"
    h["Accept-Encoding"] = "gzip, deflate, br"
    req = urllib.request.Request(url, headers=h)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = _maybe_decompress(r.read(), r.headers.get("Content-Encoding"))
        return json.loads(raw.decode("utf-8"))


def curl_get(url, timeout=20):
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
        except Exception:
            time.sleep(0.6)
    return None


def _dur_sec(v):
    if isinstance(v, str) and ":" in v:
        sec = 0
        for p in [int(x) for x in v.split(":")]:
            sec = sec * 60 + p
        return sec
    if isinstance(v, (int, float)):
        return int(v // 1000) if v > 1000000 else int(v)
    return 0


def norm(it, source, tname_fallback="", force=None):
    bvid = it.get("bvid")
    title = re.sub(r"<[^>]+>", "", (it.get("title") or "")).strip()
    pic = (it.get("pic") or "").strip()
    if not bvid or not title or not pic:
        return None
    stat = it.get("stat") or {}
    owner = it.get("owner") or {}
    if isinstance(owner, str):
        owner = {"name": owner}
    if not owner.get("name"):
        owner = {"name": it.get("author") or ""}
    raw = (it.get("tname") or it.get("typename") or it.get("cate_name") or "").strip()
    tname = canon(force or raw, tname_fallback)
    pic = pic.replace("http://", "https://")
    if pic.startswith("//"):
        pic = "https:" + pic
    return {
        "bvid": bvid,
        "title": re.sub(r"\s+", " ", re.sub(r"&lt;|&gt;|&amp;|&quot;|&#39;", " ", title)).strip(),
        "pic": pic,
        "owner": (owner.get("name") or "").strip(),
        "tname": tname,
        "view": stat.get("view") or it.get("play") or 0,
        "like": stat.get("like") or it.get("like") or 0,
        "danmaku": stat.get("danmaku") or it.get("danmaku") or it.get("video_review") or 0,
        "duration": _dur_sec(it.get("duration", 0)),
        "pubdate": it.get("pubdate") or it.get("ctime") or 0,
        "desc": re.sub(r"\s+", " ", (it.get("desc") or it.get("description") or "")).strip()[:220],
        "src": source,
    }


def add(pool, seen, items, source, fb="", force=None):
    n = 0
    for it in items:
        v = norm(it, source, fb, force)
        if v and v["bvid"] not in seen:
            seen.add(v["bvid"])
            pool.append(v)
            n += 1
    return n


def plain_search_url(st, kw, page=1):
    p = {"search_type": st, "keyword": kw, "page": page}
    if st == "video":
        p["page_size"] = 20
    return "https://api.bilibili.com/x/web-interface/search/type?" + urllib.parse.urlencode(p)


def fetch_searches(pool, seen):
    n = 0
    kws = [(kw, "知识公开课") for kw in SEARCH_KEYWORDS] + EXTRA_KEYWORDS
    for i, (kw, fb) in enumerate(kws):
        d = get_retry(plain_search_url("video", kw), tries=2,
                      require_result=True, use_curl=True)
        res = ((d or {}).get("data") or {}).get("result") or []
        n += add(pool, seen, res, "搜索·" + kw, fb)
        if i % 10 == 9:
            print(f"[search] {i + 1}/{len(kws)} 累计 +{n}", flush=True)
        if i < len(kws) - 1:
            time.sleep(SEARCH_GAP)
    print(f"[fetch] 关键词搜索 +{n}")
    return n


def fetch_bangumi(pool, seen):
    n = 0
    for i, kw in enumerate(BANGUMI_KWS):
        cover = ""
        d = get_retry(plain_search_url("media_bangumi", kw), tries=2,
                      require_result=True, use_curl=True)
        bres = ((d or {}).get("data") or {}).get("result") or []
        if bres:
            cover = (bres[0].get("cover") or "").replace("http://", "https://")
            if cover.startswith("//"):
                cover = "https:" + cover
        d = get_retry(plain_search_url("video", kw), tries=2,
                      require_result=True, use_curl=True)
        vres = ((d or {}).get("data") or {}).get("result") or []
        picked = 0
        for r in vres:
            if picked >= BANGUMI_PER_KW:
                break
            dur = _dur_sec(r.get("duration", 0))
            title = re.sub(r"<[^>]+>", "", r.get("title", "")).strip()
            has_ep = bool(re.search(r"第\s*\d+\s*[话集]", title))
            if dur >= 480 and (has_ep or kw in title):
                v = norm({
                    "bvid": r.get("bvid"),
                    "title": title,
                    "pic": r.get("pic") or cover,
                    "owner": {"name": "番剧·" + kw},
                    "tname": "动漫番剧",
                    "stat": {"view": r.get("play", 0), "like": r.get("like", 0),
                             "danmaku": r.get("danmaku", 0)},
                    "duration": dur,
                    "pubdate": r.get("pubdate", 0),
                    "desc": f"{kw} · 番剧精选，站内播放",
                }, "番剧·" + kw, "动漫番剧")
                if v and v["bvid"] not in seen:
                    seen.add(v["bvid"])
                    pool.append(v)
                    n += 1
                    picked += 1
        if i % 10 == 9:
            print(f"[bangumi] {i + 1}/{len(BANGUMI_KWS)} 累计 +{n}", flush=True)
        if i < len(BANGUMI_KWS) - 1:
            time.sleep(SEARCH_GAP)
    print(f"[fetch] 番剧接入 +{n}")
    return n


def fetch_ups(pool, seen):
    n = 0
    for i, (name, mid, fb) in enumerate(UPLS):
        got = 0
        # 通道一：视频搜索按作者精确过滤
        for pg in range(1, UPL_PAGES + 1):
            d = get_retry(plain_search_url("video", name, pg), tries=2,
                          require_result=True, use_curl=True)
            res = ((d or {}).get("data") or {}).get("result") or []
            mine = [r for r in res if (r.get("author") or "").strip() == name]
            got += add(pool, seen, mine, "UP主·" + name, fb)
            if pg < UPL_PAGES:
                time.sleep(SEARCH_GAP)
        # mid=auto：按精确用户名解析真实 mid，失败则跳过通道二
        if mid == "auto":
            mid = resolve_mid(name)
            time.sleep(SEARCH_GAP)
        if not mid:
            print(f"[up] {name} +{got} (无mid，仅搜索通道)", flush=True)
            n += got
            continue
        # 通道二：合集/系列接口直取投稿（免 wbi）
        for pg in range(1, UPL_PAGES + 1):
            d = get_retry("https://api.bilibili.com/x/polymer/web-space/"
                          f"seasons_series_list?mid={mid}&page_num={pg}&page_size=20",
                          tries=2, require_result=True)
            il = ((d or {}).get("data") or {}).get("items_lists") or {}
            groups = (il.get("seasons_list") or []) + (il.get("series_list") or [])
            if not groups:
                break
            for g in groups:
                for a in (g.get("archives") or []):
                    a = dict(a)
                    a["owner"] = {"name": name}
                    v = norm(a, "UP主·" + name, fb)
                    if v and v["bvid"] not in seen:
                        seen.add(v["bvid"])
                        pool.append(v)
                        got += 1
            time.sleep(1.2)
        n += got
        print(f"[up] {name} +{got}", flush=True)
        if i < len(UPLS) - 1:
            time.sleep(SEARCH_GAP)
    print(f"[fetch] UP主接入 +{n}")
    return n


def main():
    pool, seen = [], set()
    t0 = time.time()

    d = get_retry("https://api.bilibili.com/x/web-interface/ranking/v2?rid=0&type=all")
    if d and d.get("code") == 0:
        n = add(pool, seen, (d.get("data") or {}).get("list") or [], "排行榜")
        print(f"[fetch] 综合排行榜 +{n}")

    for pg in range(1, POPULAR_PAGES + 1):
        d = get_retry(f"https://api.bilibili.com/x/web-interface/popular?page={pg}")
        if d and d.get("code") == 0:
            n = add(pool, seen, (d.get("data") or {}).get("list") or [], f"热门{pg}")
            print(f"[fetch] 热门 第{pg}页 +{n}")
        time.sleep(0.6)

    for rid, name in REGIONS.items():
        d = get_retry(f"https://api.bilibili.com/x/web-interface/ranking/v2?rid={rid}&type=all")
        if d and d.get("code") == 0:
            lst = (d.get("data") or {}).get("list") or []
            n = add(pool, seen, lst[:PER_REGION_LIMIT], f"{name}榜", force=name)
            print(f"[fetch] {name}榜 +{n}")
        time.sleep(0.4)

    fetch_searches(pool, seen)
    fetch_bangumi(pool, seen)
    fetch_ups(pool, seen)

    vids = []
    for v in pool:
        if v["duration"] >= MIN_DURATION and v["pic"].startswith("https://"):
            vids.append(v)

    # 去重标题（不同 bvid 的重复标题组保留播放量最高的一条）
    by_title = {}
    for v in sorted(vids, key=lambda x: -x["view"]):
        by_title.setdefault(v["title"], v)
    vids = list(by_title.values())

    # 按前端分组配额均衡：先满足各分组目标，再按播放量补齐至 KEEP
    groups = {}
    for v in vids:
        groups.setdefault(group_of(v["tname"]), []).append(v)
    for g in groups:
        groups[g].sort(key=lambda x: -x["view"])

    final, used = [], set()
    for g, target in GROUP_TARGETS.items():
        for v in groups.get(g, [])[:target]:
            final.append(v)
            used.add(v["bvid"])
    rest = [v for v in sorted(vids, key=lambda x: -x["view"]) if v["bvid"] not in used]
    final.extend(rest[:max(0, KEEP - len(final))])

    # 排序：SPECIAL 置顶 + 播放量降序，并控制总数
    final.sort(key=lambda x: (0 if x["tname"] in SPECIAL_TNAMES else 1, -x["view"]))
    final = final[:KEEP]

    # 转换为前端紧凑格式（b/t/p/o/n/w/l/d/du/pd），并同步生成 desc.js
    compact = [{
        "b": v["bvid"], "t": v["title"], "p": v["pic"], "o": v["owner"],
        "n": v["tname"], "w": v["view"], "l": v["like"], "d": v["danmaku"],
        "du": v["duration"], "pd": v["pubdate"],
    } for v in final]
    desc_map = {v["bvid"]: v["desc"] for v in final if v.get("desc")}

    data = {
        "updated": time.strftime("%Y-%m-%dT%H:%M:%S+08:00"),
        "count": len(compact),
        "videos": compact,
    }
    OUT.write_text("window.SITE_DATA = " +
                   json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";\n",
                   encoding="utf-8")
    DESC_OUT = OUT.parent / "desc.js"
    DESC_OUT.write_text("window.DESC_MAP = " +
                        json.dumps(desc_map, ensure_ascii=False, separators=(",", ":")) + ";\n",
                        encoding="utf-8")
    print(f"[done] desc.js {len(desc_map)} 条")

    from collections import Counter
    c = Counter(group_of(v["tname"]) for v in final)
    print(f"\n[done] 共 {len(final)} 条（原始 {len(pool)}，≥{MIN_DURATION}s 后 {len(vids)}）"
          f" 耗时 {int(time.time() - t0)}s")
    print("[done] 分组分布:", dict(c.most_common(15)))
    print(f"[done] 输出 {OUT} ({OUT.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
