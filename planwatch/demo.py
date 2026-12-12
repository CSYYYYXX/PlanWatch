"""A deterministic synthetic history. No local files are opened."""
from datetime import datetime, timedelta
from random import Random
from .records import Turn


def sample(tz):
    rng = Random(29)
    for group, name in enumerate(['Aster Code', 'Aster Lite']):
        for d in range(180):
            if d in (11, 48, 101, 129):
                continue
            date = datetime(2026, 6, 30, 9, tzinfo=tz) - timedelta(days=179-d)
            for j in range(rng.randint(3, 7)):
                session = f'{group}-{d}-{j}'
                prompt = '请检查这个函数的返回值'
                for i in range(rng.randint(3, 7)):
                    at = date + timedelta(hours=j, minutes=6*i)
                    recent = d >= 166 and not group
                    calls = rng.randint(0, 10 if recent else 7)
                    error = int(calls > 0 and rng.random() < (0.24 if recent else 0.11))
                    yield Turn(session, at, name, prompt, 'high', calls, error, True,
                               at+timedelta(minutes=2))
                    prompt = '还是不对，请复查' if rng.random() < (0.28 if recent else 0.09) else '继续'
