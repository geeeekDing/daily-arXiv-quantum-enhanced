# 🚀 daily-arXiv-ai-enhanced

> [!CAUTION]
> 若您所在法域对学术数据有审查要求，谨慎运行本代码；任何二次分发版本必须履行合规审查（包括但不限于原始论文合规性、AI合规性）义务，否则一切法律后果由下游自行承担。

> [!CAUTION]
> If your jurisdiction has censorship requirements for academic data, run this code with caution; any secondary distribution version must remove the entrance accessible to China and fulfill the content review obligations, otherwise all legal consequences will be borne by the downstream.


## 量子论文日报

数据来自 [arXiv 量子物理分类的新论文公告](https://arxiv.org/list/quant-ph/new)。按公告页日期归档，默认收录 `New submissions` 中的 `quant-ph` 主分类论文。中文详情包含完整的摘要译文、研究结论、创新点和研究主题标签。结论和创新点优先参考 arXiv HTML 正文中的结论节选，无法提取时依据原始摘要。页面会标明资料来源。

首页可按日期、arXiv 分类和研究主题筛选，也可搜索标题、作者或摘要。点开论文可查看完整译文、原文摘要以及 PDF。主题统计按同一套标签计算篇数和每日趋势，同时显示打标覆盖率。历史数据可以继续浏览，未打标的论文计入覆盖率分母。

## 部署与运行

1. 在 GitHub 仓库的 **Settings → Secrets and variables → Actions** 中设置 `OPENAI_API_KEY`。如使用兼容服务，在 Secrets 中设置 `OPENAI_BASE_URL`，并在 Variables 中用 `MODEL_NAME` 填写服务商的模型 ID。模型不支持工具调用时，脚本会尝试用 JSON 输出。未指定模型时，OpenAI 地址使用 `gpt-4o-mini`，其他地址使用 `deepseek-chat`。
2. 如需采集多个分类，设置变量 `CATEGORIES`，例如 `quant-ph, cond-mat.mes-hall`。可选变量 `NAME` 和 `EMAIL` 用于 Git 提交，可选 Secret `ACCESS_PASSWORD` 用于网页端口令验证。
3. 日常工作流恢复为分步模式：抓取最新一期 RSS（失败时读官方最新公告页）→ 翻译和标签 → Markdown → 完整性校验 → 发布 data。北京时间每天 15:00、18:00、21:00 触发，保留手动入口。历史补录在 archive.yml 单独运行。工作流不再调用 auto_update.py 或 sync_announcements.py；无需部署外部定时器。GitHub 的触发仍可能延迟。
4. 在 **Settings → Pages** 中选择从 `main` 分支的根目录部署。部署后，网页从 `data` 分支读取论文数据。

本地需要 Python 3.12+ 和 uv。在项目根目录执行 `uv sync --locked`，激活 `.venv` 后运行 `bash run.sh`。运行成功后可在项目根目录执行 `python -m http.server 8000` 预览。

若已有某日的原始 JSONL，可重新生成该日的中文数据与 Markdown 日报：

```bash
uv run --locked python ai/enhance.py --data data/YYYY-MM-DD.jsonl
uv run --locked python to_md/convert.py --data data/YYYY-MM-DD_AI_enhanced_Chinese.jsonl
ls data/*.jsonl | sed 's|data/||' > assets/file-list.txt
```

首页和统计页共用七个大类和两级筛选。同一篇论文在同一大类只计一次，点击统计项可跳回对应的论文列表。主题词表维护在 `ai/topics.json`。研究主题和量子应用可以同时标注。「量子应用」按生物制药、化学新材料、交通物流、能源与环境、金融科技等子标签筛选与统计。

### 恢复历史日期或补录旧论文

在 **Actions → Restore or update paper archive → Run workflow** 选择任务：

- `reindex` 从 `data` 分支现有文件重建日期索引，无需模型 API。论文 ID 集合完全相同的日期只保留一个，优先显示有公告日期记录的归档，其次比较完整译文数量，最后选较早的日期。原始文件仍在 `data` 分支。日历也会收录只有原始 JSONL 的日期。首页优先显示完整中文译文，缺译时显示英文原文并标记「待翻译」。
- `recover` 从 arXiv 官方 API 补抓缺失的英文摘要，不调用模型。日期按首次提交时间 UTC 查询并存档，单次最多 31 天；仅保留主分类匹配的论文，按 arXiv ID 对整个存档去重。它不重建历史公告日期，API 返回的是当前元数据和摘要，也不下载正文。恢复的记录带有 `archive_date_basis: first_submission_utc`，不会伪造 `announcement_date`。首次提交可能早于公告，补停更数据时应把开始日期向前多选几天。已下架或 API 不再返回的记录无法保证恢复。周末也可能有首次提交记录，这不代表周末有新公告。
- `backfill` 按 `from` 和 `to` 指定的日期补译、生成解析并标注应用领域。已有译文会保留，只补缺失的应用分类；重复运行会跳过已完成的论文。建议先跑一天，确认效果后再按周或按月分批执行。失败时可在 Actions 的 Annotations 查看中文处理或导出错误。

如果停更期间没有英文 JSONL，先运行 `recover`。新版补抓仅将记录存入 `data/unverified/`，不会把首次提交日期显示成日报日期。随后运行 `redate`，最后再运行 `backfill`。

- `redate` 按官方公告标题中的日期重排现有论文，不调用模型。自动读取 `new` 和 `pastweek` 中完整的日期分组，仅处理主分类匹配的论文；当前 `new` 快照优先。已有 `announcement_date` 字段也可作为原抓取日期依据。按 ID 去重，复用已有中文译文和标签，并重新生成 Markdown。原始文件、官方页面快照和重排报告保存在 `data/date-backups/`。
- 例如修复本次停更期间的错位日期：选择 `redate`，`from=2026-11-16`、`to=2026-11-27`。没有官方日期依据的论文会移入 `data/unverified/`，不再作为日报显示；不会删掉论文，也不会猜测周末论文属于哪一期。
- 官方滚动列表只能覆盖最近若干期，月度列表不提供逐日公告日期。更早的错位记录若没有原始日期字段，不能承诺自动恢复；可保存当时的官方公告 HTML，在本地执行 `uv run python scripts/redate_archive.py --archive /path/to/archive --from-date 2026-11-16 --to-date 2026-11-27 --listing quant-ph=/path/to/saved-listing.html`。可重复传入 `--listing` 处理多份旧公告。只解析文档内容，不据提交时间推算日期。

如果历史文件只在电脑上，可以先在本地预览。把已有的 `YYYY-MM-DD.jsonl` 和 `YYYY-MM-DD_AI_enhanced_Chinese.jsonl` 放在项目的 `data/` 目录；有哪种就放哪种，无需模型或 Python 依赖：

```bash
python3 daily_arxiv/daily_arxiv/check_stats.py reindex .
python3 -m http.server 8000
```

在浏览器打开 `http://localhost:8000`，即可按日历查看。要恢复 GitHub Pages 上的历史，把现有 JSONL 上传到 GitHub 的 **`data` 分支**中同名的 `data/` 目录，再运行一次 `reindex`。已有完整译文和标签会直接读取。只有英文摘要的论文需要另行补译。

# Plans
See https://github.com/users/dw-dengwei/projects/3

# Contributors
Thanks to the following special contributors for contributing code, discovering bugs, and sharing useful ideas for this project!!!
<table>
  <tbody>
    <tr>
      <td align="center" valign="top">
        <a href="https://github.com/JianGuanTHU"><img src="https://avatars.githubusercontent.com/u/44895708?v=4" width="100px;" alt="JianGuanTHU"/><br /><sub><b>JianGuanTHU</b></sub></a><br />
      </td>
      <td align="center" valign="top">
        <a href="https://github.com/Chi-hong22"><img src="https://avatars.githubusercontent.com/u/75403952?v=4" width="100px;" alt="Chi-hong22"/><br /><sub><b>Chi-hong22</b></sub></a><br />
      </td>
      <td align="center" valign="top">
        <a href="https://github.com/chaozg"><img src="https://avatars.githubusercontent.com/u/69794131?v=4" width="100px;" alt="chaozg"/><br /><sub><b>chaozg</b></sub></a><br />
      </td>
      <td align="center" valign="top">
        <a href="https://github.com/quantum-ctrl"><img src="https://avatars.githubusercontent.com/u/16505311?v=4" width="100px;" alt="quantum-ctrl"/><br /><sub><b>quantum-ctrl</b></sub></a><br />
      </td>
      <td align="center" valign="top">
        <a href="https://github.com/Zhao2z"><img src="https://avatars.githubusercontent.com/u/141019403?v=4" width="100px;" alt="Zhao2z"/><br /><sub><b>Zhao2z</b></sub></a><br />
      </td>
      <td align="center" valign="top">
        <a href="https://github.com/eclipse0922"><img src="https://avatars.githubusercontent.com/u/6214316?v=4" width="100px;" alt="eclipse0922"/><br /><sub><b>eclipse0922</b></sub></a><br />
      </td>
    </tr>


  </tbody>
  <tbody>
   <tr>
      <td align="center" valign="top">
        <a href="https://github.com/xuemian168"><img src="https://avatars.githubusercontent.com/u/38741078?v=4" width="100px;" alt="xuemian168"/><br /><sub><b>xuemian168</b></sub></a><br />
      </td>
      <td align="center" valign="top">
        <a href="https://github.com/Lrrrr549"><img src="https://avatars.githubusercontent.com/u/71866027?v=4" width="100px;" alt="Lrrrr549"/><br /><sub><b>Lrrrr549</b></sub></a><br />
      </td>
      <td align="center" valign="top">
        <a href="https://github.com/AinzRimuru"><img src="https://avatars.githubusercontent.com/u/59441476?v=4" width="100px;" alt="AinzRimuru"/><br /><sub><b>AinzRimuru</b></sub></a><br />
      </td>
      <td align="center" valign="top">
        <a href="https://github.com/fengxueguiren"><img src="https://avatars.githubusercontent.com/u/153522370?v=4" width="100px;" alt="fengxueguiren"/><br /><sub><b>fengxueguiren</b></sub></a><br />
      </td>
      <td align="center" valign="top">
        <a href="https://github.com/zerocpp"><img src="https://avatars.githubusercontent.com/u/2630297?v=4" width="100px;" alt="fengxueguiren"/><br /><sub><b>zerocpp</b></sub></a><br />
      </td>
   </tr>
  </tbody>
</table>

# Acknowledgement
We sincerely thank the following individuals and organizations for their promotion and support!!!
<table>
  <tbody>
    <tr>
      <td align="center" valign="top">
        <a href="https://x.com/GitHub_Daily/status/1930610556731318781"><img src="https://pbs.twimg.com/profile_images/1660876795347111937/EIo6fIr4_400x400.jpg" width="100px;" alt="Github_Daily"/><br /><sub><b>Github_Daily</b></sub></a><br />
      </td>
      <td align="center" valign="top">
        <a href="https://x.com/aigclink/status/1930897858963853746"><img src="https://pbs.twimg.com/profile_images/1729450995850027008/gllXr6bh_400x400.jpg" width="100px;" alt="AIGCLINK"/><br /><sub><b>AIGCLINK</b></sub></a><br />
      </td>
      <td align="center" valign="top">
        <a href="https://www.ruanyifeng.com/blog/2025/06/weekly-issue-353.html"><img src="https://avatars.githubusercontent.com/u/905434" width="100px;" alt="阮一峰的网络日志"/><br /><sub><b>阮一峰的网络日志 <br> 科技爱好者周刊 <br> （第 353 期）</b></sub></a><br />
      </td>
      <td align="center" valign="top">
        <a href="https://hellogithub.com/periodical/volume/111"><img src="https://github.com/user-attachments/assets/eff6b6dd-0323-40c4-9db6-444a51bbc80a" width="100px;" alt="《HelloGitHub》第 111 期"/><br /><sub><b>《HelloGitHub》<br> 月刊第 111 期</b></sub></a><br />
      </td>
    </tr>
  </tbody>
</table>


# Star history

[![Stargazers over time](https://starchart.cc/dw-dengwei/daily-arXiv-ai-enhanced.svg?variant=adaptive)](https://starchart.cc/dw-dengwei/daily-arXiv-ai-enhanced)

# Buy me a coffee
[here](./buy-me-a-coffee/README.md)

### 定时任务延迟与近期漏期恢复

计划仍为北京时间工作日 18:00–24:00；GitHub 延迟启动的任务允许在计划窗口外执行，包括跨天，不再因此跳过抓取。完整归档按论文译文检查；未完成的译文可继续处理。GitHub 定时触发不是准点保证。

历史工作流新增 `sync_announcements`：按 `from`/`to` 读取官方 `pastweek` 和 `new` 的日期清单，按 ID 获取缺失摘要，恢复完整英文日报并保留既有中文文件。随后对相同日期运行 `backfill`。例如恢复 2026-11-30 至 2026-12-01。仅覆盖滚动清单仍可核对的公告，不推算提交日期。

### 全天自动维护

新 run.yml 直接调用 scripts/auto_update.py，自动同步官方滚动公告、补抓缺失摘要、恢复未完成的翻译并发布到 data 分支，不需要每日手动切换任务。翻译失败时保留可用原文和译文，运行显示失败，后续任务自动重试。无数据变化不提交；完整译文和应用标签不重复生成。完成情况保存在 data 分支的 assets/update-status.json。全天轮询包含周末，但不凭空生成周末公告。官方滚动页已消失且从未保存的旧公告仍需要原始日期文档，不能保证任意长停机后全部自动恢复。

### 最新：恢复原来的每日分步流程

以本节为准：run.yml 只处理 RSS/官方 new 页面中的最新一期，不自动遍历历史。空订阅不建立空日报。完整日报跳过模型调用，未完成的当期译文继续处理。raw 和译文均存入 data 分支的 data/ 目录，日期来自官方公告。历史补抓、日期重排及旧论文翻译仍在 archive.yml 中手动按需执行。上文关于全天多期自动维护的说明属于旧版本。
