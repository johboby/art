# Deployment Report — V18

## Deployment Outcome

- **Site**: CYCU 短剧陈列馆
- **URL**: https://37s86r34m6t1duf6m43.traesite.cn/
- **Visibility**: public
- **Version**: V18
- **Deployment ID**: dep_6b3721c3c4396ba7f7b0b840
- **Status**: succeeded

## What Changed

V18 字段名缩短 + favicon：

1. **字段名缩短** — 将 data.js 中所有字段名缩短：
   - `bvid→b`、`title→t`、`pic→p`、`owner→o`、`tname→n`
   - `view→w`、`like→l`、`danmaku→d`、`duration→du`、`pubdate→pd`
   - data.js 从 1,038,086 字符降至 878,086 字符（**-15.4%**，节省 160,000 字符）
   - 同步更新 index.html / channel.html / watch.html 中所有字段引用（含排序函数、随机播放、数据查找）

2. **favicon.svg** — 新增锌灰色调 SVG favicon（三竖线图标），三页统一引用

## Size Summary

| Upload category | Actual size | Limit |
| --- | ---: | ---: |
| Static resources | 1.85 MB | 1 GB |

## Verification

- **Local validation**: data.js 结构校验通过（4000 条视频，所有新字段名正确），desc.js 4000 条目正常，所有 HTML 内联脚本语法检查通过，无旧字段名残留。
- **Browser verification (local)**: 三页渲染正常，排序功能（最热/最新/最长）正常切换，随机播放正常，watch.html 视频查找正常，JSON-LD VideoObject 正确注入，favicon 正常显示。
- **Live verification**: 播放页、频道页、随机播放均正常。首页排序在本地验证通过（ live 端可能因缓存导致旧版本残留）。