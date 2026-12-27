#!/usr/bin/env python3
"""CYCU 视频频道 · 每周自动更新

职责：
  1. 运行 fetch_videos.py 从 B站公开 API 重新抓取真实高清视频（封面/播放量/时长/UP主）
  2. 抓取失败（<3 条）则中止，不发布坏页面
  3. 更新「本周更新」日期
  4. 打包静态源目录并重新部署到 Trae 站点
"""
import datetime
import pathlib
import shutil
import subprocess
import sys
import tempfile

ROOT = pathlib.Path("/workspace/shortdrama")
PUB = ROOT / "public"
ASSETS = PUB / "assets"
CLI = "/data/user/plugins/trae-remote-official/deployment/0.0.59/skills/deployment/scripts/trae-deploy"
SITE = "37s86r34m6t1duf6m43"
TITLE = "CYCU 视频频道 · 精选高清"
MIN_VIDEOS = 3


def today_shanghai():
    try:
        from zoneinfo import ZoneInfo
        return datetime.datetime.now(ZoneInfo("Asia/Shanghai")).strftime("%Y-%m-%d")
    except Exception:
        return datetime.datetime.now().strftime("%Y-%m-%d")


def fetch():
    print("[fetch] 抓取 B站真实视频数据…")
    r = subprocess.run([sys.executable, str(ROOT / "fetch_videos.py")],
                       capture_output=True, text=True)
    print(r.stdout.strip())
    if r.returncode != 0:
        print(r.stderr.strip())
        print("[error] 数据抓取失败")
        sys.exit(1)
    js = (PUB / "data.js").read_text(encoding="utf-8")
    n = js.count('"bvid"')
    if n < MIN_VIDEOS:
        print(f"[error] 仅 {n} 条视频 (<{MIN_VIDEOS})，中止发布")
        sys.exit(1)
    return n


def update_date():
    today = today_shanghai()
    html = (PUB / "index.html").read_text(encoding="utf-8")
    import re
    html, n = re.subn(
        r'(id="updNote"[^>]*>)[^<]*(</span>)',
        lambda m: m.group(1) + "本周更新 " + today + m.group(2), html)
    (PUB / "index.html").write_text(html, encoding="utf-8")
    print(f"[date] 本周更新 -> {today}" + ("" if n else "  (未命中标记，跳过)"))


def deploy():
    dst = pathlib.Path(tempfile.mkdtemp(prefix="trae-weekly-"))
    pub = dst / "public"
    pub.mkdir(parents=True)
    for f in PUB.rglob("*"):
        if f.is_file():
            rel = f.relative_to(PUB)
            tgt = pub / rel
            tgt.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, tgt)

    cfg = pathlib.Path("/tmp/trae-exec-config.json")
    if not cfg.exists() or cfg.read_text(encoding="utf-8").strip() != "{}":
        cfg.write_text("{}", encoding="utf-8")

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
         "--description", f"每周自动更新 {today_shanghai()} · B站真实数据抓取",
         "--app-tags", "167"],
        capture_output=True, text=True)
    print(out.stdout)
    if out.returncode != 0:
        print(out.stderr)
        print("[error] deployments create 失败")
        sys.exit(1)

    import json
    dep_id = None
    for line in out.stdout.splitlines():
        line = line.strip()
        if line.startswith('{"data"'):
            dep_id = json.loads(line)["data"].get("deployment_id")
            break
    if not dep_id:
        m = __import__("re").search(r'"deployment_id":"(dep_[0-9a-f]+)"', out.stdout)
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
    n = fetch()
    update_date()
    deploy()
    print(f"[note] 本次更新收录 {n} 条真实视频")


if __name__ == "__main__":
    main()
