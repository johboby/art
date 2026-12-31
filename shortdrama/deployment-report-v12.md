# CYCU 视频频道 · V12 部署报告

**版本**：V12 · 性能与渲染优化
**部署 ID**：`dep_6b3661890b35291df1114594`
**站点 ID**：`37s86r34m6t1duf6m43`
**站点地址**：https://37s86r34m6t1duf6m43.traesite.cn/
**部署时间**：2026-12-31 22:07（Asia/Shanghai）
**状态**：✅ 成功（status=9）

---

## 本次改动

聚焦**渲染性能与视觉稳定**，针对 4000 条视频列表的加载/滚动瓶颈：

| 优化项 | 说明 | 作用 |
|---|---|---|
| `decoding="async"` | 卡片封面图异步解码 | 图片解码不阻塞主线程，滚动更流畅 |
| `content-visibility:auto` + `contain-intrinsic-size:auto 260px` | 卡片网格跳过屏外卡片布局/绘制 | 大幅降低 4000 节点网格的布局与重绘开销 |
| 轮播首图 `fetchpriority="high"` | 首屏 LCP 元素优先加载 | 缩短 LCP（最大内容绘制）时间 |
| 封面固定宽高比 `aspect-ratio:16/10` | 图片占位恒定高度 | 防止图片加载引起的布局抖动（CLS=0） |
| 已有 `loading="lazy"` | 首屏外图片懒加载 | 只加载可视区域图片 |

> 说明：V11 已实现 `loading="lazy"`、`aspect-ratio`、`PAGE=60` 分页增量渲染与 `IntersectionObserver` 自动加载，本次在其上补齐 `decoding`、`content-visibility` 与 LCP 优先级。

## 文件清单（public/）

| 文件 | 大小 | 说明 |
|---|---|---|
| index.html | 32,520 B | 首页（轮播 + 卡片网格） |
| channel.html | 27,929 B | 频道页 |
| watch.html | 23,738 B | 播放页 |
| data.js | 2,085,604 B | 数据（4000 条视频） |

## 尺寸校验（StaticWeb）

| 项 | 本次 | 限制 | 状态 |
|---|---|---|---|
| 文件数 | 4 | 99 | ✅ |
| assets 大小 | 2,169,791 B (~2.07 MiB) | 50 MiB | ✅ |
| source 大小 | 2,169,791 B | 1 GiB | ✅ |

## 验证记录

- **脚本语法**：3 个页面内联脚本均通过 `new Function` 解析（OK）。
- **本地 HTTP**：index/channel/watch/data 均返回 200。
- **浏览器渲染（本地 8899）**：4 项验收全部 PASS
  - 无 console 错误
  - `#grid` 初始 60 张 `.card`
  - 点击「加载更多」卡片数 60 → 180（增量加载正常）
  - 首图 `loading="lazy"` + `decoding="async"` 确认
- **线上 HTTP**：index/channel/watch 均返回 200。
- **线上标记**：部署后的 index.html 中 `decoding="async"`×2、`content-visibility:auto`×1、`fetchpriority="high"`×1、`contain-intrinsic-size`×1 全部存在。
