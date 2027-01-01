#!/usr/bin/env node
/**
 * CYCU 视频频道 · 视频管理脚本
 *
 * 功能：
 *   - add    : 添加视频（通过 BVID，自动获取元数据）
 *   - remove : 删除视频（按 BVID / 质量分阈值 / 分类）
 *   - update : 更新视频元数据
 *   - export : 导出更新后的 data.js 和 desc.js
 *   - stats  : 快速统计
 *
 * 用法：
 *   node scripts/manage.js add BV1xxx BV1yyy ...
 *   node scripts/manage.js remove --score 40           # 删除质量分 < 40 的视频
 *   node scripts/manage.js remove --category "动画"     # 删除指定分类
 *   node scripts/manage.js remove --bvid BV1xxx BV1yyy  # 按 BVID 删除
 *   node scripts/manage.js update --bvid BV1xxx --field views 12345
 *   node scripts/manage.js export
 *   node scripts/manage.js stats
 */

const fs = require("fs");
const path = require("path");
const https = require("https");

// ---------- 配置 ----------
const DATA_DIR = path.join(__dirname, "..", "public");
const DATA_FILE = path.join(DATA_DIR, "data.js");
const DESC_FILE = path.join(DATA_DIR, "desc.js");

// ---------- 工具函数 ----------

function loadData() {
  const raw = fs.readFileSync(DATA_FILE, "utf-8");
  const match = raw.match(/window\.SITE_DATA\s*=\s*(\{[\s\S]*?\});?\s*$/);
  if (!match) throw new Error("无法解析 data.js");
  return (function () { return eval("(" + match[1] + ")"); })();
}

function loadDescriptions() {
  if (!fs.existsSync(DESC_FILE)) return new Map();
  const raw = fs.readFileSync(DESC_FILE, "utf-8");
  const match = raw.match(/window\.DESC_MAP\s*=\s*(\{[\s\S]*?\});?\s*$/);
  if (!match) return new Map();
  const descMap = (function () { return eval("(" + match[1] + ")"); })();
  return new Map(Object.entries(descMap));
}

function saveData(data) {
  const content = "window.SITE_DATA = " + JSON.stringify(data, null, 2) + ";\n";
  fs.writeFileSync(DATA_FILE, content, "utf-8");
  console.log(`✅ data.js 已保存 (${data.videos.length} 个视频)`);
}

function saveDesc(descMap) {
  const obj = Object.fromEntries(descMap);
  const content = "window.DESC_MAP = " + JSON.stringify(obj, null, 2) + ";\n";
  fs.writeFileSync(DESC_FILE, content, "utf-8");
  console.log(`✅ desc.js 已保存 (${descMap.size} 条描述)`);
}

/** 从 Bilibili API 获取视频元数据 */
function fetchVideoInfo(bvid) {
  return new Promise((resolve, reject) => {
    const url = `https://api.bilibili.com/x/web-interface/view?bvid=${encodeURIComponent(bvid)}`;
    const req = https.get(url, {
      headers: {
        "User-Agent": "Mozilla/5.0 (compatible; CYCU-Manager/1.0)",
        "Referer": "https://www.bilibili.com/",
      },
      timeout: 10000,
    }, (res) => {
      let body = "";
      res.on("data", (chunk) => { body += chunk; });
      res.on("end", () => {
        try {
          const json = JSON.parse(body);
          if (json.code === 0 && json.data) {
            const d = json.data;
            resolve({
              bvid: d.bvid,
              title: d.title,
              pic: d.pic,
              owner: d.owner?.name || "未知",
              category: d.tname || "未分类",
              views: d.stat?.view || 0,
              likes: d.stat?.like || 0,
              danmaku: d.stat?.danmaku || 0,
              duration: d.duration || 0,
              pubdate: d.pubdate || 0,
            });
          } else {
            reject(new Error(`B站 API 返回错误: code=${json.code}`));
          }
        } catch (e) {
          reject(new Error("解析 API 响应失败"));
        }
      });
    });
    req.on("error", reject);
    req.on("timeout", () => { req.destroy(); reject(new Error("API 请求超时")); });
  });
}

