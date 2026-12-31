# CYCU 视频频道 · V13 部署报告

**版本**：V13 · 图片带宽优化
**部署 ID**：`dep_6b3666c0e3b71fdb72ab9d8a`
**站点 ID**：`37s86r34m6t1duf6m43`
**站点地址**：https://37s86r34m6t1duf6m43.traesite.cn/
**部署时间**：2026-12-31 22:29（Asia/Shanghai）
**状态**：✅ 成功（status=9，progress=100%）

---

## 本次改动

针对 4000 张卡片封面图**网络带宽**的最大瓶颈——图片 CDN 未加尺寸后缀，加载原始大图：

| 优化项 | 说明 | 实测效果 |
|---|---|---|
| `@480w_270h_1c.webp` 缩略后缀 | 列表卡片封面改用 B站图片 CDN 尺寸裁剪后缀 | 单图 **115 KB → 18 KB，↓~84%** |
| `v.full` 保留原图 | 轮播首屏大图仍用原图（1146×717），保证画质 | 轮播不受影响 |
| 防御逻辑 `_picsfx()` | 已带 `@WxH` 或查询串的 URL 不重复处理 | 兼容历史/外部 URL |

### 实现方式

三个页面（index / channel / watch）在数据加载后统一对每个视频调用 `_picsfx(pic, 480, 270)`：
- `v.pic` → 卡片缩略图 `@480w_270h_1c.webp`
- 首页额外保存 `v.full = 原图`，轮播 `img` 用 `v.full`（大图）
- 卡片 `img` 继续用 `v.pic`（缩略图）

## 文件清单（public/）

| 文件 | 大小 | 说明 |
|---|---|---|
| index.html | 32,520 B | 首页（轮播大图 + 卡片缩略图） |
| channel.html | 27,929 B | 频道页（缩略图） |
| watch.html | 23,738 B | 播放页（缩略图） |
| data.js | 2,085,604 B | 数据（4000 条视频） |

## 尺寸校验（StaticWeb）

| 项 | 本次 | 限制 | 状态 |
|---|---|---|---|
| 文件数 | 4 | 99 | ✅ |
| assets 大小 | 2,171,017 B (~2.07 MiB) | 50 MiB | ✅ |
| source 大小 | 2,171,017 B | 1 GiB | ✅ |

## 验证记录

- **脚本语法**：3 页内联脚本均通过 `new Function` 解析（OK）。
- **缩略图 URL 生成**：`_picsfx("…85b77783310ecad59cbb44006122059f9bea0126.jpg",480,270)` → `…@480w_270h_1c.webp`（含 webp 后缀、无查询串）。
- **CDN 实测**：原图 115 KB（jpeg）→ 缩略图 **18 KB（webp）**，HTTP 200。
- **浏览器渲染（本地 8899）**：4 项验收全部 PASS
  - 无 console 错误
  - 首卡片图 `src` 以 `@480w_270h_1c.webp` 结尾，`naturalWidth=480 naturalHeight=270 complete=true`
  - 轮播首图 `src` 不含缩略后缀，`naturalWidth=1146 naturalHeight=717`（大图）
  - `#grid` 初始 60 张 `.card`，每张一图
- **线上 HTTP**：index / channel / watch / data.js 均 200。
- **线上标记**：部署 index.html 中 `_picsfx` 出现 2 处（定义+调用），`_1c.webp` 与 `480, 270` 变换逻辑均在。
