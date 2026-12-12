"""Common, in-memory representation. Aggregate reports exclude all conversation content."""
from dataclasses import dataclass
from datetime import datetime


def parse_time(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.removesuffix('Z') + ('+00:00' if value.endswith('Z') else ''))
    if parsed.tzinfo is None:
        raise ValueError('Expected a timestamp with time zone')
    return parsed


@dataclass
class Turn:
    session: str
    at: datetime
    model: str
    prompt: str
    effort: str = ''
    tools: int = 0
    errors: int = 0
    answered: bool = False
    end: datetime | None = None
    answer: str = ""
    has_attachments: bool = False


@dataclass
class Stats:
    files: int = 0
    malformed: int = 0
    skipped: int = 0
