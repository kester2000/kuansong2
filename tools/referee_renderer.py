#!/usr/bin/env python3
"""Embed the referee's installed PNG textures when drawing its in-memory Qt page."""
import base64
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import unquote, urlsplit


def embed(markup, assets):
    images = {}
    prefix = assets.as_uri() + "/"
    def replace(match):
        url = match["css"] or match["src"]
        if not url.startswith(prefix):
            return match[0]
        if url not in images:
            path = Path(unquote(urlsplit(url).path)).resolve()
            if path.suffix.lower() != ".png" or not path.is_relative_to(assets) or not path.is_file():
                return match[0]
            data = base64.b64encode(path.read_bytes()).decode("ascii")
            images[url] = f"--texture-{len(images)}", f"data:image/png;base64,{data}"
        var, data_url = images[url]
        return f"var({var})" if match["css"] else f'src="{data_url}"'
    markup = re.sub(r"""url\(['"](?P<css>file://[^'"]+)['"]\)|src=['"](?P<src>file://[^'"]+)['"]""",
                    replace, markup)
    css = "".join(f"{key}:url('{data}');" for key,data in images.values())
    return "<style>:root{" + css + "}</style>\n\n" + markup if css else markup


if __name__ == "__main__":
    runner = Path(__file__).resolve().parent
    args = sys.argv[1:]
    if "--input" in args:
        i = args.index("--input")
        markup = Path(args[i+1]).read_text(encoding="utf-8")
        del args[i:i+2]
    elif any(a.startswith("--input=") for a in args):
        i = next(i for i,a in enumerate(args) if a.startswith("--input="))
        markup = Path(args.pop(i).split("=",1)[1]).read_text(encoding="utf-8")
    else:
        markup = sys.stdin.buffer.read().decode("utf-8")
    markup = embed(markup, runner/"plugins/long_night/resource")
    sys.exit(subprocess.run([runner/"markdown2image.qt", *args], input=markup.encode()).returncode)
