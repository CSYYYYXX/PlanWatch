<p align="center">
  <img src="docs/wordmark.svg" width="100%" alt="PlanWatch">
</p>

<p align="center"><strong>最近用编程助手，你是不是越来越常说“还是不对”？</strong></p>
<p align="center">
  <a href="README.md">English</a> · 简体中文 &nbsp; | &nbsp;
  <a href="#快速开始">快速开始</a> · <a href="#旧题重测">旧题重测</a> · <a href="#指标怎么算">指标怎么算</a> · <a href="LICENSE">MIT</a>
</p>

PlanWatch 对比两个时期的 **Claude Code、Codex 或 OpenCode** 聊天记录。你可以看从哪天开始需要反复纠正，翻出当天的对话，再挑几道以前做对的题，看看现在还能不能做对。

只需 Python 3.10+ 和标准库。分析在本机完成，每份报告都是一个能离线打开的 HTML 文件。无需 API 密钥或后台服务，程序也不会调用模型。

![PlanWatch 在同一张图上对比相邻两个 14 天的疑似纠正率](docs/overview.png)

*文中截图使用合成对话和虚构模型名。*

两期都追问了 **287 次**，其中带有纠正措辞的从 **33 次增至 71 次**，占比从 11.5% 升到 24.7%。工具报错也变多了。要从哪里查起？看 6 月 28 日那个尖峰，当天 16 次追问里有 **9 次**命中。可以先翻这 9 轮对话。

## 快速开始

先试试仪表盘。这一步不会读取你的聊天记录。

```sh
git clone https://github.com/CSYYYYXX/PlanWatch.git
cd PlanWatch
python3 -m planwatch demo
```

用浏览器打开终端最后一行给出的 HTML 文件。页面默认中文，点右上角 **EN** 可切换到英文。

想对比自己相邻两个 14 天的记录，在平时用编程助手的机器上运行下面这条命令。

```sh
python3 -m planwatch scan --days 14
```

点模型名切换分组，点表格行切换指标。实线是本期，虚线是上期。悬停、点按或用方向键查看两期对应的日期和原始计数。右上角的 **导出 CSV** 会保存当前对比。

<details>
<summary><strong>指定客户端、日期或输出格式</strong></summary>

默认情况下，`scan` 会查找下面三个位置。手动指定路径后，只读取选中的来源。

```sh
python3 -m planwatch scan --codex ~/.codex/sessions --days 30
python3 -m planwatch scan --claude ~/.claude/projects --until 2026-06-30 --tz Europe/London
python3 -m planwatch scan --opencode ~/.local/share/opencode/opencode.db --json -o reports/counts.json
```

Claude Code 和 Codex 接受目录或单个 JSONL 文件。OpenCode 以只读方式打开 SQLite，支持旧版和 v2 表结构。若两套表都有主会话消息，程序会报错，避免混算。

- **全部**是 `scan` 的默认视图。按有记录的日期对半分，天数为奇数时，多出的一天归本期。
- **7、14、30、90 天**比较相邻两个等长的自然日区间。图表按两段时间内的相同位置对齐，90 天视图每 5 天汇总一次。`--days` 决定初始视图。
- **截止日**默认为各组最后记录日。用 `--until` 统一截止日，包含当天。默认时区为 `Asia/Shanghai`。

报告默认写入 `reports/`。可用 `-o` 指定新文件名，已有文件不会被覆盖。想在任意目录使用，可在虚拟环境中执行 `python3 -m pip install .`，之后直接运行 `planwatch scan`。如果系统缺少 IANA 时区数据，可在同一环境安装 `tzdata`。

</details>

## 旧题重测

怀疑自己的 Coding Plan 变差了？挑一道以前答对的题，用同一套标准验收新旧回答。比如，给整数列表去重时还要保留首次出现的顺序。只检查有没有重复，可能会放过一份打乱了顺序的答案。

> [!IMPORTANT]
> 下面两条命令都会把**聊天原文**写入 HTML 文件，请勿公开。普通 `scan` 和 `scan --json` 只保留日期、客户端、模型、推理档位、时区和汇总计数，不含聊天正文、会话 ID 或项目路径。

```sh
python3 -m planwatch scan --claude ~/.claude/projects --include-cases
python3 -m planwatch replay --codex ~/.codex/sessions --count 10 --seed 42
```

**回看异常日期。** `--include-cases` 会列出命中的提问、回答和后续输入。读一遍原话，就能分清当时是在纠正助手，还是在描述原本就存在的问题。

**抽取旧题。** `replay` 从一个指定来源抽取主会话的首轮问答，默认排除缺答复、带已知附件或调用过工具的题。可用 `--model`、`--effort` 或 `--until` 限制范围。能还原当时的工作区时，再加 `--include-tools`。

1. 检查题目里有没有敏感内容，自行发给待测助手，把新回答粘回页面。PlanWatch 不会执行历史命令。
2. 页面随机排列两份回答。按同一套标准分别判断是否通过，评分后再看哪份是原回答。无法还原条件的题可以跳过。
3. 对比**退步**（仅旧回答通过）与**改善**（仅新回答通过）的题数。通过率只统计已评分的题。刷新前请导出 CSV，文件只含题号、跳过标记和两次通过情况。

![两份 Python 去重答案并排显示，评分前隐藏新旧来源](docs/replay.png)

## 指标怎么算

PlanWatch 按**客户端、模型和推理档位**分组。一次用户输入算一轮。助手答复后 60 分钟内，同一会话的下一条用户输入算一次短时追问。即使跨日或中途切换模型，追问仍归到原先的发问日期和回答模型。手动指定截止日后，次日零点起的答复与追问都不计入。

| 指标 | 分子 | 分母 |
| :--- | :--- | :--- |
| 疑似纠正率 | 命中纠正措辞的短时追问 | 短时追问 |
| 工具报错轮占比 | 至少有一次可识别工具错误的轮次 | 调用过工具的轮次 |
| 每轮工具调用 | 工具调用总数 | 调用过工具的轮次 |
| 短时追问率 | 有短时追问的轮次 | 有可识别答复的轮次 |

[匹配规则](planwatch/analyze.py)会去掉围栏代码和引用行，再检查前 240 个字符内的中英文措辞，如“还是不对”和“still broken”。每项指标用整个区间的累计分子除以累计分母，分母为零时显示横线。

**能看出服务商偷偷换了模型吗？** 仅凭这些记录无法判断。日志里缺少可靠的套餐标识，如果几条订阅共用相同的客户端、模型名和推理档位，请分开扫描。任务变难、权限变化、主动运行预期会失败的测试，都可能影响曲线。把旧题拿出来再做一遍，更容易发现哪些变化真的影响了工作。

## 参与开发

[![CI](https://github.com/CSYYYYXX/PlanWatch/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/CSYYYYXX/PlanWatch/actions/workflows/ci.yml)

发现了漏判的纠正措辞，或者暂不支持的日志格式？欢迎用一小段虚构对话写成回归测试。请勿在公开 issue 里贴真实记录。

```sh
python3 -m unittest discover -s tests -v
```

客户端适配器和浏览器测试见[贡献指南](CONTRIBUTING.md)。项目采用 [MIT 许可证](LICENSE)。
