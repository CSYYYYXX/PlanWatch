"""A night shift straddles the inclusive local cutoff for both scan and replay."""
import contextlib
import io
import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from planwatch.cli import parser, run


class CutoffTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def run_cli(self, command, client, end):
        src = self.root/client
        dst = self.root/f'{client}-{command}-{end}.out'
        flags = ['--json'] if command == 'scan' else []
        args = parser().parse_args([command, '--'+client, str(src), '--tz', 'Asia/Shanghai',
                                    '--until', end, '-o', str(dst), *flags])
        with contextlib.redirect_stdout(io.StringIO()):
            run(args)
        return dst.read_text(encoding='utf-8')

    def check_history(self, client):
        first = json.loads(self.run_cli('scan', client, '2026-06-30'))
        self.assertEqual(sum(g['turns'] for g in first['groups']), 1)
        self.assertEqual(first['groups'][0]['periods']['7']['now']['metrics'][3], [0,0])
        with self.assertRaises(ValueError):
            self.run_cli('replay', client, '2026-06-30')
        full = json.loads(self.run_cli('scan', client, '2026-07-01'))
        self.assertEqual(sum(g['turns'] for g in full['groups']), 2)
        answered = next(g for g in full['groups'] if g['model']=='m')
        self.assertEqual(answered['periods']['7']['points'][-2]['metrics'][0], [1,1])
        self.assertIn('late-answer', self.run_cli('replay', client, '2026-07-01'))

    def test_jsonl_clients(self):
        times = ['2026-06-30T15:55:00Z','2026-06-30T16:00:00Z','2026-06-30T16:05:00Z']
        for client in ['claude','codex']:
            with self.subTest(client=client):
                records = []
                if client == 'codex':
                    records.append(dict(timestamp=times[0],type='turn_context',payload={'model':'m'}))
                for stamp,role,body in zip(times,['user','assistant','user'],['question','late-answer','还是不对']):
                    message = dict(role=role,content=body,model='m',type='message')
                    row = dict(type=role,message=message) if client=='claude' else dict(type='response_item',payload=message)
                    records.append(dict(timestamp=stamp,**row))
                (self.root/client).write_text('\n'.join(map(json.dumps,records)), encoding='utf-8')
                self.check_history(client)

    def test_opencode_answer_started_before_cutoff(self):
        with closing(sqlite3.connect(self.root/'opencode')) as db:
            db.executescript("""
                CREATE TABLE session_v2(id,parent_id);
                CREATE TABLE session_message(id,session_id,type,seq,time_created,time_updated,data);
                CREATE TABLE session_part(message_id,ordinal,type,data);
                INSERT INTO session_v2 VALUES ('s',NULL);
                INSERT INTO session_message VALUES
                    ('u','s','user',1,1782834900000,1782834900000,'{"text":"question"}'),
                    ('a','s','assistant',2,1782834960000,1782835200000,'{"model":{"id":"m"}}'),
                    ('r','s','user',3,1782835500000,1782835500000,'{"text":"还是不对"}');
                INSERT INTO session_part VALUES ('a',0,'text','{"text":"late-answer"}');
            """)
        self.check_history('opencode')
