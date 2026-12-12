import sqlite3
import unittest
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from planwatch import opencode
from planwatch.records import Stats, Turn

V2 = """
    CREATE TABLE session_v2(id, parent_id);
    CREATE TABLE session_message(id, session_id, type, seq, time_created, time_updated, data);
    CREATE TABLE session_part(message_id, ordinal, type, data);
"""
LEGACY = """
    CREATE TABLE session(id, parent_id);
    CREATE TABLE message(id, session_id, time_created, time_updated, data);
    CREATE TABLE part(id, message_id, time_created, data);
"""


class OpenCodeTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / 'OpenCode #1.db'
        self.stats = Stats()

    def test_v2_steps_children_and_synthetic(self):
        with closing(sqlite3.connect(self.path)) as db:
            db.executescript(V2 + """
                INSERT INTO session_v2 VALUES ('s', NULL), ('child','s');
                INSERT INTO session_message VALUES
                    ('z','s','user',1,1000,1000,'{"text":"fix this"}'),
                    ('a','s','assistant',2,1100,1200,'{"model":{"id":"coding","providerID":"p","variant":"high"}}'),
                    ('x','s','synthetic',3,1200,1200,'{"text":"auto"}'),
                    ('b','s','assistant',4,1300,1600,'{"time":{"completed":1500}}'),
                    ('u','s','user',5,2000,2000,'{"text":"new task"}'),
                    ('c','child','user',1,1000,1000,'{"text":"agent"}'),
                    ('d','child','assistant',2,1100,1300,'{}');
                INSERT INTO session_part VALUES
                    ('a',0,'tool','{"state":{"status":"error"}}'),
                    ('a',1,'tool','{"state":{"status":"completed"}}'),
                    ('b',0,'reasoning','{"text":"thoughts"}'),
                    ('b',1,'text','{"text":"fixed"}'),
                    ('d',0,'text','{"text":"sub"}');
            """)
        before = self.path.read_bytes()
        result = list(opencode.read(self.path, self.stats))
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(self.stats, Stats(files=1, skipped=1))
        self.assertEqual(result, [
            Turn('s', datetime.fromtimestamp(1, timezone.utc), 'p/coding', 'fix this',
                 'high', 2, 1, True, datetime.fromtimestamp(1.5, timezone.utc), 'fixed'),
            Turn('s', datetime.fromtimestamp(2, timezone.utc), 'unknown', 'new task'),
        ])

    def test_old_parts_and_invalid_json(self):
        with closing(sqlite3.connect(self.path)) as db:
            db.executescript(LEGACY + """
                INSERT INTO session VALUES ('s',NULL), ('t',NULL);
                INSERT INTO message VALUES
                    ('start','s',900,900,'{"role":"user"}'),
                    ('u','s',1000,1000,'{"role":"user","model":{"modelID":"x"},"variant":"medium","summary":{"title":"fix"}}'),
                    ('a','s',1100,1200,'{"role":"assistant","providerID":"p","modelID":"x"}'),
                    ('b','t',1400,1500,'{"role":"assistant","modelID":"other"}'),
                    ('bad','t',1600,1700,'not json');
                INSERT INTO part VALUES
                    ('1','start',900,'{"type":"text","synthetic":true,"text":"auto"}'),
                    ('2','u',1000,'{"type":"text","text":"fix"}'),
                    ('3','u',1000,'{"type":"text","ignored":true,"text":"hidden"}'),
                    ('4','u',1000,'{"type":"text","text":"tests"}'),
                    ('5','a',1100,'{"type":"tool","state":{"status":"error"}}'),
                    ('6','a',1200,'{"type":"text","text":"done"}'),
                    ('7','a',1200,'not json'),
                    ('8','b',1450,'{"type":"tool","state":{"status":"completed"}}');
            """)
        result = list(opencode.read(self.path, self.stats))
        self.assertEqual(self.stats, Stats(files=1, malformed=2))
        self.assertEqual(result, [
            Turn('s', datetime.fromtimestamp(1, timezone.utc), 'p/x', 'fix\ntests',
                 'medium', 1, 1, True, datetime.fromtimestamp(1.2, timezone.utc), 'done')
        ])

    def test_v2_autonomous_run_after_idle_has_no_user(self):
        with closing(sqlite3.connect(self.path)) as db:
            db.executescript(V2 + """
                INSERT INTO session_v2 VALUES ('s', NULL);
                INSERT INTO session_message VALUES
                    ('u','s','user',1,1000,1000,'{"text":"review"}'),
                    ('a','s','assistant',2,1100,1400,'{"model":{"id":"x"}}'),
                    ('i','s','idle',3,1500,1500,'{}'),
                    ('n','s','synthetic',4,1700,1700,'{"text":"automatic"}'),
                    ('b','s','assistant',5,1800,2000,'{"model":{"id":"other"}}');
                INSERT INTO session_part VALUES
                    ('a',0,'text','{"text":"done"}'),
                    ('b',0,'tool','{"state":{"status":"error"}}'),
                    ('b',1,'text','{"text":"automated reply"}');
            """)
        turn, = opencode.read(self.path, self.stats)
        self.assertEqual((turn.answer, turn.model, turn.tools, turn.errors), ('done', 'x', 0, 0))
        self.assertEqual(turn.end, datetime.fromtimestamp(1.4, timezone.utc))

    def test_progress_before_tool_is_not_an_answer(self):
        with closing(sqlite3.connect(self.path)) as db:
            db.executescript(V2 + """
                INSERT INTO session_v2 VALUES ('s', NULL);
                INSERT INTO session_message VALUES
                    ('u','s','user',1,1000,1000,'{"text":"fix this"}'),
                    ('p','s','assistant',2,1100,1200,'{}'),
                    ('a','s','assistant',3,1300,1400,'{}');
                INSERT INTO session_part VALUES
                    ('p',0,'text','{"text":"checking"}'),
                    ('a',0,'text','{"text":"running tests"}'),
                    ('a',1,'tool','{"state":{"status":"running"}}');
            """)
        turn, = opencode.read(self.path, self.stats)
        self.assertEqual(turn.tools, 1)
        self.assertEqual(turn.answer, '')
        self.assertFalse(turn.answered)
        self.assertIsNone(turn.end)

    def test_mixed_schemas_with_legacy_messages_and_v2_child(self):
        with closing(sqlite3.connect(self.path)) as db:
            db.executescript(V2 + LEGACY + """
                INSERT INTO session_v2 VALUES ('root',NULL),('sub','root');
                INSERT INTO session_message VALUES
                    ('x','sub','user',1,1000,1000,'{"text":"ignore this"}');
                INSERT INTO session VALUES ('old',NULL);
                INSERT INTO message VALUES ('u','old',1000,1000,'{"role":"user"}');
                INSERT INTO part VALUES
                    ('1','u',1000,'{"type":"text","text":"review this"}'),
                    ('2','u',1000,'{"type":"file","mime":"image/png"}');
            """)
        turn, = opencode.read(self.path, self.stats)
        self.assertEqual(turn.prompt, 'review this')
        self.assertTrue(turn.has_attachments)
        with closing(sqlite3.connect(self.path)) as db:
            db.executescript("""
                INSERT INTO session_message VALUES
                    ('y','root','user',1,1000,1000,'{"text":"review this"}');
            """)
        with self.assertRaisesRegex(ValueError, 'Both OpenCode schemas'):
            list(opencode.read(self.path, Stats()))

    def test_v2_files_with_empty_legacy_schema(self):
        with closing(sqlite3.connect(self.path)) as db:
            db.executescript(V2 + LEGACY + """
                INSERT INTO session_v2 VALUES ('root',NULL);
                INSERT INTO session_message VALUES
                    ('x','root','user',1,1000,1000,'{"text":"check this","files":[{"mime":"image/png"}]}'),
                    ('y','root','user',2,2000,2000,'{"text":"no files","files":[]}');
            """)
        turns = list(opencode.read(self.path, self.stats))
        self.assertEqual([t.has_attachments for t in turns], [True, False])

    def test_missing_and_unknown(self):
        with self.assertRaises(FileNotFoundError):
            list(opencode.read(self.path, self.stats))
        self.assertFalse(self.path.exists())
        with closing(sqlite3.connect(self.path)) as db:
            db.execute('CREATE TABLE random(x)')
        with self.assertRaisesRegex(ValueError, 'Unsupported'):
            list(opencode.read(self.path, self.stats))
