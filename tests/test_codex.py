import json
import tempfile
import unittest
from pathlib import Path

from planwatch.codex import read
from planwatch.records import Stats, parse_time


def event(tag, **data):
    return 'event_msg', dict(type=tag, **data)


def item(tag, **data):
    return 'response_item', dict(type=tag, **data)


def message(role, text, **data):
    content = [{'type': 'input_text' if role == 'user' else 'output_text', 'text': text}]
    return item('message', role=role, content=content, **data)


class CodexTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name)
        self.stats = Stats()

    def write(self, name, *rows):
        path = self.path / (name + '.jsonl')
        with path.open('w') as stream:
            for index, (kind, payload) in enumerate(rows):
                row = dict(timestamp=f'2026-05-02T12:00:{index:02}Z', type=kind, payload=payload)
                print(json.dumps(row), file=stream)
        return path

    def test_main_messages_model_and_final_text(self):
        path = self.write('history',
            ('session_meta', {'id': 'main'}),
            event('task_started'),
            message('user', '# AGENTS.md instructions\n<INSTRUCTIONS>rules'),
            message('user', '<environment_context>settings'),
            ('turn_context', {'model': 'model-x', 'effort': 'high'}),
            message('user', 'Fix this'),
            event('user_message', message='Fix this'),
            event('item_completed', item={'type': 'UserMessage'}),
            item('agent_message', author='subagent', content='internal'),
            message('assistant', 'Working', phase='commentary'),
            item('function_call', call_id='a'),
            item('function_call_output', call_id='a', output='Chunk ID: 1\nProcess exited with code 0\nOutput:\nError: x'),
            message('assistant', 'Done', phase='final_answer'),
            event('task_complete', last_agent_message='Done'),
            event('task_started'),
            ('turn_context', {'model': 'model-y', 'effort': 'low'}),
            message('user', '<codex_internal_context type="resume">'),
            message('user', '<goal_context>auto'),
            message('user', '<subagent_notification>auto'),
            message('assistant', 'Automatic reply', phase='final_answer'),
            event('task_complete'),
            event('task_started'),
            event('user_message', message='Try again'),
            ('turn_context', {'model': 'model-z'}),
            event('agent_message', phase='commentary', message='Looking'),
            event('turn_aborted'))
        a, b = read(path, self.stats)
        self.assertEqual((a.session, a.model, a.effort, a.prompt), ('main', 'model-x', 'high', 'Fix this'))
        self.assertEqual((a.tools, a.errors, a.answer, a.answered), (1, 0, 'Done', True))
        self.assertEqual(a.at, parse_time('2026-05-02T12:00:05Z'))
        self.assertEqual(a.end, parse_time('2026-05-02T12:00:12Z'))
        self.assertEqual((b.prompt, b.model, b.answer, b.answered, b.end), ('Try again', 'model-z', '', False, None))
        self.assertEqual(self.stats.malformed, 0)

    def test_attachments_are_merged_across_duplicate_user_events(self):
        path = self.write('images',
            message('user', 'local'),
            event('user_message', message='local', local_images=['example.png']),
            event('user_message', message='inline'),
            item('message', role='user', content=[
                {'type': 'input_text', 'text': '<image>'}, {'type': 'input_image'},
                {'type': 'input_text', 'text': '</image>'}, {'type': 'input_text', 'text': 'inline'}]),
            event('user_message', message='', images=['image']),
            message('user', 'completed'),
            event('item_completed', item={'type': 'UserMessage', 'content': [{'type': 'local_image'}]}),
            message('user', 'text'),
            event('user_message', message='text', images=[], local_images=[]))
        self.assertEqual([(t.prompt, t.has_attachments) for t in read(path, self.stats)],
                         [('local', True), ('inline', True), ('', True), ('completed', True), ('text', False)])
        self.assertEqual(self.stats.malformed, 0)

    def test_completed_items_and_repeated_prompts(self):
        path = self.write('items',
            event('user_message', message='run'),
            message('user', 'run'),
            event('item_completed', item={'type': 'UserMessage', 'content': [{'type': 'text', 'text': 'run'}]}),
            message('assistant', 'first', phase='final_answer'),
            message('user', 'run'),
            message('assistant', 'second', phase='final_answer'),
            event('task_started'),
            event('item_completed', item={'type': 'UserMessage', 'content': [{'type': 'text', 'text': 'review'}]}),
            event('item_completed', item={'type': 'AgentMessage', 'phase': 'commentary', 'content': 'checking'}),
            event('item_completed', item={'type': 'AgentMessage', 'phase': 'final_answer',
                                          'content': [{'type': 'text', 'text': 'third'}]}))
        self.assertEqual([(t.prompt, t.answer) for t in read(path, self.stats)],
                         [('run', 'first'), ('run', 'second'), ('review', 'third')])
        self.assertEqual(self.stats.malformed, 0)

    def test_one_tool_call_per_id_even_if_repeated(self):
        path = self.write('repeated',
            message('user', 'run'),
            item('function_call', call_id='a'),
            item('function_call_output', call_id='a', output='Exit code: 1'),
            item('function_call', call_id='a'),
            item('function_call_output', call_id='a', output='Exit code: 1'),
            item('function_call', call_id='b'))
        turn, = read(path, self.stats)
        self.assertEqual((turn.tools, turn.errors), (2, 1))

    def test_calls_failure_metadata_and_delayed_results(self):
        self.write('legacy',
            event('user_message', message='run'),
            message('user', 'run'),
            item('function_call', call_id='a'),
            item('function_call_output', call_id='a', output='Chunk ID: 1\nProcess exited with code 2'),
            event('exec_command_end', call_id='a', exit_code=2),
            item('custom_tool_call', call_id='b'),
            item('custom_tool_call_output', call_id='b', output=[{'type': 'input_text', 'text': 'Exit code: 3'}]),
            item('function_call', call_id='c'),
            item('web_search_call'),
            event('user_message', message='more'),
            item('function_call_output', call_id='c', output='{"metadata":{"exit_code":1}}'),
            event('task_complete', last_agent_message='ok'))
        a, b = read(self.path, self.stats)
        self.assertEqual((a.tools, a.errors, a.answered), (4, 3, False))
        self.assertEqual((b.tools, b.errors, b.answer, b.answered), (0, 0, 'ok', True))
        self.assertEqual(a.model, 'unknown')

    def test_subagents_forks_and_malformed_rows(self):
        for i, meta in enumerate([{'source': {'subagent': {}}}, {'forked_from_id': 'm'}, {'parent_thread_id': 'm'}]):
            self.write(str(i), ('session_meta', meta), message('user', 'copied'))
        self.write('autonomous', message('user', '<turn_aborted>'), item('function_call', call_id='a'))
        path = self.write('plain', message('user', 'Hello'), event('agent_message', message='Hi'))
        with path.open('ab') as fp:
            fp.write(b'\n{bad\n\xff\n')
        turn, = read(self.path, self.stats)
        self.assertEqual((turn.prompt, turn.answer), ('Hello', 'Hi'))
        self.assertEqual((self.stats.files, self.stats.skipped, self.stats.malformed), (5, 3, 2))
        with self.assertRaises(FileNotFoundError):
            list(read(self.path / 'missing', self.stats))
