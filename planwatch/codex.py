"""Read Codex rollout JSONL files, keeping only messages from the main thread."""
import json
import re
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path

from .records import Stats, Turn, parse_time


_AUTOMATIC = (
    '# AGENTS.md instructions', '<environment_context>', '<INSTRUCTIONS>',
    '<codex_internal_context', '<goal_context>', '<subagent_notification>',
    '<user_shell_command>', '<turn_aborted>', '<permissions instructions>',
    '<collaboration_mode>', '<skill>', '<user_instructions>',
)
_CALLS = {'function_call', 'custom_tool_call', 'web_search_call', 'tool_search_call'}
_OUTPUTS = {'function_call_output', 'custom_tool_call_output', 'tool_search_output'}
_EXIT = re.compile(r'^(?:Process exited with code |Exit code: )(-?\d+)', re.M)


def _text(content) -> str:
    if isinstance(content, str):
        return content.strip()
    return '\n'.join(part['text'] for part in content
                     if part.get('type') in {'input_text', 'output_text', 'text'}).strip()


def _has_attachments(data, content) -> bool:
    if any(data.get(key) for key in ('images', 'local_images', 'files', 'attachments')):
        return True
    return isinstance(content, list) and any(
        part.get('type') in {'input_image', 'image', 'local_image', 'input_file', 'file'}
        for part in content
    )


def _failed(output) -> bool:
    """Check execution metadata, never search the command's stdout for 'error'."""
    if isinstance(output, list):
        return any(_failed(part.get('text', '')) for part in output)
    if isinstance(output, str):
        if output.startswith(('apply_patch verification failed', 'exec_command failed',
                              'write_stdin failed', 'command timed out')):
            return True
        if output.startswith(('Chunk ID:', 'Wall time:', 'Process exited', 'Exit code:')):
            match = _EXIT.search(output[:256].partition('Output:')[0])
            return bool(match and int(match[1]))
        if not output.startswith('{'):
            return False
        try:
            output = json.loads(output)
        except ValueError:
            return False
    if isinstance(output, dict):
        code = (output.get('metadata') or output).get('exit_code')
        return isinstance(code, int) and code != 0
    return False


def _session(file: Path, stats: Stats, cutoff: datetime | None) -> list[Turn]:
    session = file.stem
    model, effort = 'unknown', ''
    turns = []
    turn = None
    calls = {}
    with file.open('rb') as stream:
        for line in stream:
            if not line.strip():
                continue
            try:
                row = json.loads(line)
                kind, data = row['type'], row['payload']
                if kind == 'session_meta':
                    source = data.get('source')
                    # Forked rollouts can contain a complete copy of their parent.
                    if (data.get('parent_thread_id') or data.get('forked_from_id')
                            or source == 'subagent'
                            or isinstance(source, dict) and 'subagent' in source):
                        stats.skipped += 1
                        return []
                    session = data.get('id') or data.get('session_id') or session
                    continue
                if cutoff and parse_time(row['timestamp']) > cutoff:
                    continue
                if kind == 'turn_context':
                    model, effort = data.get('model') or 'unknown', data.get('effort') or ''
                    if turn and not turn.answered:
                        turn.model, turn.effort = model, effort
                    continue
                if kind not in ('response_item', 'event_msg'):
                    continue
                tag = data['type']
                if tag in ('task_started', 'turn_started', 'turn_aborted'):
                    turn = None
                    model, effort = 'unknown', ''
                    continue
                if tag in ('task_complete', 'turn_complete'):
                    final = data.get('last_agent_message')
                    if turn and not turn.answered and isinstance(final, str) and final.strip():
                        turn.end = parse_time(row['timestamp'])
                        turn.answer, turn.answered = final.strip(), True
                    turn = None
                    continue
                if tag == 'item_completed':
                    data = data['item']
                    tag = data.get('type')
                    if tag not in ('UserMessage', 'AgentMessage'):
                        continue
                if tag in ('UserMessage', 'user_message') or (tag == 'message' and data['role'] == 'user'):
                    content = data['message'] if tag == 'user_message' else data.get('content', [])
                    attached = _has_attachments(data, content)
                    prompt = _text(content)
                    if attached:
                        prompt = re.sub(r'^</?image(?: [^>]*)?>$', '', prompt, flags=re.M).strip()
                    if (not prompt and not attached) or prompt.startswith(_AUTOMATIC):
                        continue
                    # Codex can emit three representations of the same input. Each
                    # may contribute attachments, but a reply ends the duplicate group.
                    if (turn and not turn.answered and tag not in user_sources
                            and (turn.prompt == prompt or (tag == 'UserMessage' and not prompt))):
                        turn.has_attachments |= attached
                        user_sources.add(tag)
                        continue
                    turn = Turn(session, parse_time(row['timestamp']), model, prompt, effort,
                                has_attachments=attached)
                    turns.append(turn)
                    user_sources = {tag}
                    continue
                if tag in _OUTPUTS or tag == 'exec_command_end':
                    key = data.get('call_id')
                    owner = calls.get(key)
                    if owner and (data.get('status') == 'failed'
                                  or _failed(data.get('output', data))):
                        owner.errors += 1
                        calls[key] = None  # Already counted this failed call.
                    continue
                if not turn:
                    continue
                if tag in _CALLS:
                    key = data.get('call_id')
                    if key:
                        if key in calls:
                            continue
                        calls[key] = turn
                    turn.tools += 1
                    turn.answer, turn.answered, turn.end = '', False, None
                elif ((kind == 'event_msg' and tag in ('AgentMessage', 'agent_message'))
                      or (tag == 'message' and data['role'] == 'assistant')):
                    if tag == 'AgentMessage' and (turn.answered or data.get('phase') != 'final_answer'):
                        continue
                    if data.get('phase') in ('final_answer', None):
                        text = _text(data['message'] if tag == 'agent_message' else data['content'])
                        if text:
                            turn.end = parse_time(row['timestamp'])
                            turn.answer, turn.answered = text, True
            except (AttributeError, KeyError, TypeError, ValueError):
                stats.malformed += 1
    return sorted(turns, key=lambda t: t.at)


def read(path: Path, stats: Stats, *, cutoff: datetime | None = None) -> Iterator[Turn]:
    """Accept a sessions directory or one JSONL file."""
    if not path.exists():
        raise FileNotFoundError(path)
    files = sorted(path.rglob('*.jsonl')) if path.is_dir() else [path]
    for file in files:
        stats.files += 1
        yield from _session(file, stats, cutoff)
