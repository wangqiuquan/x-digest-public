# X 优质文章学习看板（成长 / 财富 / 理财 / 金融 / 科技）

零服务器成本、GitHub Actions 每天自动更新、手机/电脑浏览器直接打开的个人阅读与学习看板。

## 数据来源（诚实标注）
- **X 原帖（`source_kind: x_post`）**：
  - 默认零 Key 使用社区 RSSHub（`rsshub.ktachibana.party`）抓取 12 位精选创作者，并用 `api.fxtwitter.com` 补充点赞/转发/回复数与完整正文。
  - 若你在 GitHub 仓库 **Settings → Secrets and variables → Actions** 中配置以下任一 Secret，会自动优先切换为更稳定的通道：
    - `TWITTERAPI_IO_KEY`（推荐低成本方案，约 \$0.15/1,000 条）
    - `X_BEARER_TOKEN`（X 官方 API）
    - `RSSHUB_BASE_URL`（自建 RSSHub 实例地址）
- **顶尖作者长文（`source_kind: author_essay`）**：14 个已验证稳定可用的 RSS/Atom（Naval、Farnam Street、Sahil Bloom、Paul Graham、Of Dollars And Data、A Wealth of Common Sense、Net Interest、The Generalist、Ethan Mollick、Stratechery、Simon Willison、宝玉、阮一峰、少数派）。
- **社区精选（`source_kind: community`）**：Hacker News 高分（>200）与华尔街见闻。
- **可选 AI 中文摘要**：配置 `GEMINI_API_KEY` 或 `OPENAI_API_KEY` 后，自动为当日新增英文高分内容提炼中文标题和 3 条要点。

## 功能
- **今日必读 Top 5**：按领域平衡挑选高分最新内容。
- **五维度分类统计 + 14 天更新趋势**：清晰追踪学习分布。
- **全文检索与多维筛选**：按领域、来源类型、中英文、未读/收藏/笔记筛选，按质量/时间/热度排序。
- **本地学习沉淀**：已读、收藏、个人学习笔记、连续学习打卡均存本机浏览器 `localStorage`（绝不上传），支持一键导出 Markdown。
- **粘贴任意 X 链接收藏**：输入 `x.com/<user>/status/<id>` 可通过 `api.fxtwitter.com` 自动拉取正文与作者存入本地学习库。

## 本地运行
```bash
pip install -r scripts/requirements.txt
python scripts/update_feed.py
pytest tests/test_feed.py -q
npm install
npm run build
npm run preview
```
