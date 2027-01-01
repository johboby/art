# CYCU 视频频道 · V15 部署报告

**版本**：V15 · DNS 预解析与预连接
**部署 ID**：`dep_6b37151bba6c940dcbce5083`
**站点 ID**：`37s86r34m6t1duf6m43`
**站点地址**：https://37s86r34m6t1duf6m43.traesite.cn/
**部署时间**：2027-01-01 10:53（Asia/Shanghai）
**状态**：✅ 成功（status=9，progress=100%）

---

## 本次改动

针对站内实际引用的 B站 域名连接延迟，提前建立 DNS 解析与 TCP 连接：

| 标签 | 域名 | 用途 | 优先级 |
|---|---|---|---|
| `preconnect` | `player.bilibili.com` | 播放器 iframe（watch 页） | 最高（同时解析 DNS + 建 TCP+TLS） |
| `dns-prefetch` | `i0.hdslb.com` | 封面图 CDN | 首屏卡片缩略图 |
| `dns-prefetch` | `i1.hdslb.com` | 封面图 CDN | 卡片缩略图 |
| `dns-prefetch` | `i2.hdslb.com` | 封面图 CDN | 卡片缩略图 |
| `dns-prefetch` | `www.bilibili.com` | 外链主站 | 作者页/视频页外链 |

> 仅对**站内实际引用**的域名添加（通过扫描 data.js 中 4000 条数据的 host 去重得出），避免无谓的预连接开销。图片 CDN 仅 i0/i1/i2 三个 host 出现；其余 host 均为描述文本中的外链，不被站内加载。

## 文件清单（public/）

| 文件 | 大小 | 说明 |
|---|---|---|
| index.html | 32,618 B | 首页（+5 个预连接标签） |
| channel.html | 27,987 B | 频道页（同上） |
| watch.html | 23,796 B | 播放页（同上） |
| data.js | 2,085,604 B | 数据（4000 条视频） |

## 尺寸校验（StaticWeb）

| 项 | 本次 | 限制 | 状态 |
|---|---|---|---|
| 文件数 | 4 | 99 | ✅ |
| assets 大小 | 2,172,088 B (~2.07 MiB) | 50 MiB | ✅ |
| source 大小 | 2,172,088 B | 1 GiB | ✅ |

## 验证记录

- **脚本语法**：3 页内联脚本均通过 `new Function` 解析（OK）。
- **浏览器渲染（本地 8899）**：2 页验收全部 PASS
  - 无 console 错误
  - index.html 渲染 60 张 `.card`，首卡片缩略图 `@480w_270h_1c.webp` 正常加载
  - watch.html 正常渲染（缺失态可接受，页面未损坏）
  - `<head>` 精确含 5 个预连接标签（1 preconnect + 4 dns-prefetch）
- **线上 HTTP**：index / channel / watch / data.js 均 200。
- **线上标记**：3 页均含 `rel="preconnect"`×1 + `rel="dns-prefetch"`×4。

## 优化累计

| 版本 | 内容 |
|---|---|
| V12 | `decoding="async"` + `content-visibility:auto`（跳过屏外卡片布局/绘制）+ 轮播首图 `fetchpriority="high"`（LCP） |
| V13 | 图片 CDN 尺寸裁剪 `@480w_270h_1c.webp`（单图 115KB→18KB，带宽↓~84%） |
| V14 | `data.js` 改 `defer`（2.08MB 阻塞解析→并行下载，首屏 TTI 提前） |
| V15 | DNS 预解析/预连接（播放器 + 图片 CDN + 主站，降低连接延迟） |