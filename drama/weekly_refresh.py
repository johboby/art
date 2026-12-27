#!/usr/bin/env python3
"""CYCU 短剧频道 · 每周自动更新

职责：
  1. 校验 index.html 中 VIDEO_POOL 视频源池的可用性（HEAD / Range GET）
  2. 剔除失效源（池内剩余不足 3 个则中止，不发布坏页面）
  3. 更新「本周更新」日期 -> 页面按 ISO 周数自动轮换片源
  4. 打包静态源目录并重新部署到 Trae 站点
"""
import datetime
import json
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request

PAGE = pathlib.Path("/workspace/drama/index.html")
ASSETS = pathlib.Path("/workspace/drama/assets")
CLI = "/data/user/plugins/trae-remote-official/deployment/0.0.59/skills/deployment/scripts/trae-deploy"
SITE = "37s86r34m6t1duf6m43"
TITLE = "CYCU 短剧频道 · 在线播放"
MIN_POOL = 3
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")


def today_shanghai():
    try:
        from zoneinfo import ZoneInfo
        return datetime.datetime.now(ZoneInfo("Asia/Shanghai")).strftime("%Y-%m-%d")
    except Exception:
        return datetime.datetime.now().strftime("%Y-%m-%d")


def url_ok(url, timeout=12):
    """先 HEAD，部分源禁 HEAD 时退化为 Range GET。"""
    for method, extra in (("HEAD", {}), ("GET", {"Range": "bytes=0-1024"})):
        try:
            req = urllib.request.Request(
                url, method=method, headers={"User-Agent": UA, **extra})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                if 200 <= r.status < 300:
                    return True
        except Exception:
            continue
    return False


def check_pool(html):
    """校验池内每个源；返回 (新 html, 被剔除的 url 列表)。"""
    block = re.search(r"const VIDEO_POOL = \[(.*?)\n\];", html, re.S)
    if not block:
        print("[warn] 未找到 VIDEO_POOL，跳过源校验")
        return html, []

    removed, kept_lines = [], []
    lines = block.group(1).split("\n")
    for line in lines:
        m = re.search(r'url:"([^"]+)"', line)
        if not m:
            kept_lines.append(line)
            continue
        url = m.group(1)
        if url_ok(url):
            kept_lines.append(line)
        else:
            removed.append(url)
            print(f"[remove] 失效源剔除: {url}")

    alive = sum(1 for l in kept_lines if 'url:"' in l)
    if alive < MIN_POOL:
        print(f"[error] 可用源仅 {alive} 个 (<{MIN_POOL})，中止发布")
        sys.exit(1)

    new_block = "const VIDEO_POOL = [" + "\n".join(kept_lines) + "\n];"
    return html[:block.start()] + new_block + html[block.end():], removed


def update_date(html):
    today = today_shanghai()
    html, n = re.subn(
        r'(<span id="weekUpdatedAt" hidden>)[^<]*(</span>)',
        lambda m: m.group(1) + today + m.group(2), html)
    if not n:
        print("[warn] 未找到 weekUpdatedAt 标记")
    return html, today


def deploy(html):
    dst = pathlib.Path(tempfile.mkdtemp(prefix="trae-weekly-"))
    pub = dst / "public"
    pub.mkdir(parents=True)
    (pub / "index.html").write_text(html, encoding="utf-8")
    if ASSETS.is_dir():
        shutil.copytree(ASSETS, pub / "assets", dirs_exist_ok=True)

    cfg = pathlib.Path("/tmp/trae-exec-config.json")
    if not cfg.exists():
        cfg.write_text('{"execution_mode":"async"}', encoding="utf-8")

    n_files = sum(1 for _ in pub.rglob("*") if _.is_file())
    size = sum(f.stat().st_size for f in pub.rglob("*") if f.is_file())
    print(f"[pack] {n_files} files, {size} bytes -> {dst}")
    if n_files > 99 or size > 50 * 1024 * 1024:
        print("[error] 超出部署限制（99 文件 / 50MiB），中止")
        sys.exit(1)

    out = subprocess.run(
        ["sh", CLI, "deployments", "create",
         "--site-id", SITE, "--type", "static-web",
         "--source-dir", str(dst),
         "--execution-config", str(cfg),
         "--title", TITLE,
         "--description", f"每周自动更新 {today_shanghai()} · 视频源轮换",
         "--app-tags", "167"],
        capture_output=True, text=True)
    print(out.stdout)
    if out.returncode != 0:
        print(out.stderr)
        print("[error] deployments create 失败")
        sys.exit(1)

    dep_id = None
    for line in out.stdout.splitlines():
        line = line.strip()
        if line.startswith('{"data"'):
            dep_id = json.loads(line)["data"]["deployment_id"]
            break
    if not dep_id:
        m = re.search(r'"deployment_id":"(dep_[0-9a-f]+)"', out.stdout)
        dep_id = m.group(1) if m else None
    if not dep_id:
        print("[error] 无法解析 deployment_id")
        sys.exit(1)

    wait = subprocess.run(
        ["sh", CLI, "deployments", "wait", "--deployment-id", dep_id],
        capture_output=True, text=True, timeout=300)
    ok = "terminal success" in wait.stdout
    print(f"[deploy] {dep_id} -> {'SUCCESS' if ok else 'FAILED'}")
    if not ok:
        print(wait.stdout[-2000:])
        sys.exit(1)
    print(f"[done] https://{SITE}.traesite.cn  (更新于 {today_shanghai()})")


def main():
    html = PAGE.read_text(encoding="utf-8")
    html, removed = check_pool(html)
    html, today = update_date(html)
    PAGE.write_text(html, encoding="utf-8")
    print(f"[date] 本周更新 -> {today}")
    deploy(html)
    if removed:
        print(f"[note] 本次剔除失效源 {len(removed)} 个")


if __name__ == "__main__":
    main()
