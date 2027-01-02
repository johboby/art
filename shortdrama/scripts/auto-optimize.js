#!/usr/bin/env node
/**
 * 片羽视频 · 自主优化脚本
 *
 * 一条命令完成数据质量自主优化：
 *   1. 去重 — 移除重复 BVID
 *   2. 清理低质视频 — 移除质量分 < 阈值 且 播放量极低的视频
 *   3. 校验 BVID 格式 — 移除无法识别的 BVID
 *   4. 数据完整性 — 校验 desc.js 与 data.js 对齐
 *   5. 重新生成 data.js 和 desc.js
 *   6. 输出优化报告
 *
 * 用法：
 *   node scripts/auto-optimize.js                   # 默认阈值 30
 *   node scripts/auto-optimize.js --min-score 35    # 自定义阈值
 *   node scripts/auto-optimize.js --dry-run         # 仅预览不写入
 */

const fs = require("fs");
const path = require("path");

// ---------- 配置 ----------
const DATA_DIR = path.join(__dirname, "..", "public");
const DATA_FILE = path.join(DATA_DIR, "data.js");
const DESC_FILE = path.join(DATA_DIR, "desc.js");

// 解析命令行参数
function parseArgs(args) {
  const opts = { minScore: 30, minViews: 50, minViewsHard: 0, minLikeRatio: 0, keepMinPct: 50, dryRun: false };
  for (let i = 0; i < args.length; i++) {
    const a = args[i];
    if (a === "--min-score") opts.minScore = parseInt(args[++i], 10) || 30;
    else if (a === "--min-views") opts.minViews = parseInt(args[++i], 10) || 50;
    else if (a === "--min-views-hard") opts.minViewsHard = parseInt(args[++i], 10) || 0;
    else if (a === "--min-like-ratio") opts.minLikeRatio = parseFloat(args[++i]) || 0;
    else if (a === "--keep-min-pct") opts.keepMinPct = parseInt(args[++i], 10) || 50;
    else if (a === "--dry-run") opts.dryRun = true;
  }
  return opts;
}

// ---------- 数据读写 ----------
function loadData() {
  const raw = fs.readFileSync(DATA_FILE, "utf-8");
  const m = raw.match(/window\.SITE_DATA\s*=\s*(\{[\s\S]*?\});?\s*$/);
  if (!m) throw new Error("无法解析 data.js");
  return (function () { return eval("(" + m[1] + ")"); })();
}

function loadDescs() {
  if (!fs.existsSync(DESC_FILE)) return {};
  const raw = fs.readFileSync(DESC_FILE, "utf-8");
  const m = raw.match(/window\.DESC_MAP\s*=\s*(\{[\s\S]*?\});?\s*$/);
  if (!m) return {};
  return (function () { return eval("(" + m[1] + ")"); })();
}

function saveData(data) {
  fs.writeFileSync(DATA_FILE, "window.SITE_DATA = " + JSON.stringify(data, null, 2) + ";\n", "utf-8");
}

function saveDesc(descs) {
  fs.writeFileSync(DESC_FILE, "window.DESC_MAP = " + JSON.stringify(descs, null, 2) + ";\n", "utf-8");
}

// ---------- 质量分（与 analyze.js 保持一致） ----------
const WEIGHTS = { view: 0.30, likeRatio: 0.25, recency: 0.20, engagement: 0.10, duration: 0.10, category: 0.05 };
const EDUC_CATS = new Set(["知识公开课", "科技", "纪录", "课堂", "学习", "讲堂", "大学", "中学", "科普", "技能"]);

function logNorm(v, max) {
  if (!v || v <= 0) return 0;
  return Math.min(1, Math.log(v + 1) / Math.log(max + 1));
}

function quality(v) {
  const s = {};
  s.view = logNorm(v.w || 0, 200000000);
  const lr = (v.w && v.l) ? v.l / v.w : 0;
  s.likeRatio = Math.min(1, lr / 0.05);
  const now = Date.now() / 1000;
  const age = (now - (v.pd || now)) / 86400;
  s.recency = Math.max(0, 1 - age / 365);
  const dm = (v.w && v.d) ? v.d / v.w : 0;
  s.engagement = Math.min(1, dm / 0.01);
  const dur = v.du || 0;
  if (dur >= 300 && dur <= 1800) s.duration = 1;
  else if ((dur >= 120 && dur < 300) || (dur > 1800 && dur <= 7200)) s.duration = 0.8;
  else if (dur >= 60 && dur < 120) s.duration = 0.6;
  else if (dur > 7200) s.duration = 0.7;
  else if (dur > 0) s.duration = 0.4;
  else s.duration = 0.2;
  s.category = EDUC_CATS.has(v.n) ? 1.0 : 0.6;
  let total = 0;
  for (const [k, w] of Object.entries(WEIGHTS)) total += s[k] * w * 100;
  return Math.round(total);
}

// BVID 校验
const BV_RE = /^BV1[0-9A-Za-z]{9}$/;

