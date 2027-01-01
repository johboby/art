#!/usr/bin/env node
/**
 * CYCU 视频频道 · 视频质量分析脚本
 *
 * 功能：
 *   1. 读取 data.js 中的视频数据
 *   2. 基于多维指标计算每个视频的质量分 (0-100)
 *   3. 可选：通过 Bilibili API 验证视频是否有效
 *   4. 输出质量报告（JSON / 人类可读）
 *
 * 用法：
 *   node scripts/analyze.js                    # 仅基于现有数据分析
 *   node scripts/analyze.js --check-validity   # 额外验证视频有效性（调用 B 站 API）
 *   node scripts/analyze.js --output report.json
 */

const fs = require("fs");
const path = require("path");
const https = require("https");

// ---------- 配置 ----------
const DATA_DIR = path.join(__dirname, "..", "public");
const DATA_FILE = path.join(DATA_DIR, "data.js");
const DESC_FILE = path.join(DATA_DIR, "desc.js");

// 质量权重配置（可调整）
const WEIGHTS = {
  view: 0.30,        // 播放量
  likeRatio: 0.25,   // 点赞率
  recency: 0.20,     // 新鲜度
  engagement: 0.10,  // 弹幕互动率
  duration: 0.10,    // 时长合理性
  category: 0.05,    // 分类匹配度
};

// 目标分类（教育类优先）
const EDUCATIONAL_CATEGORIES = new Set([
  "知识公开课", "科技", "纪录", "课堂", "学习",
  "讲堂", "大学", "中学", "科普", "技能",
]);

// ---------- 工具函数 ----------

/** 读取 data.js 并解析为 JS 对象 */
function loadData() {
  const raw = fs.readFileSync(DATA_FILE, "utf-8");
  // data.js 格式: window.SITE_DATA = {...};
  const match = raw.match(/window\.SITE_DATA\s*=\s*(\{[\s\S]*?\});?\s*$/);
  if (!match) throw new Error("无法解析 data.js 格式");
  // 使用 eval 安全解析（数据来自本地，受控）
  const data = (function () {
    return eval("(" + match[1] + ")");
  })();
  return data;
}

/** 读取 desc.js 并解析为 Map */
function loadDescriptions() {
  if (!fs.existsSync(DESC_FILE)) return new Map();
  const raw = fs.readFileSync(DESC_FILE, "utf-8");
  const match = raw.match(/window\.DESC_MAP\s*=\s*(\{[\s\S]*?\});?\s*$/);
  if (!match) return new Map();
  const descMap = (function () {
    return eval("(" + match[1] + ")");
  })();
  return new Map(Object.entries(descMap));
}

/** 将秒数转为可读时长 */
function formatDuration(seconds) {
  if (!seconds) return "未知";
  const h = Math.floor(seconds / 3600);
  const m = Math.floor((seconds % 3600) / 60);
  if (h > 0) return `${h}小时${m}分钟`;
  return `${m}分钟`;
}

/** 计算对数归一化值 (0-1) */
function logNorm(value, max) {
  if (!value || value <= 0) return 0;
  return Math.min(1, Math.log(value + 1) / Math.log(max + 1));
}

