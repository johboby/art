#!/usr/bin/env bash
# CYCU 视频频道 · 内容定期更新（周更）
# 用法: bash refresh.sh
# 作用: 重新抓取 B站公开 API 最新真实视频 -> 重新生成 data.js -> 提示重新部署
set -e
cd "$(dirname "$0")"

echo "[1/3] 重新抓取真实视频数据（排行榜 + 热门 + 多分区 + 番剧 + 公开课）..."
python3 fetch_videos.py

echo ""
echo "[2/3] 校验生成结果..."
if [ -f public/data.js ]; then
  SIZE=$(wc -c < public/data.js)
  CNT=$(python3 -c "
import json
js=open('public/data.js',encoding='utf-8').read()
d=json.loads(js.split('=',1)[1].rsplit(';',1)[0])
print(d['total'])
" 2>/dev/null || echo "?")
  echo "  data.js 已生成: ${CNT} 条真实视频 (${SIZE} bytes)"
else
  echo "  [错误] data.js 未生成，请检查网络与 B站风控。"
  exit 1
fi

echo ""
echo "[3/3] 更新完成。请执行部署以发布到线上站点："
echo "  bash deploy.sh        # 或按你的部署流程创建新 Deployment"
echo ""
echo "提示: 建议每周手动运行一次本脚本，或用系统 crontab 配置周更。"
echo "示例 crontab（每周一 03:00 更新）:"
echo "  0 3 * * 1 cd $(pwd) && bash refresh.sh >> $(pwd)/refresh.log 2>&1"
