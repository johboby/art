# CYCU 视频频道 · V11 部署报告

- **站点**：CYCU 短剧陈列馆
- **地址**：https://37s86r34m6t1duf6m43.traesite.cn/（private）
- **版本**：V11 · 无障碍与移动端优化
- **部署 ID**：`dep_6b36428abe862d2d9754fd59`
- **状态**：status=9（terminal success），`wait` 返回 `Deployment reached terminal success.`
- **资源**：assets_size_bytes=2,169,514；assets_limit_bytes=1,073,741,824（限额 1 GiB）

## 本轮改进（web-app-development:uicraft 工作流）

围绕「Assess → Correct structure → Refine expression → Finish & verify」审计后落实的缺口：

### 1. 无障碍（a11y）
- **焦点可见**：全局 `a/button/input:focus-visible` 增加 `outline:2px solid`，键盘导航不再不可见。
- **文档结构**：每页补充视觉隐藏的 `<h1>`（首页为"精选B站高清视频、番剧与公开课"），标题层级完整。
- **轮播语义**：首页轮播区 `aria-roledescription="轮播"` + `aria-label="热门视频"`，幻灯片容器 `aria-live="off"`（自动播放不打断读屏）。
- **状态播报**：统计计数与空状态加 `aria-live="polite"`，筛选/搜索后读屏能感知结果变化。
- **减少动效**：`prefers-reduced-motion: reduce` 时全局动画/过渡/平滑滚动降为 0.01ms，尊重系统减弱动效偏好。

### 2. 移动端搜索（此前 ≤640px 搜索框被隐藏，手机上无法搜索）
- 三页统一新增折叠搜索：导航右侧放大镜按钮（`#mbtn`，`aria-expanded` 状态切换），点击展开 `#mq` 输入框。
- 首页/频道页直接筛选当前列表；观看页回车跳转频道页并携带 `?q=`。
- 展开时自动聚焦；顶部导航滚动收起（`.mini`）时保持展开不折叠，避免输入中断。

### 3. 触控与性能
- 移动端增大标签页 / 排序 / 按钮触控目标（`padding` 提升）。
- 首页轮播首图加载后异步 `decode()`，减少首屏卡顿。

## 尺寸表

| 类型 | 文件数 | 体积 | 阈值 | 结论 |
|------|--------|------|------|------|
| 静态资源（StaticWeb） | 4（index/channel/watch/data.js + favicon 等） | 2.17 MiB | 99 文件 / 50 MiB | ✅ 通过 |

## 验证

- 三页内联脚本 `new Function` 语法检查全部通过。
- HTML 结构标签配平（div/section/header/nav/button/a 等）无失衡。
- `python3 -m http.server` 本地各页返回 HTTP 200。
- 线上站点 curl 抽查确认 `#mbtn`、`#mq`、`focus-visible`、`prefers-reduced-motion`、`aria-live="polite"` 均已上线。

> 数据文件 `data.js`（4000 条全正片，MIN_DURATION=600s）本轮未改动，沿用 V10 抓取结果；周更任务（周一 03:00）保持不变。
