"""Read OpenCode's SQLite message and part tables without modifying the database."""
import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from .records import Stats, Turn


def _object(raw: str, stats: Stats) -> dict | None:
    try:
        value = json.loads(raw)
        if isinstance(value, dict):
            return value
    except (ValueError, TypeError):
        pass
    stats.malformed += 1
    return None


def _time(ms: int) -> datetime:
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc)


def _model(data: dict) -> tuple[str, str]:
    # Older assistant messages store modelID and providerID directly.
    model = data.get('model') or {}
    name = model.get('id') or model.get('modelID') or data.get('modelID')
    provider = model.get('providerID') or data.get('providerID')
    if name and provider:
        name = f'{provider}/{name}'
    return name or 'unknown', model.get('variant') or data.get('variant') or ''


def _parts(db, v2, message_id, stats):
    if v2:
        sql = 'SELECT type, data FROM session_part WHERE message_id=? ORDER BY ordinal'
    else:
        sql = 'SELECT NULL, data FROM part WHERE message_id=? ORDER BY time_created, id'
    text = []
    has_attachments = False
    tools = errors = 0
    for kind, raw in db.execute(sql, (message_id,)):
        part = _object(raw, stats)
        if part is None or part.get('synthetic') or part.get('ignored'):
            continue
        kind = kind or part.get('type')
        if kind == 'text' and isinstance(part.get('text'), str):
            text.append(part['text'])
        elif kind in ('file', 'image'):
            has_attachments = True
        elif kind == 'tool':
            text.clear()  # Only text after the last tool can be a final answer.
            tools += 1
            state = part.get('state') or {}
            errors += state.get('status') == 'error'
    return '\n'.join(text).strip(), tools, errors, has_attachments


def _use_v2(db: sqlite3.Connection) -> bool:
    tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    v2 = {'session_v2', 'session_message', 'session_part'} <= tables
    legacy = {'session', 'message', 'part'} <= tables
    if not v2 and not legacy:
        raise ValueError('Unsupported OpenCode database schema')
    if not (v2 and legacy):
        return v2

    # During migrations one schema may be present but empty.
    def has_messages(session, message):
        return db.execute(f'''
            SELECT 1 FROM {message} m JOIN {session} s ON m.session_id = s.id
            WHERE s.parent_id IS NULL LIMIT 1
        ''').fetchone() is not None

    if has_messages('session', 'message'):
        if has_messages('session_v2', 'session_message'):
            raise ValueError('Both OpenCode schemas contain main session messages')
        return False
    return True


def read(path: Path, stats: Stats, *, cutoff: datetime | None = None) -> Iterator[Turn]:
    """Yield one turn per real user message, grouping all its assistant steps."""
    if not path.exists():
        raise FileNotFoundError(path)
    if path.is_dir():
        raise IsADirectoryError(path)
    with closing(sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True)) as db:
        db.execute('BEGIN')  # One consistent snapshot even if the client is active.
        v2 = _use_v2(db)
        if v2:
            session, message, kind, order = 'session_v2', 'session_message', 'm.type', 'm.seq'
        else:
            session, message, kind, order = 'session', 'message', 'NULL', 'm.time_created'

        stats.files += 1
        stats.skipped += db.execute(
            f'SELECT count(*) FROM {session} WHERE parent_id IS NOT NULL'
        ).fetchone()[0]
        rows = db.execute(f"""
            SELECT m.session_id, m.id, {kind}, m.data, m.time_created, m.time_updated
            FROM {message} m JOIN {session} s ON m.session_id = s.id
            WHERE s.parent_id IS NULL
            ORDER BY m.session_id, {order}, m.id
        """)
        turn = None
        for sid, mid, role, raw, created, updated in rows:
            if cutoff and _time(created) > cutoff:
                continue
            data = _object(raw, stats)
            role = role or (data or {}).get('role')
            # An autonomous run after idle must not replace the last human's answer.
            if turn and (turn.session != sid or role in ('user', 'idle') or data is None):
                yield turn
                turn = None
            if data is None or role not in ('user', 'assistant'):
                continue
            # A legacy user's summary object is a title/diff annotation.
            if data.get('synthetic') or data.get('summary') is True:
                continue
            if role == 'assistant':
                completed = (data.get('time') or {}).get('completed') or updated
                if cutoff and _time(completed) > cutoff:
                    continue
            text, tools, errors, has_attachments = _parts(db, v2, mid, stats)
            if role == 'user':
                prompt = (data.get('text') or text) if v2 else text
                attached = has_attachments or bool(data.get('files'))
                if isinstance(prompt, str) and (prompt.strip() or attached):
                    name, effort = _model(data)
                    turn = Turn(sid, _time(created), name, prompt.strip(), effort,
                                has_attachments=attached)
            elif turn:
                name, effort = _model(data)
                if name != 'unknown':
                    turn.model = name
                turn.effort = effort or turn.effort
                turn.tools += tools
                turn.errors += errors
                # A subsequent step supersedes earlier progress, even if it aborts.
                if data.get('error') or data.get('finish') in ('tool-calls', 'error', 'length'):
                    text = ''
                turn.answer = text
                turn.answered = bool(text)
                turn.end = _time(completed) if text else None
        if turn:
            yield turn