// ---------- 主流程 ----------
function main() {
  const opts = parseArgs(process.argv.slice(2));
  console.log("🪶 片羽视频 · 自主优化");
  console.log(`   阈值: 质量分 ≥ ${opts.minScore}, 播放量 ≥ ${opts.minViews}, dry-run: ${opts.dryRun}`);
  console.log("");

  const data = loadData();
  let desc = loadDescs();
  const before = data.videos.length;

  // 0. 格式健全性检查：字段名错误（如抓取脚本改版）会导致 v.b 全为 undefined，
  //    进而去重误删全部数据。缺 b 字段超过 5% 直接中止。
  const missingB = data.videos.filter((v) => !v || typeof v.b !== "string").length;
  if (before > 0 && missingB / before > 0.05) {
    console.error(`❌ 中止：${missingB}/${before} 条视频缺少有效 b 字段（数据格式异常，疑似上游抓取脚本输出格式变更）`);
    process.exit(1);
  }

  const report = {
    startedAt: new Date().toISOString(),
    before: before,
    removed: {
      duplicates: [],
      lowQuality: [],
      invalidBvid: [],
    },
    fixed: 0,
    after: 0,
  };

  // 1. 去重
  const seen = new Set();
  const deduped = [];
  for (const v of data.videos) {
    if (seen.has(v.b)) {
      report.removed.duplicates.push(v.b);
      continue;
    }
    seen.add(v.b);
    deduped.push(v);
  }
  data.videos = deduped;
  console.log(`① 去重: 移除 ${report.removed.duplicates.length} 个重复 BVID`);
  if (before > 100 && report.removed.duplicates.length / before > 0.5) {
    console.error("❌ 中止：重复率超过 50%，疑似数据键值异常，不写入任何文件");
    process.exit(1);
  }

  // 2. 校验 BVID 格式
  const validVideos = [];
  for (const v of data.videos) {
    if (!BV_RE.test(v.b)) {
      report.removed.invalidBvid.push(v.b);
      continue;
    }
    validVideos.push(v);
  }
  data.videos = validVideos;
  console.log(`② BVID 格式校验: 移除 ${report.removed.invalidBvid.length} 个无效 BVID`);

  // 3. 清理低质视频（精选模式：硬性播放量底线 + 点赞率底线）
  const kept = [];
  let droppedViews = 0, droppedLike = 0;
  for (const v of data.videos) {
    const q = quality(v);
    const views = v.w || 0;
    const lr = views ? (v.l || 0) / views : 0;
    if (q < opts.minScore && views < opts.minViews) {
      report.removed.lowQuality.push({ bvid: v.b, title: v.t, score: q, views });
      continue;
    }
    if (opts.minViewsHard > 0 && views < opts.minViewsHard) { droppedViews++; continue; }
    if (opts.minLikeRatio > 0 && lr < opts.minLikeRatio && views < 1000000) { droppedLike++; continue; }
    kept.push(v);
  }
  data.videos = kept;
  console.log(`③ 低质清理: 移除 ${report.removed.lowQuality.length} 个低质视频` +
    (opts.minViewsHard ? `，${droppedViews} 个低于播放底线(${opts.minViewsHard.toLocaleString()})` : "") +
    (opts.minLikeRatio ? `，${droppedLike} 个低于点赞率(${(opts.minLikeRatio*100).toFixed(1)}%)` : ""));

  // 4. 数据完整性：desc 与 data 对齐
  const bvidSet = new Set(kept.map((v) => v.b));
  let orphanDescs = 0;
  for (const k of Object.keys(desc)) {
    if (!bvidSet.has(k)) {
      delete desc[k];
      orphanDescs++;
    }
  }
  // 补齐缺失的 desc 条目
  let missingDescs = 0;
  for (const v of kept) {
    if (!desc[v.b]) {
      desc[v.b] = "";
      missingDescs++;
    }
  }
  console.log(`④ 描述对齐: 清理 ${orphanDescs} 条孤立描述, 补齐 ${missingDescs} 条缺失描述`);

  // 5. 更新元数据
  data.count = kept.length;
  data.updated = new Date().toISOString();
  report.after = kept.length;
  report.finishedAt = new Date().toISOString();

  // 5.5 总量保护：优化后不足原数据 keepMinPct% 视为异常，拒绝写入
  if (before > 100 && kept.length * 100 < before * opts.keepMinPct) {
    console.error(`❌ 中止：优化后仅剩 ${kept.length}/${before} 条（<${opts.keepMinPct}%），拒绝写入`);
    process.exit(1);
  }

  // 6. 写入
  if (opts.dryRun) {
    console.log("");
    console.log("⚠️  dry-run 模式：未写入任何文件");
    console.log("   若确认无误，去掉 --dry-run 重新运行");
  } else {
    saveData(data);
    saveDesc(desc);
    console.log("");
    console.log(`✅ 写入完成: data.js (${kept.length} 个视频), desc.js (${Object.keys(desc).length} 条描述)`);
  }

  // 7. 报告摘要
  console.log("");
  console.log("=".repeat(50));
  console.log("📊 优化报告");
  console.log("=".repeat(50));
  console.log(`   优化前: ${before}`);
  console.log(`   去重移除: ${report.removed.duplicates.length}`);
  console.log(`   无效 BVID: ${report.removed.invalidBvid.length}`);
  console.log(`   低质移除: ${report.removed.lowQuality.length}`);
  console.log(`   优化后: ${report.after}`);
  console.log(`   净减少: ${before - report.after}`);

  if (report.removed.lowQuality.length > 0) {
    console.log("\n被移除的低质视频（前 10）:");
    report.removed.lowQuality.slice(0, 10).forEach((r) => {
      console.log(`   [${r.score}] 👁${r.views} ${r.title.substring(0, 45)}…`);
    });
  }
}

main();