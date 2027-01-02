#!/bin/bash
# 片羽视频 · 每周自动更新：重新抓取 B 站数据并重新部署静态站点
set -u
BASE="/workspace/shortdrama"
LOG="$BASE/fetch.log"
cd "$BASE" || exit 1

echo "[cron] ===== $(date '+%F %T') 开始更新 =====" >> "$LOG"

# 1. 重新抓取（先备份旧数据，异常时回滚）
cp public/data.js "$BASE/data.backup.js" 2>/dev/null
python3 fetch_videos.py >> "$LOG" 2>&1
if [ ! -s public/data.js ]; then
  cp "$BASE/data.backup.js" public/data.js 2>/dev/null
  echo "[cron] data.js 生成失败，已回滚备份，跳过部署" >> "$LOG"
  exit 1
fi

# 1.2 数量保护：抓取异常偏少时回滚备份，不部署
CNT="$(node -e 'const fs=require("fs");const m=fs.readFileSync("public/data.js","utf8").match(/"count":\s*(\d+)/);console.log(m?m[1]:0)')"
if [ "${CNT:-0}" -lt 2000 ]; then
  cp "$BASE/data.backup.js" public/data.js 2>/dev/null
  echo "[cron] 抓取异常：仅 $CNT 条（<2000），已回滚备份，跳过优化与部署" >> "$LOG"
  exit 1
fi

# 1.5 自主优化 + 质量精选：去重 / BVID 校验 / 播放底线5万 / 点赞率0.5% / 描述对齐
node scripts/auto-optimize.js --min-score 30 --min-views-hard 50000 --min-like-ratio 0.005 --keep-min-pct 40 >> "$LOG" 2>&1
if [ $? -ne 0 ]; then
  echo "[cron] 自主优化失败，跳过部署" >> "$LOG"
  exit 1
fi

# 2. 准备临时源目录（拷贝全部 public/ 资源，而非仅部分文件）
SRC="$(mktemp -d "${TMPDIR:-/tmp}/trae-deploy.XXXXXX")"
mkdir -p "$SRC/public"
cp -r public/* "$SRC/public/"
echo '{}' > "$SRC/execution-config.json"

# 3. 定位最新版部署 CLI（插件随版本升级换目录）
CLI="$(ls -d /data/user/plugins/trae-remote-official/deployment/*/skills/deployment/scripts/trae-deploy 2>/dev/null | sort -V | tail -1)"
if [ -z "$CLI" ]; then
  echo "[cron] 未找到部署 CLI，数据已更新但未部署" >> "$LOG"
  exit 1
fi

# 4. 重新部署（CLI 无执行位，统一用 sh 调用）
OUT="$(sh "$CLI" deployments create --site-id 37s86r34m6t1duf6m43 \
  --source-dir "$SRC" --type static-web --app-tags 167,101 \
  --execution-config "$SRC/execution-config.json" 2>/dev/null)"
DEP_ID="$(echo "$OUT" | python3 -c 'import json,sys;print(json.load(sys.stdin).get("data",{}).get("deployment_id",""))' 2>/dev/null)"
if [ -n "$DEP_ID" ]; then
  sh "$CLI" deployments wait --deployment-id "$DEP_ID" >> "$LOG" 2>&1
  echo "[cron] 部署完成 deployment_id=$DEP_ID" >> "$LOG"
else
  echo "[cron] 部署创建失败：$OUT" >> "$LOG"
fi
rm -rf "$SRC"
echo "[cron] ===== $(date '+%F %T') 更新结束 =====" >> "$LOG"
