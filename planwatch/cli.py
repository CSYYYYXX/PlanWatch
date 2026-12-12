"""Command line entry point."""
import argparse
import json
import os
import sqlite3
import sys
from dataclasses import asdict
from datetime import date, datetime, time
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from . import __version__, analyze, claude, codex, demo, opencode, replay
from .records import Stats
from .render import page, save


SOURCES = {
    'claude': ('Claude Code', claude.read, '.claude/projects'),
    'codex': ('Codex', codex.read, '.codex/sessions'),
    'opencode': ('OpenCode', opencode.read, '.local/share/opencode/opencode.db'),
}


def parser():
    actions = {
        'scan': '比较两段历史记录。默认自动查找本机日志，只保存汇总数据。',
        'demo': '用模拟数据体验报告，无需聊天记录。',
        'replay': '从一个指定来源抽取首轮问答。题单含原文，请勿公开。',
    }
    root = argparse.ArgumentParser(
        prog='planwatch', description='离线对比编程助手的历史表现，生成可直接打开的 HTML 报告。',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog='快速开始\n  planwatch demo\n  planwatch scan\n'
               '  planwatch scan --codex ~/.codex/sessions --days 14\n'
               '  planwatch replay --claude ~/.claude/projects --count 5\n\n'
               '运行 planwatch scan --help 查看数据源和日期选项。输出的最后一行是文件绝对路径。',
    )
    root.add_argument('--version', action='version', version=__version__, help='显示版本号')
    commands = root.add_subparsers(dest='action', required=True)
    for key, label in actions.items():
        cmd = commands.add_parser(key, help=label, description=label)
        cmd.add_argument('-o', '--out', type=Path, metavar='FILE', help='新建文件，默认写入 reports/，已有文件不会被覆盖')
        cmd.add_argument('--tz', default='Asia/Shanghai', help='按此时区划分日期，默认 Asia/Shanghai')
        if key != 'demo':
            for flag, (client, _, path) in SOURCES.items():
                kind = 'SQLite 文件' if flag == 'opencode' else 'JSONL 文件或目录'
                cmd.add_argument('--'+flag, type=Path, metavar='PATH', help=f'{client} {kind}，常见位置 ~/{path}')
            cmd.add_argument('--until', type=date.fromisoformat, metavar='YYYY-MM-DD', help='仅使用这一天及以前的记录')
        if key == 'replay':
            cmd.add_argument('--count', type=int, default=10, help='最多抽取的首轮问答数，默认 10')
            cmd.add_argument('--seed', type=int, default=42, help='固定抽样随机种子，默认 42')
            cmd.add_argument('--model', help='日志中的完整模型名')
            cmd.add_argument('--effort', help='日志中的推理档位')
            cmd.add_argument('--include-tools', action='store_true', help='也抽取依赖工具的首轮问答')
        else:
            default = '前后各 14 天' if key == 'demo' else '按活跃日对半比较'
            cmd.add_argument('--days', type=int, choices=(7, 14, 30, 90), help=f'每段自然日数，默认{default}')
            modes = cmd.add_mutually_exclusive_group()
            modes.add_argument('--json', action='store_true', help='将聚合数据保存为 JSON 文件')
            if key == 'scan':
                modes.add_argument('--include-cases', action='store_true', help='在 HTML 中附上疑似纠正案例原文，请勿公开')
    return root


def inputs(args, stats, tz):
    selected = {k: getattr(args, k).expanduser() for k in SOURCES if getattr(args, k)}
    if args.action == 'replay' and len(selected) != 1:
        raise ValueError('重测题单包含聊天原文，请指定 --claude、--codex 或 --opencode 中的一项。')
    if not selected:
        selected = {k: Path.home()/p for k, (_, _, p) in SOURCES.items() if (Path.home()/p).exists()}
    if not selected:
        raise ValueError('没有发现日志，请指定 --claude、--codex 或 --opencode。可先运行 planwatch demo。')
    for path in selected.values():
        # Path.rglob can silently omit a directory without list or search permission.
        mode = os.R_OK | os.X_OK if path.is_dir() else os.R_OK
        if path.exists() and not os.access(path, mode):
            raise PermissionError(path)
    # Clip events before assembling turns, including tool results and late answers.
    cutoff = datetime.combine(args.until, time.max, tz) if args.until else None
    return [(SOURCES[k][0], SOURCES[k][1](p, stats, cutoff=cutoff)) for k, p in selected.items()]


