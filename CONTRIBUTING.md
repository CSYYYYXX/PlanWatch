# 贡献指南 · Contributing

在仓库根目录用 Python 3.10+ 运行以下命令。单测与演示只使用合成数据。
Run these commands from the repository root with Python 3.10+. The tests and demo use synthetic data only.

```sh
python3 -m unittest discover -s tests -v
python3 -m planwatch demo
```

## 复现问题与提交修改

在 issue 中注明 PlanWatch 和客户端版本、操作系统、时区、预期与实际结果。参照 [tests](tests) 手写最小样例。例如，用户在 23:50 提问，助手在 23:55 答复，用户于次日 00:05 在同一会话说“还是不对”。这一次追问和一次疑似纠正都应归入前一天。

**不要公开真实日志、数据库、密钥、私密报告或截图中的对话。** 若错误涉及隐私泄露，请用虚构文本复现并指出泄露位置。无法安全复现时，公开 issue 只描述受影响的功能，先与维护者确认私下沟通方式。

每个 PR 聚焦一个问题，附复现用例、修改前后差异和测试结果。页面改动可附合成演示截图。

### 数据与页面约定

- [Claude Code](planwatch/claude.py) 和 [Codex](planwatch/codex.py) 读取 JSONL，[OpenCode](planwatch/opencode.py) 只读访问 SQLite。各适配器按会话内时间顺序产出 [Turn](planwatch/records.py)。一次真实用户输入算一轮，工具返回和子代理消息不另起一轮。
- [analyze.py](planwatch/analyze.py) 按客户端、模型和推理档位分组。日期取用户发起该轮时在指定时区的日期，默认时区为 `Asia/Shanghai`。`--until` 包含截止日。答复后 60 分钟内的下一条同会话用户消息计入原轮次，跨日或换模型也一样。
- 区间指标先分别累加分子和分母再相除。疑似纠正率的分母是短时追问数。分母为零时显示“—”。
- [render.py](planwatch/render.py) 将 `dashboard` 和 `deck` 各自的 HTML、CSS、JS 与共享资源打包成独立页面。用 `textContent` 显示会话文本。改动后重新生成报告，断网打开终端打印的文件，验证中英文切换和交互。默认汇总报告不得包含对话原文。

## Reproducing issues and contributing changes

Include the PlanWatch and client versions, OS, time zone, expected behavior and actual counts in the issue. Build a small fixture from scratch using [tests](tests) as a guide. For example, a user asks at 23:50, gets an answer at 23:55, then replies “still broken” at 00:05 in the same session. Count one follow-up and one suspected correction on the earlier day.

**Keep real logs, databases, credentials, private reports and screenshots of conversations out of public issues.** For a privacy bug, use invented text and point out where it appears. If you cannot reproduce the problem safely, name only the affected feature and ask a maintainer for a private channel.

Keep each pull request focused on one change. Include a regression test, the before/after behavior and test results. For UI changes, screenshots from the synthetic demo are welcome.

### Data and offline pages

- [Claude Code](planwatch/claude.py) and [Codex](planwatch/codex.py) read JSONL. [OpenCode](planwatch/opencode.py) opens SQLite read-only. Each adapter yields [Turn](planwatch/records.py) objects in chronological order within a session. A real user message starts a turn. Tool results and subagent messages do not.
- [analyze.py](planwatch/analyze.py) groups by client, model and reasoning effort. Use the date of the opening user message in the selected time zone (default `Asia/Shanghai`). The `--until` date is inclusive. The next user input in the same session within 60 minutes of an answer counts toward the original turn, even across midnight or a model switch.
- Sum numerators and denominators separately before dividing. Suspected correction rate uses short-term follow-ups as its denominator. Display “—” when the denominator is zero.
- [render.py](planwatch/render.py) bundles each page’s HTML, CSS and JS with shared assets into standalone `dashboard` and `deck` pages. Render conversation text with `textContent`. Regenerate the report, open the printed path offline and test both languages and controls. Keep conversation text out of default aggregate reports.

## 浏览器回归 · Browser tests

在仓库根目录使用 Node.js 22。下面的命令在项目外安装测试工具，不影响报告离线运行。

From the repository root, use Node.js 22. This setup installs browser tooling outside the project. Reports remain offline.

```sh
ui=$(mktemp -d)
npm install --prefix "$ui" --no-save --ignore-scripts playwright-core@1.61.1
export NODE_PATH="$ui/node_modules"
node "$NODE_PATH/playwright-core/cli.js" install --only-shell chromium
node tests/browser.mjs
```

脚本在临时目录生成合成记录，核对图表和 CSV 计数，验证切换语言、窄屏、暗色、隐私与新旧回答的两种排列。

The script generates synthetic data in a temporary directory and checks charts, CSV counts, language, narrow screens, dark mode, privacy and both answer orders.
