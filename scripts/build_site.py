#!/usr/bin/env python3
"""Build The Daily JED website from the Markdown issues in /briefs.

Usage:  python3 scripts/build_site.py
Needs:  pip install markdown   (add --break-system-packages if pip asks)

Every briefs/YYYY-MM-DD.md becomes docs/YYYY-MM-DD.html, plus docs/index.html
(the archive) and docs/style.css. GitHub Pages serves the docs/ folder.

New-format issues start with a front-matter block:

    ---
    title: Lead headline
    dek: One-sentence subtitle
    kicker: Daily Briefing            (or: Sunday Deep Dive)
    concepts: ML: X · LLM: Y · Deep Learning: Z
    ---

Older issues (no front matter) are rendered as archive pages using their H1.
"""
from __future__ import annotations

import datetime as dt
import html
import re
import shutil
import sys
from pathlib import Path

import markdown

ROOT = Path(__file__).resolve().parent.parent
BRIEFS = ROOT / "briefs"
SITE_SRC = ROOT / "site"
OUT = ROOT / "docs"
WORDS_PER_MINUTE = 230
MAX_MINUTES = 15
SITE_NAME = "The Daily JED"


def parse_front_matter(text: str) -> tuple[dict, str]:
    if not text.startswith("---\n"):
        return {}, text
    end = text.find("\n---\n", 4)
    if end == -1:
        return {}, text
    meta = {}
    for line in text[4:end].splitlines():
        if ":" in line:
            key, value = line.split(":", 1)
            meta[key.strip().lower()] = value.strip()
    return meta, text[end + 5:]


def reading_minutes(body: str) -> tuple[int, int]:
    """Words of prose, ignoring code blocks, HTML tags, URLs and the Sources list."""
    text = re.split(r"^## Sources\s*$", body, flags=re.M)[0]
    text = re.sub(r"```.*?```", " ", text, flags=re.S)
    text = re.sub(r"\]\([^)]*\)", "]", text)
    text = re.sub(r"<[^>]+>", " ", text)
    words = len(re.findall(r"[A-Za-z0-9][\w'’.-]*", text))
    return max(1, round(words / WORDS_PER_MINUTE)), words


def render_body(body: str) -> str:
    md = markdown.Markdown(
        extensions=["extra", "sane_lists", "smarty", "toc"],
        extension_configs={"toc": {"permalink": False}},
    )
    out = md.convert(body)
    # An italic-only paragraph straight after a story headline is its dek.
    out = re.sub(
        r"(</h3>\s*)<p><em>(.*?)</em></p>",
        r'\1<p class="story-dek">\2</p>',
        out,
        flags=re.S,
    )
    # Section headers become kicker-style rules.
    out = re.sub(r"<h2 id=\"([^\"]+)\">", r'<h2 class="section" id="\1">', out)
    # Open external links in a new tab.
    out = out.replace('<a href="http', '<a target="_blank" rel="noopener" href="http')
    return out


def page(title: str, content: str, description: str = "") -> str:
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)}</title>
<meta name="description" content="{html.escape(description)}">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Source+Serif+4:ital,opsz,wght@0,8..60,400;0,8..60,600;0,8..60,700;1,8..60,400&family=Inter:wght@400;500;600;700&display=swap" rel="stylesheet">
<link rel="stylesheet" href="style.css">
</head>
<body>
<header class="masthead">
  <div class="masthead-inner">
    <a class="wordmark" href="index.html">The Daily <span>JED</span></a>
    <nav><a href="index.html">Archive</a></nav>
  </div>
</header>
{content}
<footer class="site-footer">
  <div class="footer-inner">
    <span class="wordmark small">The Daily <span>JED</span></span>
    <span>AI and data science, every morning.</span>
  </div>
