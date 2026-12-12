"""Pack offline pages. Keep user content out of markup, scripts and filenames."""
import json
import os
from importlib.resources import files
from pathlib import Path

from . import __version__


def page(template, data):
    root = files('planwatch')

    def asset(name):
        return root.joinpath(name).read_text(encoding='utf-8')

    stem = Path(template).stem
    html = asset(template).replace('<!--TOP-->', asset('top.html'))
    html = html.replace('/*STYLES*/', asset('style.css') + asset(stem + '.css'))
    html = html.replace('/*SCRIPT*/', asset('ui.js') + asset(stem + '.js'))
    html = html.replace('%%VERSION%%', __version__)
    # Never feed user text back through the template engine. Preserve it as inert JSON.
    encoded = json.dumps(data, ensure_ascii=False, separators=(',', ':')).replace('<', '\\u003c')
    return html.replace('/*PAYLOAD*/', encoded)


def save(path: Path, text: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as stream:
        stream.write(text)
