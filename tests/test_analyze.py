import unittest
from datetime import date, datetime, timezone, timedelta
from zoneinfo import ZoneInfo
from planwatch.analyze import build, collect, corrected
from planwatch.records import Turn, parse_time


class AnalyzeTests(unittest.TestCase):
    def test_markers(self):
        for s in ['还是不对', '你根本没跑测试', '你理解反了', 'You missed the last constraint', 'Still broken']:
            self.assertTrue(corrected(s), s)
        for s in ['继续', '谢谢', 'Now implement tests', '> 你理解反了', '\x60\x60\x60\nstill broken\n\x60\x60\x60', '这个 bug 怎么修复']:
            self.assertFalse(corrected(s), s)

    def test_attribution(self):
        t = parse_time('2025-05-01T15:55:00Z')
        tz = ZoneInfo('Asia/Shanghai')
        turns = [
            Turn('a', t, 'x', 'fix', 'high', 3, 2, True, t+timedelta(minutes=2)),
            Turn('b', t, 'x', '不对', 'high', 1, 0, True, t),
            Turn('a', t+timedelta(minutes=8), 'y', '你看错了', 'high', answered=True, end=t+timedelta(minutes=9)),
            Turn('b', t+timedelta(minutes=61), 'x', '还是错了', 'high'),
            Turn('a', t+timedelta(minutes=69), 'y', '好的', 'low'),
        ]
        groups = collect([('client', turns)], tz)
        self.assertEqual(len(groups), 3)
        report = build(groups, date(2025,5,8))
        period = report[0]['periods']['7']
        self.assertEqual(period['before']['metrics'], [[1,1],[1,2],[4,2],[1,2]])
        self.assertEqual(period['now']['metrics'], [[0,0]]*4)
        self.assertEqual(period['now']['turns'], 1)
        self.assertEqual(groups[('client','y','high')][date(2025,5,2)]['replies'], 1)
        self.assertEqual(len(period['points']), 14)
        self.assertEqual(len(report[0]['periods']['90']['points']), 36)
        ended = collect([('client',turns)],tz,date(2025,5,1))
        self.assertEqual(build(ended)[0]['periods']['7']['now']['metrics'][0],[0,0])

    def test_incomplete_and_no_data(self):
        t = datetime.now(timezone.utc)
        turns = [Turn('a',t,'m','x',answered=True), Turn('a',t,'m','ok'), Turn('a',t,'m','不对')]
        group = build(collect([('c', turns)], timezone.utc))[0]
        self.assertEqual(group['periods']['14']['now']['metrics'][0], [0,1])
        with self.assertRaises(ValueError):
            build({})

    def test_active_days_weighting_and_private_cases(self):
        t = parse_time('2026-01-01T01:00:00Z')
        turns = []
        for n in (0, 9, 55):
            at = t+timedelta(days=n)
            turns += [Turn(str(n), at, 'm', 'example', tools=2, answered=True, answer='old'),
                      Turn(str(n), at+timedelta(seconds=10), 'm', '不对' if n else '好的', tools=n)]
        cases = {}
        groups = collect([('c',turns)],timezone.utc,cases=cases)
        self.assertNotIn('cases', build(groups)[0])
        report = build(groups, cases=cases)[0]
        w = report['periods']['active']
        self.assertEqual((w['split'], len(w['points'])), (1,3))
        self.assertEqual(w['before']['metrics'][0], [0,1])
        self.assertEqual(w['now']['metrics'][0], [2,2])
        self.assertEqual(w['now']['metrics'][2], [68,4])
        self.assertEqual(report['cases'][0], dict(date='2026-02-25', prompt='example', answer='old', reply='不对'))