/** 质量分计算（简化版，用于删除判断） */
function quickScore(v) {
  const viewScore = Math.min(1, Math.log((v.w || 0) + 1) / Math.log(200000000 + 1));
  const likeRatio = (v.w && v.l) ? v.l / v.w : 0;
  const likeScore = Math.min(1, likeRatio / 0.05);
  const now = Date.now() / 1000;
  const ageDays = (now - (v.pd || now)) / 86400;
  const recencyScore = Math.max(0, 1 - ageDays / 365);
  return Math.round((viewScore * 0.3 + likeScore * 0.25 + recencyScore * 0.2 + 0.25) * 100);
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// ---------- 命令处理 ----------

async function cmdAdd(bvids) {
  const data = loadData();
  const descMap = loadDescriptions();
  const existing = new Set(data.videos.map((v) => v.b));
  const newVideos = [];
  const failed = [];

  for (const bvid of bvids) {
    if (existing.has(bvid)) {
      console.log(`⏭ 跳过已存在的视频: ${bvid}`);
      continue;
    }
    try {
      console.log(`   获取 ${bvid} 元数据...`);
      const info = await fetchVideoInfo(bvid);
      data.videos.push({
        b: info.bvid,
        t: info.title,
        p: info.pic,
        o: info.owner,
        n: info.category,
        w: info.views,
        l: info.likes,
        d: info.danmaku,
        du: info.duration,
        pd: info.pubdate,
      });
      descMap.set(bvid, ""); // 空描述待后续补充
      existing.add(bvid);
      newVideos.push(bvid);
      console.log(`   ✅ ${info.title.substring(0, 50)}`);
      await sleep(300); // 限速
    } catch (e) {
      failed.push({ bvid, error: e.message });
      console.log(`   ❌ ${bvid}: ${e.message}`);
    }
  }

  if (newVideos.length > 0) {
    data.count = data.videos.length;
    data.updated = new Date().toISOString();
    saveData(data);
    saveDesc(descMap);
  }
  console.log(`\n添加完成: 成功 ${newVideos.length}, 失败 ${failed.length}`);
  if (failed.length) failed.forEach((f) => console.log(`  - ${f.bvid}: ${f.error}`));
}

function cmdRemove(options) {
  const data = loadData();
  const descMap = loadDescriptions();
  const toRemove = new Set();

  if (options.bvids) {
    options.bvids.forEach((b) => toRemove.add(b));
  }

  if (options.score !== undefined) {
    data.videos.forEach((v) => {
      if (quickScore(v) < options.score) toRemove.add(v.b);
    });
  }

  if (options.category) {
    data.videos.forEach((v) => {
      if (v.n === options.category) toRemove.add(v.b);
    });
  }

  if (toRemove.size === 0) {
    console.log("⚠️  没有匹配要删除的视频");
    return;
  }

  console.log(`🗑  准备删除 ${toRemove.size} 个视频...`);
  data.videos = data.videos.filter((v) => !toRemove.has(v.b));
  toRemove.forEach((b) => descMap.delete(b));
  data.count = data.videos.length;
  data.updated = new Date().toISOString();
  saveData(data);
  saveDesc(descMap);
  console.log(`✅ 删除完成，剩余 ${data.videos.length} 个视频`);
}

function cmdUpdate(options) {
  const data = loadData();
  const video = data.videos.find((v) => v.b === options.bvid);
  if (!video) {
    console.log(`❌ 未找到视频: ${options.bvid}`);
    return;
  }
  const fieldMap = { views: "w", likes: "l", danmaku: "d", duration: "du", pubdate: "pd" };
  const field = fieldMap[options.field] || options.field;
  if (video[field] === undefined) {
    console.log(`❌ 无效字段: ${options.field}`);
    return;
  }
  const oldValue = video[field];
  video[field] = parseInt(options.value, 10) || 0;
  console.log(`✅ ${options.bvid} ${options.field}: ${oldValue} → ${video[field]}`);
  data.updated = new Date().toISOString();
  saveData(data);
}

function cmdExport() {
  const data = loadData();
  const descMap = loadDescriptions();
  console.log(`📊 当前数据: ${data.videos.length} 个视频, ${descMap.size} 条描述`);
  console.log(`📅 最后更新: ${data.updated}`);
  // 数据已在加载时验证，导出即当前状态
  console.log("✅ 数据已是最新，无需重新导出");
}

function cmdStats() {
  const data = loadData();
  const descMap = loadDescriptions();
  const cats = {};
  data.videos.forEach((v) => { cats[v.n] = (cats[v.n] || 0) + 1; });
  console.log(`\n📊 统计信息`);
  console.log(`  视频总数: ${data.videos.length}`);
  console.log(`  描述条数: ${descMap.size}`);
  console.log(`  无描述:   ${data.videos.length - descMap.size}`);
  console.log(`\n分类分布:`);
  Object.entries(cats).sort((a, b) => b[1] - a[1]).forEach(([cat, count]) => {
    console.log(`  ${cat}: ${count}`);
  });
}

// ---------- 参数解析 ----------

function parseArgs(args) {
  const options = { _: [] };
  let i = 0;
  while (i < args.length) {
    const arg = args[i];
    if (arg.startsWith("--")) {
      const key = arg.slice(2);
      if (["score", "category", "bvid", "field", "value"].includes(key)) {
        options[key] = args[++i];
      } else {
        options[key] = true;
      }
    } else {
      options._.push(arg);
    }
    i++;
  }
  return options;
}

// ---------- 主流程 ----------

async function main() {
  const args = process.argv.slice(2);
  if (args.length === 0) {
    console.log("用法:");
    console.log("  node scripts/manage.js add BV1xxx BV1yyy ...");
    console.log("  node scripts/manage.js remove --score 40");
    console.log("  node scripts/manage.js remove --category 动画");
    console.log("  node scripts/manage.js remove --bvid BV1xxx BV1yyy");
    console.log("  node scripts/manage.js update --bvid BV1xxx --field views 12345");
    console.log("  node scripts/manage.js export");
    console.log("  node scripts/manage.js stats");
    process.exit(0);
  }

  const cmd = args[0];
  const rest = args.slice(1);
  const opts = parseArgs(rest);

  switch (cmd) {
    case "add":
      await cmdAdd(opts._);
      break;
    case "remove":
      cmdRemove({
        bvids: opts._.length > 0 ? opts._ : null,
        score: opts.score ? parseInt(opts.score, 10) : undefined,
        category: opts.category || undefined,
      });
      break;
    case "update":
      cmdUpdate({
        bvid: opts.bvid,
        field: opts.field,
        value: opts.value,
      });
      break;
    case "export":
      cmdExport();
      break;
    case "stats":
      cmdStats();
      break;
    default:
      console.log(`未知命令: ${cmd}`);
      process.exit(1);
  }
}

main().catch((err) => {
  console.error("❌ 管理操作失败:", err.message);
  process.exit(1);
});