/** 计算质量分 */
function calcQuality(video) {
  const scores = {};

  // 1. 播放量 (对数归一化, 参考最大 2 亿)
  scores.view = logNorm(video.w || 0, 200_000_000);

  // 2. 点赞率 (likes / views, 优秀 > 5%)
  const likeRatio = (video.w && video.l) ? video.l / video.w : 0;
  scores.likeRatio = Math.min(1, likeRatio / 0.05);

  // 3. 新鲜度 (基于发布日期, 30 天内满分)
  const now = Date.now() / 1000;
  const ageDays = (now - (video.pd || now)) / 86400;
  scores.recency = Math.max(0, 1 - ageDays / 365); // 一年以上递减

  // 4. 弹幕互动率 (danmaku / views, 有弹幕说明互动好)
  const dmRate = (video.w && video.d) ? video.d / video.w : 0;
  scores.engagement = Math.min(1, dmRate / 0.01); // 1% 弹幕率满分

  // 5. 时长合理性 (5-1800秒 为佳, 太短可能水, 太长可能注水)
  const dur = video.du || 0;
  if (dur >= 300 && dur <= 1800) scores.duration = 1;       // 5-30分钟 最佳
  else if (dur >= 120 && dur < 300) scores.duration = 0.8;  // 2-5分钟
  else if (dur > 1800 && dur <= 7200) scores.duration = 0.8; // 30分钟-2小时
  else if (dur >= 60 && dur < 120) scores.duration = 0.6;   // 1-2分钟
  else if (dur > 7200) scores.duration = 0.7;               // 超长课程
  else if (dur > 0) scores.duration = 0.4;                   // 短于1分钟
  else scores.duration = 0.2;                                 // 未知

  // 6. 分类匹配度 (教育类加分)
  scores.category = EDUCATIONAL_CATEGORIES.has(video.n) ? 1.0 : 0.6;

  // 加权总分 (0-100)
  let total = 0;
  for (const [key, weight] of Object.entries(WEIGHTS)) {
    total += scores[key] * weight * 100;
  }
  return {
    score: Math.round(total),
    breakdown: scores,
    likeRatio: likeRatio > 0 ? (likeRatio * 100).toFixed(2) + "%" : "N/A",
    dmRate: dmRate > 0 ? (dmRate * 100).toFixed(2) + "%" : "N/A",
    ageDays: Math.round(ageDays),
    formattedDuration: formatDuration(dur),
  };
}

/** 通过 Bilibili API 验证视频 */
function checkValidity(bvid) {
  return new Promise((resolve) => {
    const url = `https://api.bilibili.com/x/web-interface/view?bvid=${encodeURIComponent(bvid)}`;
    const req = https.get(url, {
      headers: {
        "User-Agent": "Mozilla/5.0 (compatible; CYCU-Analyzer/1.0)",
        "Referer": "https://www.bilibili.com/",
      },
      timeout: 8000,
    }, (res) => {
      let body = "";
      res.on("data", (chunk) => { body += chunk; });
      res.on("end", () => {
        try {
          const json = JSON.parse(body);
          if (json.code === 0 && json.data) {
            resolve({ valid: true, data: json.data });
          } else {
            resolve({ valid: false, error: `API code=${json.code}` });
          }
        } catch (e) {
          resolve({ valid: false, error: "JSON parse error" });
        }
      });
    });
    req.on("error", (e) => resolve({ valid: false, error: e.message }));
    req.on("timeout", () => { req.destroy(); resolve({ valid: false, error: "timeout" }); });
  });
}

/** 延迟函数 */
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// ---------- 主流程 ----------

