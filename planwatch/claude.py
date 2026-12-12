"""Read Claude Code project transcripts, excluding sidechains and local CLI events."""
import json
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from .records import Stats, Turn, parse_time


_AUTOMATIC = (
    '<command-name>', '<command-message>', '<command-args>', '<local-command-',
    '<bash-input>', '<bash-stdout>', '<bash-stderr>', '<task-notification>',
    '[Request interrupted by user', 'This session is being continued from a previous conversation',
)


@dataclass
class _Event:
    at: datetime
    session: str
    role: str
    text: str = ''
    model: str = ''
    effort: str = ''
    calls: tuple[str, ...] = ()
    failures: tuple[str, ...] = ()
    has_attachments: bool = False


def _events(file: Path, stats: Stats, cutoff: datetime | None) -> Iterator[_Event]:
    """Drop bulky tool outputs and thinking before sorting the transcript."""
    seen = set()
    with file.open('rb') as stream:
        for line in stream:
            if not line.strip():
                continue
            try:
                row = json.loads(line)
                role = row['type']
                if role not in ('assistant', 'user') or any(row.get(key) for key in (
                    'isSidechain', 'agentId', 'isMeta', 'isCompactSummary',
                    'isVisibleInTranscriptOnly', 'isApiErrorMessage', 'isSynthetic',
                )):
                    continue
                msg = row['message']
                if msg.get('model') == '<synthetic>':
                    continue
                at = parse_time(row['timestamp'])
                if cutoff and at > cutoff:
                    continue
                session = str(row.get('sessionId') or file.stem)
                content = msg['content']
                if isinstance(content, str):
                    content = [{'type': 'text', 'text': content}]
                if not isinstance(content, list):
                    raise ValueError
                text = '\n'.join(b['text'] for b in content if b['type'] == 'text').strip()
                event_id = row.get('uuid')
                if event_id:
                    if event_id in seen:
                        continue
                    seen.add(event_id)
                if role == 'assistant':
                    model = msg.get('model') or ''
                    effort = row.get('effort') or ''
                    if not isinstance(model, str) or not isinstance(effort, str):
                        raise ValueError
                    calls = tuple(str(b.get('id') or '') for b in content if b['type'] == 'tool_use')
                    yield _Event(at, session, role, text, model, effort, calls)
                else:
                    results = [b for b in content if b['type'] == 'tool_result']
                    if results:
                        failed = tuple(str(b.get('tool_use_id') or '') for b in results if b.get('is_error'))
                        if failed:
                            yield _Event(at, session, 'result', failures=failed)
                    elif not text.startswith(_AUTOMATIC):
                        attached = any(b['type'] in ('image', 'document', 'file') for b in content)
                        if text or attached:
                            yield _Event(at, session, role, text, has_attachments=attached)
            except (AttributeError, KeyError, TypeError, ValueError):
                stats.malformed += 1


def read(path: Path, stats: Stats, *, cutoff: datetime | None = None) -> Iterator[Turn]:
    """Accept a project root, project directory or one session JSONL."""
    if not path.exists():
        raise FileNotFoundError(path)
    files = sorted(path.rglob('*.jsonl')) if path.is_dir() else [path]
    for file in files:
        stats.files += 1
        if 'subagents' in file.parts or file.name.startswith('agent-'):
            stats.skipped += 1
            continue
        events = sorted(_events(file, stats, cutoff), key=lambda e: (e.session, e.at))
        # Delayed results can arrive after the user's next prompt.
        failed = {(e.session, key) for e in events for key in e.failures if key}
        seen_calls = set()
        turn = None
        for e in events:
            if turn and (e.session != turn.session or e.role == 'user'):
                yield turn
                turn = None
            if e.role == 'user':
                turn = Turn(e.session, e.at, 'unknown', e.text, has_attachments=e.has_attachments)
            elif turn and e.role == 'result':
                # Anonymous tool results can only refer to calls in the current turn.
                turn.errors += min(e.failures.count(''), turn.tools - turn.errors)
            elif turn:
                turn.model = e.model or turn.model
                turn.effort = e.effort or turn.effort
                for key in e.calls:
                    call = (e.session, key)
                    if key and call in seen_calls:
                        continue
                    seen_calls.add(call)
                    turn.tools += 1
                    turn.errors += call in failed
                    # Progress notes before tool execution are not final answers.
                    turn.answer = ''
                    turn.answered = False
                    turn.end = None
                if not e.calls and e.text:
                    turn.answer = (turn.answer + '\n' + e.text).strip()
                    turn.answered = True
                    turn.end = e.at
        if turn:
            yield turn
