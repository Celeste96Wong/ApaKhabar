# 大马人该知道（MyKini）

零成本的马来西亚时事整理平台。每条内容只讲：**发生了什么 · 影响谁 · 你要做什么 · 截止日期**，并附官方来源。

## 架构（全部免费）

```
RSS 来源 (data/sources.json)
   │  GitHub Actions 每天 07:17 自动跑 scripts/fetch_sources.py
   ▼
收件箱 data/inbox.json   ← 去重 + 关键词打分，只存标题和链接
   │  每周一次：python scripts/export_for_claude.py > batch.txt
   ▼
贴给 Claude 整理（用你现有的订阅，不花 API 费）
   ▼
正式内容 data/items.json  → 静态网站 index.html（Vercel / GitHub Pages）
```

## 每周整理流程（约 15 分钟）

1. `git pull` 拿到最新收件箱
2. `python scripts/export_for_claude.py 40 > batch.txt`
3. 把 batch.txt 的内容贴给 Claude，它会返回 JSON 数组
4. 把返回的条目加进 `data/items.json`，提交推送，网站自动更新

## 部署

- **Vercel**：Import 这个仓库，Framework 选 Other，不需要 build 命令。
- **GitHub Pages**：Settings → Pages → Deploy from branch → `main` / root。

## 本地预览

```
python -m http.server 8000   # 打开 http://localhost:8000
```

## 修改来源

编辑 `data/sources.json`，加入任何 RSS 网址即可。
