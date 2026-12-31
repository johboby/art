#!/bin/bash
# CYCU 视频频道 · 每周自动更新：重新抓取 B 站数据并重新部署静态站点
set -u
BASE="/workspace/shortdrama"
LOG="$BASE/fetch.log"
cd "$BASE" || exit 1

echo "[cron] ===== $(date '+%F %T') 开始更新 =====" >> "$LOG"

# 1. 重新抓取
python3 fetch_videos.py >> "$LOG" 2>&1
if [ ! -s public/data.js ]; then
  echo "[cron] data.js 生成失败，跳过部署" >> "$LOG"
  exit 1
fi

# 2. 准备临时源目录
SRC="$(mktemp -d "${TMPDIR:-/tmp}/trae-deploy.XXXXXX")"
mkdir -p "$SRC/public"
cp public/index.html public/watch.html public/channel.html public/data.js "$SRC/public/"

# 3. 定位最新版部署 CLI（插件随版本升级换目录）
CLI="$(ls -d /data/user/plugins/trae-remote-official/deployment/*/skills/deployment/scripts/trae-deploy 2>/dev/null | sort -V | tail -1)"
if [ -z "$CLI" ]; then
  echo "[cron] 未找到部署 CLI，数据已更新但未部署" >> "$LOG"
  exit 1
fi

# 4. 重新部署
OUT="$("$CLI" deployments create --site-id 37s86r34m6t1duf6m43 \
  --source-dir "$SRC" --type static-web --app-tags 167,101 2>/dev/null)"
DEP_ID="$(echo "$OUT" | python3 -c 'import json,sys;print(json.load(sys.stdin).get("data",{}).get("deployment_id",""))' 2>/dev/null)"
if [ -n "$DEP_ID" ]; then
  "$CLI" deployments wait --deployment-id "$DEP_ID" >> "$LOG" 2>&1
  echo "[cron] 部署完成 deployment_id=$DEP_ID" >> "$LOG"
else
  echo "[cron] 部署创建失败：$OUT" >> "$LOG"
fi
rm -rf "$SRC"
echo "[cron] ===== $(date '+%F %T') 更新结束 =====" >> "$LOG"
