import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from planwatch.claude import read
from planwatch.records import Stats, parse_time


def entry(second, role, content, **kwargs):
    msg = {'role': role, 'content': content}
    if role == 'assistant':
        msg['model'] = kwargs.pop('model', 'test-model')
    return {
        'type': role, 'message': msg, 'timestamp': f'2026-05-01T00:00:{second:02d}Z',
        'sessionId': 'test-session', **kwargs,
    }


class ClaudeTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.file = self.root / 'main.jsonl'
        self.stats = Stats()

    def write(self, *entries):
        self.file.write_text(''.join(json.dumps(line) + '\n' for line in entries))

    def test_progress_and_tool_result_are_not_messages(self):
        call = entry(4, 'assistant', [
            {'type': 'tool_use', 'id': 'tool1'}, {'type': 'tool_use', 'id': 'tool2'},
        ], uuid='tool-row', effort='high')
        self.write(
            entry(1, 'user', [{'type': 'text', 'text': ' Fix '}, {'type': 'image'}]),
            entry(2, 'assistant', 'Checking files.'),
            entry(3, 'user', '<task-notification>background</task-notification>'),
            call, call,
            entry(5, 'user', [{'type': 'tool_result', 'tool_use_id': 'tool1',
                               'content': 'tool output', 'is_error': False}]),
            entry(7, 'assistant', [{'type': 'text', 'text': 'Done'}]),
            entry(6, 'assistant', [{'type': 'thinking'}, {'type': 'text', 'text': 'Fixed'}]),
            entry(8, 'user', 'Next'),
            entry(9, 'user', [{'type': 'tool_result', 'tool_use_id': 'tool2', 'is_error': True}]),
            entry(10, 'assistant', 'Failure', model='<synthetic>'),
        )
        a, b = read(self.file, self.stats)
        self.assertEqual((a.prompt, a.session, a.model, a.effort), ('Fix', 'test-session', 'test-model', 'high'))
        self.assertEqual((a.tools, a.errors, a.answered, a.answer), (2, 1, True, 'Fixed\nDone'))
        self.assertTrue(a.has_attachments)
        self.assertFalse(b.has_attachments)
        self.assertEqual(a.end, parse_time('2026-05-01T00:00:07Z'))
        self.assertEqual((b.prompt, b.model, b.errors, b.answered, b.answer), ('Next', 'unknown', 0, False, ''))
        self.assertEqual(self.stats, Stats(files=1))

    def test_tool_ids_are_unique_even_with_distinct_row_uuids(self):
        call = {'type': 'tool_use', 'id': 'call'}
        self.write(
            entry(1, 'user', 'Check'),
            entry(2, 'assistant', [call], uuid='first'),
            entry(3, 'assistant', [call, {'type': 'tool_use', 'id': 'second'}], uuid='second'),
            entry(4, 'user', [{'type': 'tool_result', 'tool_use_id': 'call', 'is_error': True}]),
        )
        turn, = read(self.file, self.stats)
        self.assertEqual((turn.tools, turn.errors), (2, 1))

    def test_excludes_subagents_commands_and_summaries(self):
        self.write(
            entry(0, 'assistant', 'No user'),
            entry(1, 'user', 'hidden', isSidechain=True),
            entry(2, 'user', 'summary', isCompactSummary=True),
            entry(3, 'user', 'tool note', isMeta=True),
            entry(4, 'user', '<command-name>/clear</command-name>'),
            entry(5, 'user', '<local-command-stdout>ok</local-command-stdout>'),
            entry(6, 'user', 'real input'),
            entry(7, 'assistant', 'subagent', agentId='internal'),
            entry(8, 'assistant', 'error', isApiErrorMessage=True),
            entry(9, 'assistant', 'I will check.'),
            entry(10, 'assistant', [{'type': 'tool_use', 'id': 't'}]),
            entry(11, 'user', '[Request interrupted by user for tool use]'),
        )
        (self.root / 'subagents').mkdir()
        for p in [self.root / 'subagents' / 'a.jsonl', self.root / 'agent-test.jsonl']:
            p.write_text(self.file.read_text())
        turn, = read(self.root, self.stats)
        self.assertEqual((turn.prompt, turn.tools), ('real input', 1))
        self.assertEqual((turn.answered, turn.answer, turn.end), (False, '', None))
        self.assertEqual(self.stats, Stats(files=3, skipped=2))

    def test_multiple_sessions_and_anonymous_tool_results(self):
        self.write(
            entry(1, 'user', 'Prompt A'),
            entry(2, 'user', 'Prompt B', sessionId='another-session'),
            entry(3, 'assistant', [{'type': 'tool_use'}]),
            entry(4, 'user', [{'type': 'tool_result', 'is_error': True}]),
            entry(5, 'assistant', 'Answer B', sessionId='another-session'),
            entry(6, 'assistant', 'Answer A'),
        )
        turns = {t.prompt: t for t in read(self.file, self.stats)}
        a, b = turns['Prompt A'], turns['Prompt B']
        self.assertEqual((a.tools, a.errors, a.answer), (1, 1, 'Answer A'))
        self.assertEqual((b.tools, b.errors, b.answer), (0, 0, 'Answer B'))

    def test_attachments_keep_turn_boundaries_without_copying_content(self):
        self.write(
            entry(1, 'user', 'Plain question'),
            entry(2, 'assistant', 'Plain answer'),
            entry(3, 'user', [{'type': 'image', 'source': {'data': 'image payload'}}]),
            entry(4, 'assistant', 'Image answer'),
            entry(5, 'user', [{'type': 'text', 'text': 'Review'},
                              {'type': 'document', 'source': {'data': 'document payload'}}]),
            entry(6, 'assistant', 'Document answer'),
        )
        plain, image, doc = read(self.file, self.stats)
        self.assertEqual((plain.has_attachments, plain.answer), (False, 'Plain answer'))
        self.assertEqual((image.has_attachments, image.prompt, image.answer), (True, '', 'Image answer'))
        self.assertEqual((doc.has_attachments, doc.prompt, doc.answer), (True, 'Review', 'Document answer'))

    def test_bad_rows_and_missing_file(self):
        with self.assertRaises(FileNotFoundError):
            list(read(self.file, self.stats))
        self.write({'type': 'user'}, entry(1, 'user', 'Hi'), entry(2, 'assistant', 'ok'))
        with self.file.open('ab') as f:
            f.write(b'{"unfinished":')
        turn, = read(self.file, self.stats)
        self.assertEqual(turn.answer, 'ok')
        self.assertEqual(self.stats, Stats(files=1, malformed=2))
