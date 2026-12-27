"""Build the small website from the pages in docs/. Needs `pip install markdown`.

usage: python scripts/build_site.py OUTPUT_FOLDER
"""

from __future__ import annotations

import html
import json
import posixpath
import re
import shutil
import sys
from pathlib import Path

import markdown

ROOT = Path(__file__).parents[1]
SITE = "https://jishmisc28.github.io/ctxcache/"
REPO = "https://github.com/jishmisc28/ctxcache/blob/main/"
# source, file name, title for search results, description
PAGES = [
    ("README.md", "index.html", "ctxcache: find out why your prompt cache is not working",
     "Open-source command that tests any AI agent for prompt caching waste on Claude, OpenAI, Gemini and Bedrock. No API key, no code change."),
    ("docs/PROMPT_CACHE_NOT_WORKING.md", "prompt-cache-not-working.html", "Prompt cache not working? 10 causes and how to fix them",
     "Why cache_read_input_tokens or cached_tokens stays 0 on Claude, OpenAI, Gemini and Bedrock: ten causes, how to tell which one you have, and the fix."),
    ("docs/TIMESTAMP_AT_THE_END.md", "timestamp-at-the-end.html", "Does moving the timestamp to the end fix the prompt cache?",
     "On Claude it depends on where the cache marker is. A simulated 40-call session costs 96 of 100 with the marker on the timestamp, and 10 with it one block earlier."),
    ("docs/REAL_AGENTS.md", "real-agents.html", "We tested the prompt caching of 20 open-source AI agents",
     "LangChain, LlamaIndex, Pydantic AI, CrewAI, Aider, Codex, Gemini CLI and more: what each one's prompt cache wastes, with the source line behind it."),
    ("docs/QUICKSTART.md", "quickstart.html", "ctxcache quickstart: test an AI agent's prompt cache",
     "Test an app, a whole agent session with tools, or saved requests. Read the result, and keep the cache working in CI."),
]  # fmt: skip
NAMES = {source: name for source, name, *_ in PAGES}
CSS = """:root{color-scheme:light dark;--ink:light-dark(#101418,#eef1f4);--bg:light-dark(#fff,#101418);
--soft:light-dark(#f4f5f7,#1b2128);--line:light-dark(#d9dde2,#343c46);--link:light-dark(#1757ac,#84b9f3)}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:17px/1.6 system-ui,sans-serif}
main,nav,footer{max-width:820px;margin:auto;padding:0 20px}nav{padding-block:18px;display:flex;flex-wrap:wrap;gap:6px 20px}
nav a{text-decoration:none}a{color:var(--link)}h1{font-size:clamp(30px,5vw,42px);line-height:1.12;letter-spacing:-.02em}
h2{margin-top:2.2em;line-height:1.25}img{max-width:100%;height:auto}pre{background:var(--soft);padding:16px;overflow-x:auto;
border-radius:8px;font-size:14px;line-height:1.5}code{background:var(--soft);font-family:ui-monospace,monospace;font-size:.9em}
.wide{overflow-x:auto}table{border-collapse:collapse;font-size:15px}th,td{text-align:left;padding:8px 14px 8px 0;
border-bottom:1px solid var(--line);vertical-align:top}footer{margin-top:60px;padding-block:24px;border-top:1px solid var(--line)}"""


def link(source: str, target: str) -> str:
    """A page of this site, or the file on GitHub."""
    path, mark, anchor = target.removeprefix(REPO).partition("#")
    if target.startswith("https://raw.githubusercontent.com/jishmisc28/ctxcache/main/docs/media/"):
        return "media/" + target.rsplit("/", 1)[1]
    if re.match(r"[a-z]+:|#", target) and not target.startswith(REPO):
        return target
    if not target.startswith(REPO):
        path = posixpath.normpath(posixpath.join(posixpath.dirname(source), path))
    if path.startswith("docs/media/"):
        return "media/" + path.rsplit("/", 1)[1]
    return (NAMES.get(path) or REPO + path) + mark + anchor


def main(out: Path) -> None:
    (out / "media").mkdir(parents=True, exist_ok=True)
    for source, name, title, about in PAGES:
        text = (ROOT / source).read_text(encoding="utf-8")
        body = markdown.markdown(text, extensions=["tables", "fenced_code", "toc", "sane_lists"])
        body = re.sub(
            r"<p>(?:<a [^>]*><img [^>]*shields[^>]*></a>\s*|<a [^>]*><img [^>]*badge[^>]*></a>\s*)+</p>",
            "",
            body,
        )
        body = re.sub(
            r'(href|src)="([^"]+)"',
            lambda m, source=source: f'{m[1]}="{html.escape(link(source, html.unescape(m[2])))}"',
            body,
        )
        body = body.replace("<table>", '<div class="wide"><table>').replace(
            "</table>", "</table></div>"
        )
        used = re.findall(r'src="(media/[^"]+)"', body)
        for file in used:
            shutil.copy(ROOT / "docs" / file, out / file)
        url = SITE + ("" if name == "index.html" else name)
        picture = SITE + (used[0] if used else "media/chart-timestamp.png")
        data = {"@context": "https://schema.org", "@type": "SoftwareSourceCode" if name == "index.html" else "TechArticle",
                "name": title, "headline": title, "description": about, "url": url, "image": picture,
                "author": {"@type": "Person", "name": "Abhranshu Bagchi"}}  # fmt: skip
        if name == "index.html":
            data |= {
                "codeRepository": "https://github.com/jishmisc28/ctxcache",
                "programmingLanguage": "Python",
            }
        menu = "".join(f'<a href="{n}">{label}</a>' for n, label in (
            ("index.html", "ctxcache"), ("prompt-cache-not-working.html", "Why is my cache not working?"),
            ("timestamp-at-the-end.html", "Timestamps"), ("real-agents.html", "20 agents tested"),
            ("quickstart.html", "Quickstart"), ("https://github.com/jishmisc28/ctxcache", "GitHub")))  # fmt: skip
        (out / name).write_text(f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<meta name="google-site-verification" content="pGdhd8jjjzSl4jTo78elIodsKajR5TVdR4U9rFk0KfA">
<meta name="msvalidate.01" content="68CC8F46369F18B5349BC056943B815F">
<title>{html.escape(title)}</title><meta name="description" content="{html.escape(about)}">
<link rel="canonical" href="{url}"><meta property="og:title" content="{html.escape(title)}">
<meta property="og:description" content="{html.escape(about)}"><meta property="og:url" content="{url}">
<meta property="og:image" content="{picture}"><meta name="twitter:card" content="summary_large_image">
<script type="application/ld+json">{json.dumps(data)}</script><style>{CSS}</style></head>
<body><nav>{menu}</nav><main>{body}</main><footer>ctxcache is open source under Apache 2.0.</footer></body></html>
""", encoding="utf-8")  # fmt: skip
    shutil.copy(ROOT / "docs/media/chart-timestamp.png", out / "media/chart-timestamp.png")
    urls = "".join(
        f"<url><loc>{SITE}{'' if n == 'index.html' else n}</loc></url>" for _, n, *_ in PAGES
    )
    (out / "sitemap.xml").write_text(
        f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>\n'
    )


if __name__ == "__main__":
    main(Path(sys.argv[1]))
