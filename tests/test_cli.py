import contextlib
import io
import json
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from planwatch.cli import main, parser, run


def fake_history():
    records = []
    for i in range(5):
        def add(day, role, content):
            records.append(dict(sessionId=f'session-{i}', type=role,
                                timestamp=f'2026-02-0{i+1}T12:0{day}:00Z',
                                message=dict(content=content, model='mock-model')))
        add(0, 'user', f'private-prompt-{i} </script><img src=x onerror=alert(1)>')
        if i == 0:
            add(1, 'assistant', [{'type':'tool_use','id':'cmd-1'}])
        if i == 1:
            records[-1]['message']['content'] = [{'type':'image'}, {'type':'text','text':'has-image'}]
        add(2, 'assistant', f'private-answer-{i}')
        add(3, 'user', '还是不对，然后呢？' if i in (2,3) else '好')
        add(4, 'assistant', 'must-not-be-a-first-prompt')
    return '\n'.join(json.dumps(r) for r in records)


class CliTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dir = Path(temp.name)
        self.source = self.dir/'logs.jsonl'
        self.source.write_text(fake_history(),encoding='utf-8')

    def invoke(self, action, *args, name='index.html'):
        dst = self.dir/name
        parsed = parser().parse_args([action, '--claude', str(self.source), '-o', str(dst), *args])
        with contextlib.redirect_stdout(io.StringIO()) as stdout:
            run(parsed)
        self.stdout = stdout.getvalue()
        self.assertEqual(self.stdout.splitlines()[-1], str(dst.resolve()))
        if os.name == 'posix':
            self.assertEqual(dst.stat().st_mode & 0o077, 0)
        return dst.read_text(encoding='utf-8')

    def payload(self, page):
        return json.loads(re.search(r'id="payload">(.*?)</script>', page, re.S).group(1))

    def test_no_leak_and_no_overwrite(self):
        html = self.invoke('scan')
        raw = self.invoke('scan','--json',name='test.json')
        self.assertEqual(self.payload(html),json.loads(raw))
        for needle in ('private-prompt-', 'private-answer-', 'session-0', str(self.dir), '还是不对，然后呢'):
            self.assertNotIn(needle, html)
        with self.assertRaises(FileExistsError):
            self.invoke('replay')
        self.assertEqual(html, (self.dir/'index.html').read_text(encoding='utf-8'))

    def test_case_contents_escaped(self):
        html = self.invoke('scan','--include-cases')
        self.assertNotIn('</script><img', html)
        g = self.payload(html)['groups'][0]
        self.assertEqual(len(g['cases']), 2)
        self.assertIn('</script><img', g['cases'][0]['prompt'])
        self.assertEqual(g['cases'][0]['answer'],'private-answer-3')

    def test_replay_sampling(self):
        html = self.invoke('replay')
        self.assertNotIn('</script><img', html)
        items = self.payload(html)['items']
        self.assertEqual(sorted(x['answer'] for x in items), [f'private-answer-{i}' for i in (2,3,4)])
        page = self.invoke('replay','--include-tools','--until','2026-02-02',name='with.html')
        self.assertEqual(self.payload(page)['items'][0]['tools'], 1)
        for flag in ('--model','--effort'):
            with self.assertRaises(ValueError):
                self.invoke('replay',flag,'none')
        args = ('--count','2','--seed','6')
        a = self.invoke('replay',*args,name='a.html')
        b = self.invoke('replay',*args,name='b.html')
        self.assertEqual(a,b)
        self.assertEqual(len(self.payload(a)['items']), 2)

    def test_no_implicit_private_replay(self):
        with self.assertRaises(ValueError):
            run(parser().parse_args(['replay']))
        with self.assertRaises(ValueError):
            self.invoke('replay','--count','0')
        with self.assertRaises(ValueError):
            self.invoke('scan','--until','2025-01-01')

    def test_summary_counts_and_privacy(self):
        self.invoke('scan', '--include-cases')
        out = self.stdout
        self.assertIn('Claude Code / mock-model / 档位未记录', out)
        self.assertIn('2026-02-01 至 2026-02-02', out)
        self.assertIn('2026-02-03 至 2026-02-05', out)
        for label, old, new in (
            ('疑似纠正率', '0.0% (0/2)', '66.7% (2/3)'),
            ('工具报错轮占比', '0.0% (0/1)', '— (0/0)'),
            ('每轮工具调用', '1.0次 (1/1)', '— (0/0)'),
            ('短时追问率', '50.0% (2/4)', '50.0% (3/6)'),
        ):
            line = next(s for s in out.splitlines() if s.startswith(label))
            self.assertIn(old, line)
            self.assertIn(new, line)
        self.assertIn('+66.7 个百分点', out)
        self.assertIn('请勿公开', out)
        for private in ('private-prompt-', 'private-answer-', 'session-0', '还是不对，然后呢'):
            self.assertNotIn(private, out)

    def test_one_day_and_fixed_windows(self):
        self.invoke('scan', '--until', '2026-02-01')
        self.assertIn('无记录', self.stdout)
        self.assertIn('暂时无法比较', self.stdout)
        self.invoke('scan', '--days', '7', '--json', name='weeks.json')
        self.assertIn('2026-01-23 至 2026-01-29', self.stdout)
        self.assertIn('2026-01-30 至 2026-02-05', self.stdout)

    def test_demo_is_identified_in_terminal(self):
        dst = self.dir/'demo.json'
        with contextlib.redirect_stdout(io.StringIO()) as out:
            run(parser().parse_args(['demo', '--json', '-o', str(dst)]))
        data = json.loads(dst.read_text(encoding='utf-8'))
        self.assertTrue(data['demo'])
        self.assertTrue(all(g['client'] == 'OpenCode' for g in data['groups']))
        self.assertIn('模拟数据', out.getvalue())
        self.assertIn('OpenCode / ', out.getvalue())
        self.assertEqual(out.getvalue().splitlines()[-1], str(dst.resolve()))

    def test_scan_diagnostics(self):
        dst = self.dir/'invalid.html'

        def failure(*flags):
            args = ['planwatch', 'scan', *map(str, flags), '-o', str(dst)]
            with patch('sys.argv', args), contextlib.redirect_stderr(io.StringIO()) as err:
                with self.assertRaises(SystemExit) as exit_status:
                    main()
            self.assertEqual(exit_status.exception.code, 2)
            self.assertFalse(dst.exists())
            return err.getvalue()

        empty = self.dir/'empty'
        empty.mkdir()
        self.assertIn('JSONL', failure('--claude', empty))
        self.assertIn('SQLite', failure('--opencode', empty))
        self.assertIn('找不到', failure('--codex', empty/'missing'))
        self.assertIn('--until 2025-01-01', failure('--claude', self.source, '--until', '2025-01-01'))
        with patch('planwatch.cli.os.access', return_value=False):
            self.assertIn('权限读取', failure('--claude', empty))
        with patch('planwatch.cli.save', side_effect=PermissionError):
            self.assertIn('权限写入', failure('--claude', self.source))
        self.source.write_text('{broken', encoding='utf-8')
        self.assertIn('1 条坏记录', failure('--claude', self.source))