async function main() {
  const args = process.argv.slice(2);
  const checkValidityFlag = args.includes("--check-validity");
  const outputIdx = args.indexOf("--output");
  const outputFile = outputIdx >= 0 ? args[outputIdx + 1] : null;

  console.log("📋 加载数据...");
  const siteData = loadData();
  const descMap = loadDescriptions();
  const videos = siteData.videos;
  console.log(`   共 ${videos.length} 个视频，${descMap.size} 条描述`);

  // 计算质量分
  console.log("🧮 计算质量分...");
  const results = videos.map((v) => {
    const q = calcQuality(v);
    return {
      bvid: v.b,
      title: v.t,
      owner: v.o,
      category: v.n,
      views: v.w,
      likes: v.l,
      duration: v.du,
      pubdate: v.pd,
      hasDesc: descMap.has(v.b) && descMap.get(v.b).length > 0,
      quality: q,
    };
  });

  // 按质量分排序
  results.sort((a, b) => b.quality.score - a.quality.score);

  // 统计
  const stats = {
    total: results.length,
    avgScore: Math.round(results.reduce((s, r) => s + r.quality.score, 0) / results.length),
    distribution: {
      excellent: results.filter((r) => r.quality.score >= 80).length, // 80+
      good: results.filter((r) => r.quality.score >= 60 && r.quality.score < 80).length,
      fair: results.filter((r) => r.quality.score >= 40 && r.quality.score < 60).length,
      poor: results.filter((r) => r.quality.score < 40).length,
    },
    noDesc: results.filter((r) => !r.hasDesc).length,
    top: results.slice(0, 10),
    bottom: results.slice(-10),
  };

  // 可选：验证视频有效性
  let validityResults = null;
  if (checkValidityFlag) {
    console.log("🔍 验证视频有效性（这可能需要较长时间）...");
    const broken = [];
    // 采样验证：先检查质量分最低的 50 个和随机 50 个
    const sample = [
      ...results.slice(-50).map((r) => r.bvid),
      ...results.sort(() => Math.random() - 0.5).slice(0, 50).map((r) => r.bvid),
    ];
    const uniqueSample = [...new Set(sample)];
    for (let i = 0; i < uniqueSample.length; i++) {
      const bvid = uniqueSample[i];
      const result = await checkValidity(bvid);
      if (!result.valid) {
        broken.push({ bvid, error: result.error });
      }
      process.stdout.write(`\r   进度: ${i + 1}/${uniqueSample.length} (失效: ${broken.length})`);
      await sleep(200); // 限速
    }
    console.log(`\n   发现 ${broken.length} 个失效视频`);
    validityResults = { sampleSize: uniqueSample.length, broken };
  }

  // 构建报告
  const report = {
    generatedAt: new Date().toISOString(),
    stats,
    validityResults,
    allVideos: results,
  };

  // 输出
  if (outputFile) {
    fs.writeFileSync(outputFile, JSON.stringify(report, null, 2), "utf-8");
    console.log(`📄 报告已保存到: ${outputFile}`);
  } else {
    // 人类可读摘要
    console.log("\n" + "=".repeat(60));
    console.log("📊 CYCU 视频频道 · 质量分析报告");
    console.log("=".repeat(60));
    console.log(`\n总视频数:     ${stats.total}`);
    console.log(`平均质量分:   ${stats.avgScore}/100`);
    console.log(`\n质量分布:`);
    console.log(`  🟢 优秀 (80+):  ${stats.distribution.excellent}`);
    console.log(`  🔵 良好 (60-79): ${stats.distribution.good}`);
    console.log(`  🟡 一般 (40-59): ${stats.distribution.fair}`);
    console.log(`  🔴 较差 (<40):   ${stats.distribution.poor}`);
    console.log(`\n无描述视频:     ${stats.noDesc}`);

    console.log(`\n🏆 TOP 10 质量视频:`);
    stats.top.forEach((r, i) => {
      console.log(`  ${i + 1}. [${r.quality.score}] ${r.title.substring(0, 40)}... | 👁 ${r.views} | 👍 ${r.quality.likeRatio}`);
    });

    console.log(`\n⚠️  BOTTOM 10 质量视频 (建议审查):`);
    stats.bottom.forEach((r, i) => {
      console.log(`  ${stats.bottom.length - i}. [${r.quality.score}] ${r.title.substring(0, 40)}... | 👁 ${r.views} | 👍 ${r.quality.likeRatio}`);
    });

    if (validityResults && validityResults.broken.length > 0) {
      console.log(`\n❌ 失效视频 (${validityResults.broken.length}):`);
      validityResults.broken.forEach((b) => {
        console.log(`  - ${b.bvid}: ${b.error}`);
      });
    }

    console.log("\n" + "=".repeat(60));
  }
}

main().catch((err) => {
  console.error("❌ 分析失败:", err.message);
  process.exit(1);
});