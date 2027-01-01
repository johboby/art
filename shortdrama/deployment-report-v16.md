# Deployment Report — V16

## Deployment Outcome

- **Site**: CYCU 短剧陈列馆
- **URL**: https://37s86r34m6t1duf6m43.traesite.cn/
- **Visibility**: public
- **Version**: V16
- **Deployment ID**: dep_6b371b23c4396ba7f7b0b72b
- **Status**: succeeded

## What Changed

V16 数据拆分优化：

1. **移除 `src` 字段** — 该字段在所有页面均未使用（占数据体积 4.6%），已从全部 4000 条视频数据中删除。
2. **提取 `desc` 字段到独立 `desc.js`** — `desc` 字段仅在 watch.html 播放页使用（占数据体积 20.6%），已提取为 `window.DESC_MAP`（BVID → 简介文本），watch.html 通过 `<script src="desc.js" defer>` 加载。首页和频道页不再加载简介数据。
3. **加载策略优化** — 首页/频道页仅加载 `data.js`（1.04 MB），播放页加载 `data.js` + `desc.js`（317 KB），按需加载，避免不必要的传输。

**效果**：`data.js` 从 1.38 MB 降至 1.04 MB（-25%），总数据体积减少 349 KB。

## Size Summary

| Upload category | Actual size | Limit |
| --- | ---: | ---: |
| Static resources | 2.00 MB | 1 GB |

## Verification

- **Local validation**: data.js/desc.js 结构校验通过（4000 条视频，861 条空简介），所有 HTML 内联脚本语法检查通过。
- **Browser verification (local)**: index.html / channel.html / watch.html 三页渲染正常，watch.html 正确显示 desc.js 简介内容。
- **Live verification**: 首页 64 卡片渲染、频道页 4000 视频分类展示、播放页 desc.js 加载正常（Network 200）、简介文本正确显示、播放器 iframe 正常。