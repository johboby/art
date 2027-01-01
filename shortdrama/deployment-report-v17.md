# Deployment Report — V17

## Deployment Outcome

- **Site**: CYCU 短剧陈列馆
- **URL**: https://37s86r34m6t1duf6m43.traesite.cn/
- **Visibility**: public
- **Version**: V17
- **Deployment ID**: dep_6b371c7578d7d992f91a90f1
- **Status**: succeeded

## What Changed

V17 JSON-LD 结构化数据（SEO 优化）：

1. **首页 index.html** — 添加 Organization（尘渊文化）和 WebSite（CYCU 视频频道）结构化数据，含搜索操作标记。
2. **频道页 channel.html** — 添加 WebSite 结构化数据，通过 `isPartOf` 关联首页。
3. **播放页 watch.html** — 动态生成 VideoObject 结构化数据，包含：
   - `name`（视频标题）
   - `description`（简介文本，来自 desc.js）
   - `thumbnailUrl`（缩略图）
   - `contentUrl`（B站原始链接）
   - `uploadDate`（上传日期）
   - `duration`（ISO 8601 时长格式）
   - `interactionStatistic`（播放量、点赞数）
   - `author`（UP 主信息）
   - `genre`（分类标签）

## Size Summary

| Upload category | Actual size | Limit |
| --- | ---: | ---: |
| Static resources | 2.00 MB | 1 GB |

## Verification

- **Local validation**: 所有 JSON-LD 块 JSON 语法验证通过。
- **Browser verification (local)**: 三页渲染正常，JSON-LD 脚本正确注入，控制台无错误。
- **Live verification**: 首页/频道页/播放页均正常渲染，JSON-LD 结构化数据在页面源码中正确呈现，控制台无报错。