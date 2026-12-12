<p align="center">
  <img src="docs/wordmark.svg" width="100%" alt="PlanWatch">
</p>

<p align="center"><strong>Are you correcting your coding assistant more often?</strong></p>
<p align="center">
  English · <a href="README.zh-CN.md">简体中文</a> &nbsp; | &nbsp;
  <a href="#quick-start">Quick start</a> · <a href="#replay-an-old-task">Replay</a> · <a href="#metrics">Metrics</a> · <a href="LICENSE">MIT</a>
</p>

PlanWatch compares two periods of your **Claude Code, Codex or OpenCode** history. See when you started saying “still broken” more often, inspect the conversations behind a spike, then try the same tasks again.

Everything runs locally with Python 3.10+ and the standard library. Each report is a single offline HTML file. No API key, server or model calls.

![PlanWatch dashboard comparing correction signals over two 14-day periods](docs/overview-en.png)

*The screenshots use synthetic conversations and fictional model names.*

Both periods had **287 follow-ups**. The number that sounded like corrections rose from **33 to 71** (11.5% to 24.7%). Tool errors also became more common. Where would you look first? On June 28, **9 of 16** follow-ups matched a correction phrase. Those nine exchanges are a good place to start.

## Quick start

Try the dashboard without reading any of your chats.

```sh
git clone https://github.com/CSYYYYXX/PlanWatch.git
cd PlanWatch
python3 -m planwatch demo
```

Open the HTML path printed on the last line. The terminal summary is in Chinese. Click **EN** at the top right of the report for English.

To compare two consecutive 14-day periods in your own history, run this on the machine where you use your coding assistant.

```sh
python3 -m planwatch scan --days 14
```

Select a model, then click a metric row. The solid line shows the current period and the dashed line shows the previous one. Hover, tap or use the arrow keys to see the dates and counts. **Export CSV** saves the selected comparison.

<details>
<summary><strong>Choose a client, date range or output format</strong></summary>

By default, `scan` looks in all three locations below. If you specify paths, it reads only those sources.

```sh
python3 -m planwatch scan --codex ~/.codex/sessions --days 30
python3 -m planwatch scan --claude ~/.claude/projects --until 2026-06-30 --tz Europe/London
python3 -m planwatch scan --opencode ~/.local/share/opencode/opencode.db --json -o reports/counts.json
```

Claude Code and Codex accept a JSONL file or directory. PlanWatch opens OpenCode SQLite databases read-only. It supports legacy and v2 schemas and stops if both contain main-session messages.

- **All** is the default for `scan`. It splits active dates in half, giving the later period the extra day if the count is odd.
- **7D, 14D, 30D and 90D** compare adjacent calendar windows of equal length. The chart aligns days by position and groups the 90-day view into five-day intervals. `--days` sets the initial view.
- Each group ends on its last recorded date. `--until` sets a shared inclusive cutoff. The default time zone is `Asia/Shanghai`.

Reports go to `reports/`. Use `-o` to choose a file. Existing files are never overwritten. To run `planwatch scan` from any directory, install with `python3 -m pip install .` inside a virtual environment. Install `tzdata` there if your system lacks IANA time zone data.

</details>

## Replay an old task

If your coding plan feels worse, try a task you already know it could solve. Use the same tests for both answers. For instance, a function that removes duplicates must also preserve the order of the first occurrence. Sorting the result fails that requirement.

> [!IMPORTANT]
> Both commands below put **conversation text** in the HTML file. Keep these reports private. A regular `scan` or `scan --json` includes dates, client, model, reasoning effort, time zone and aggregate counts. It omits chat text, session IDs and project paths.

```sh
python3 -m planwatch scan --claude ~/.claude/projects --include-cases
python3 -m planwatch replay --codex ~/.codex/sessions --count 10 --seed 42
```

**Inspect a spike.** `--include-cases` shows the prompt, answer and follow-up behind each match. Check whether you were correcting the assistant or describing a problem that was already there.

**Retest a sample.** `replay` samples first turns from one client's main sessions. It skips missing answers, known attachments and tool calls by default. Narrow the sample with `--model`, `--effort` or `--until`. Use `--include-tools` only when you can recreate the workspace.

1. Check the prompt for sensitive details, send it to the assistant yourself and paste its new answer into the page. PlanWatch never executes historical commands.
2. Grade the two answers in randomized order. The page reveals which was the original after you score them. Skip tasks you cannot reproduce.
3. Compare **regressions** (only the original passed) with **gains** (only the new answer passed). Pass rates use scored pairs only. Export before refreshing. The CSV contains just task numbers, skip flags and pass results.

![The original Python solution preserves input order. The new solution sorts the IDs and fails the task.](docs/replay-en.png)

## Metrics

PlanWatch groups turns by **client, model and reasoning effort**. A user message starts a turn. If the next user message in the same session arrives within 60 minutes of the answer, it counts as a follow-up. It belongs to the original prompt date and answering model, even across midnight or a model switch. A manual cutoff excludes later answers and follow-ups.

| Metric | What counts | Divided by |
| :--- | :--- | :--- |
| Correction signals | Follow-ups matching a correction phrase | Follow-ups |
| Turns with tool errors | Turns with at least one recorded tool error | Turns using tools |
| Calls per tool turn | Total tool calls | Turns using tools |
| Follow-up rate | Turns with a follow-up | Turns with a recorded answer |

The [matching rules](planwatch/analyze.py) strip fenced code and quoted lines, then check the first 240 characters for English or Chinese phrases such as “still broken” and “还是不对”. Each rate uses totals over the whole period. A dash means the denominator was zero.

**Can this tell me if my provider switched models?** No. The logs lack a reliable subscription ID. Scan plans separately if they share a client, model name and effort level. Harder tasks, new permissions and intentionally failing tests can all change these numbers. Replaying a familiar task helps you check which changes actually affected your work.

## Contributing

[![CI](https://github.com/CSYYYYXX/PlanWatch/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/CSYYYYXX/PlanWatch/actions/workflows/ci.yml)

Found a missed correction or a log format we don't handle? A short, invented conversation makes a useful regression test. Please keep real transcripts out of issues.

```sh
python3 -m unittest discover -s tests -v
```

See the [contributing guide](CONTRIBUTING.md) for client adapters and browser tests. Released under the [MIT license](LICENSE).
