# CYCU 视频频道 · V14 部署报告

**版本**：V14 · 数据脚本非阻塞加载
**部署 ID**：`dep_6b371369a4cba7afd56772b8`
**站点 ID**：`37s86r34m6t1duf6m43`
**站点地址**：https://37s86r34m6t1duf6m43.traesite.cn/
**部署时间**：2027-01-01 10:46（Asia/Shanghai）
**状态**：✅ 成功（status=9，progress=100%）

---

## 本次改动

针对 **2.08 MB `data.js` 同步阻塞解析**——浏览器必须下载并解析完全部 4000 条数据才能渲染首屏：

| 优化项 | 说明 | 作用 |
|---|---|---|
| `data.js` 加 `defer` | 数据脚本改为延迟执行 | 不再阻塞 HTML 解析与首屏渲染，浏览器并行下载 |
| 内联主脚本 `DOMContentLoaded` 守卫 | init 挂到 DOM 解析完成事件 | 保证 `window.SITE_DATA` 就绪（defer 脚本在 DOMContentLoaded 前执行）后再渲染 |

### 执行顺序保证

1. 浏览器解析 HTML，遇到 `<script src="data.js" defer>` → 排入延迟队列
2. 遇到内联主脚本 → 立即执行，仅注册 `DOMContentLoaded` 监听（无 DOM 操作）
3. HTML 解析完成 → `data.js` 执行 → `window.SITE_DATA` 就绪
4. `DOMContentLoaded` 触发 → init 渲染 60 张卡片

## 文件清单（public/）

| 文件 | 大小 | 说明 |
|---|---|---|
| index.html | 32,520 B | 首页（defer data.js + DOMContentLoaded 守卫） |
| channel.html | 27,929 B | 频道页（同上） |
| watch.html | 23,738 B | 播放页（同上） |
| data.js | 2,085,604 B | 数据（4000 条视频） |

## 尺寸校验（StaticWeb）

| 项 | 本次 | 限制 | 状态 |
|---|---|---|---|
| 文件数 | 4 | 99 | ✅ |
| assets 大小 | 2,171,215 B (~2.07 MiB) | 50 MiB | ✅ |
| source 大小 | 2,171,215 B | 1 GiB | ✅ |

## 验证记录

- **脚本语法**：3 页内联脚本均通过 `new Function` 解析（OK）。
- **浏览器渲染（本地 8899）**：5 项验收全部 PASS
  - 无 console 错误
  - `#grid` 初始 60 张 `.card`，每张含标题文本
  - 首卡片缩略图 `naturalWidth=480`（真实加载）
  - 点击「加载更多」卡片数 60→180（增量加载正常）
  - 轮播 5 张幻灯片，内容完整
- **线上 HTTP**：index / channel / watch / data.js 均 200。
- **线上标记**：3 页 `src="data.js" defer` 均存在；`DOMContentLoaded` 守卫各 1 处。

## 优化累计

| 版本 | 内容 |
|---|---|
| V12 | `decoding="async"` + `content-visibility:auto`（跳过屏外卡片布局/绘制）+ 轮播首图 `fetchpriority="high"`（LCP） |
| V13 | 图片 CDN 尺寸裁剪 `@480w_270h_1c.webp`（单图 115KB→18KB，带宽↓~84%） |
| V14 | `data.js` 改 `defer`（2.08MB 阻塞解析→并行下载，首屏 TTI 提前） |