</footer>
</body>
</html>
"""


def build_issue(path: Path) -> dict:
    raw = path.read_text(encoding="utf-8")
    meta, body = parse_front_matter(raw)
    date = dt.date.fromisoformat(path.stem)
    pretty_date = f"{date:%A}, {date:%B} {date.day}, {date.year}"
    legacy = not meta

    if legacy:
        body = re.sub(r"^# .+\n", "", body, count=1, flags=re.M)
        tldr = re.search(r"^- \*\*(.+?)\*\*", body, flags=re.M)
        title = tldr.group(1).strip().rstrip(":,.").strip() if tldr else "Daily Data Science Brief"
        title = title[0].upper() + title[1:]
        dek = ""
        kicker = "Daily Data Science Brief"
    else:
        title = meta.get("title", "The Daily JED")
        dek = meta.get("dek", "")
        kicker = meta.get("kicker", "Daily Briefing")
        body = re.sub(r"^# .+\n", "", body.lstrip(), count=1)

    minutes, words = reading_minutes(body)
    if not legacy and minutes > MAX_MINUTES:
        print(f"WARNING: {path.name} is about {minutes} min ({words} words); "
              f"limit is {MAX_MINUTES} min (~{MAX_MINUTES * WORDS_PER_MINUTE} words).",
              file=sys.stderr)

    concepts = meta.get("concepts", "")
    concepts_html = (
        f'<p class="concepts-line"><span>Today\'s concepts</span> {html.escape(concepts)}</p>'
        if concepts else ""
    )
    article = f"""
<main class="article-wrap">
  <article class="article">
    <header class="article-header">
      <p class="kicker">{html.escape(kicker)}</p>
      <h1>{html.escape(title)}</h1>
      {f'<p class="dek">{html.escape(dek)}</p>' if dek else ''}
      <p class="byline"><span class="by">{SITE_NAME}</span> · {pretty_date} · {minutes} min read</p>
      {concepts_html}
    </header>
    <div class="article-body">
{render_body(body)}
    </div>
  </article>
</main>"""
    (OUT / f"{path.stem}.html").write_text(
        page(f"{title} | {SITE_NAME}", article, dek), encoding="utf-8")
    return {"date": date, "pretty": pretty_date, "title": title, "dek": dek,
            "kicker": kicker, "minutes": minutes, "file": f"{path.stem}.html",
            "legacy": legacy}


def build_index(issues: list[dict]) -> None:
    issues = sorted(issues, key=lambda i: i["date"], reverse=True)
    lead, rest = issues[0], issues[1:]
    items = "\n".join(
        f"""<li class="issue{' legacy' if i['legacy'] else ''}">
  <a href="{i['file']}">
    <span class="issue-meta">{html.escape(i['kicker'])} · {i['pretty']}</span>
    <span class="issue-title">{html.escape(i['title'])}</span>
    {f'<span class="issue-dek">{html.escape(i["dek"])}</span>' if i['dek'] and not i['legacy'] else ''}
  </a>
</li>""" for i in rest)
    content = f"""
<main class="index-wrap">
  <section class="index-lead">
    <p class="kicker">Latest issue · {lead['pretty']}</p>
    <h1><a href="{lead['file']}">{html.escape(lead['title'])}</a></h1>
    {f'<p class="dek">{html.escape(lead["dek"])}</p>' if lead['dek'] else ''}
    <p class="byline">{lead['minutes']} min read · <a href="{lead['file']}">Read the issue →</a></p>
  </section>
  <h2 class="section">Archive</h2>
  <ul class="issue-list">
{items}
  </ul>
</main>"""
    (OUT / "index.html").write_text(
        page(f"{SITE_NAME} | AI and data science, every morning", content,
             "A daily briefing on AI and data science."), encoding="utf-8")


def main() -> None:
    OUT.mkdir(exist_ok=True)
    shutil.copy(SITE_SRC / "style.css", OUT / "style.css")
    (OUT / ".nojekyll").write_text("")
    issues = [build_issue(p) for p in sorted(BRIEFS.glob("????-??-??.md"))]
    build_index(issues)
    print(f"Built {len(issues)} issues into {OUT.relative_to(ROOT)}/")


if __name__ == "__main__":
    main()