def summary(data):
    """Show the dashboard's initial group using its existing counts and date ranges."""
    groups = data['groups']
    first = groups[0]
    period = first['periods'][str(data['days'])]
    before, now = period['before'], period['now']
    title = f"{sum(g['turns'] for g in groups)} 轮 · {len(groups)} 组"
    print(('模拟数据 · ' if data['demo'] else '') + title)
    mode = '按活跃日分半' if data['days'] == 'active' else f"前后各 {data['days']} 天"
    name = ' / '.join((first['client'], first['model'], first['effort'] or '档位未记录'))
    prefix = '首组  ' if len(groups) > 1 else ''
    print(prefix + ''.join(c for c in name if c.isprintable()) + ' · ' + mode)
    for label, part in [('前段', before), ('后段', now)]:
        dates = f"{part['start']} 至 {part['end']}" if part['start'] else '无记录'
        print(f"{label}  {dates} · {part['active']} 个活跃日 · {part['turns']} 轮")

    for metric, old, new in zip(data['metrics'], before['metrics'], now['metrics']):
        label, unit = metric[2:4]
        scale = 100 if unit == '%' else 1
        values = [n / d * scale if d else None for n, d in (old, new)]
        cells = []
        for value, (num, den) in zip(values, (old, new)):
            shown = '—' if value is None else f'{value:.1f}{unit}'
            cell = f'{shown} ({num}/{den})'
            cells.append(cell.rjust(18 - cell.count('次')))
        change = '—'
        if None not in values:
            diff = values[1] - values[0]
            suffix = ' 个百分点' if unit == '%' else ' 次'
            change = '持平' if abs(diff) < 0.05 else f'{diff:+.1f}{suffix}'
        print(f"{label.ljust(7, '　')}  {cells[0]}  →  {cells[1]}  {change}")
    if not before['turns'] or not now['turns']:
        print('有一段没有记录，暂时无法比较。')
    elif any(0 < d < 10 for part in (before, now) for _, d in part['metrics']):
        print('部分指标的分母不足 10，变化仅供参考。')


def run(args):
    try:
        tz = ZoneInfo(args.tz)
    except ZoneInfoNotFoundError as error:
        raise ValueError(f'找不到时区 {args.tz}，请检查 --tz 或系统时区数据。') from error
    stats = Stats()
    private = args.action == 'replay' or getattr(args, 'include_cases', False)
    if args.action == 'replay':
        if args.count <= 0:
            raise ValueError('--count 必须大于 0')
        name, turns = inputs(args, stats, tz)[0]
        items = replay.sample(turns, args, tz)
        text = page('deck.html', dict(client=name, items=items))
    else:
        fake = args.action == 'demo'
        sources = [('OpenCode', demo.sample(tz))] if fake else inputs(args, stats, tz)
        until = getattr(args, 'until', None)
        cases = {} if private else None
        counts = analyze.collect(sources, tz, cases=cases)
        if not counts:
            if not stats.files:
                raise ValueError(f'目录中没有可读的主会话 JSONL 文件，已排除 {stats.skipped} 项。请检查日志目录。')
            hint = f'请检查 --until {until} 和日志格式。' if until else '请检查日志格式和数据源。'
            raise ValueError(f'读取 {stats.files} 个文件，跳过 {stats.malformed} 条坏记录，未找到用户轮次。{hint}')
        groups = analyze.build(counts, until, cases)
        data = dict(groups=groups, metrics=analyze.METRICS, days=args.days or (14 if fake else 'active'),
                    demo=fake, tz=args.tz, stats=asdict(stats))
        text = json.dumps(data, ensure_ascii=False) if args.json else page('dashboard.html', data)

    ext = 'json' if getattr(args, 'json', False) else 'html'
    prefix = ('PRIVATE-' if private else '') + args.action
    out = args.out or Path('reports') / f'{prefix}-{datetime.now():%Y%m%d-%H%M%S-%f}.{ext}'
    try:
        save(out.expanduser(), text)
    except PermissionError as error:
        raise ValueError(f'没有权限写入 {out}，请用 -o 指定可写目录下的新文件。') from error
    if stats.malformed:
        print(f'跳过 {stats.malformed} 条损坏或字段不完整的记录。', file=sys.stderr)
    if stats.files:
        excluded = f'，排除 {stats.skipped} 个文件或子会话' if stats.skipped else ''
        print(f'读取 {stats.files} 个文件{excluded}。')
    if args.action == 'replay':
        print(f'{len(items)} 题，文件含提示词和原回答。仅供自己离线使用，请勿公开。')
    else:
        summary(data)
        if private:
            print('私密报告含命中案例的聊天原文，请勿公开。')
    print(out.expanduser().resolve())


def main():
    p = parser()
    try:
        run(p.parse_args())
    except FileNotFoundError as error:
        p.error(f'找不到文件或目录 {error.filename or error}，请检查路径。')
    except IsADirectoryError as error:
        p.error(f'{error.filename or error} 是目录，--opencode 需要指定 SQLite 文件。')
    except FileExistsError as error:
        p.error(f'输出路径 {error.filename or error} 已存在，请用 -o 指定新文件。')
    except PermissionError as error:
        p.error(f'没有权限读取 {error.filename or error}，请检查目录访问权限和文件读取权限。')
    except (ValueError, OSError, sqlite3.Error) as error:
        p.error(str(error))
