"""Story rows: the JSON envelope a pin's content is stored in.

A pin's `story` column holds a small JSON document:

    {"version": 2, "rows": [{"format": "fact", "label": "…", "value": "…"}]}

Each row is one editable block, and `format` names the small set the editor
offers: `text` (Markdown), `fact` (label and value), `list` (label plus items),
`link` (text and URL) and `heading`. The 2019 archive stored CKEditor HTML, so
`html_rows` converts its paragraph-level blocks to `text` rows. Version 1
documents (a flat list of Markdown `sections`) are still read.
"""
from __future__ import annotations

import html
import json
import re

VERSION = 2

_BLOCK = re.compile(r"<(p|div)\b[^>]*>(.*?)</\1>", re.I | re.S)
_IFRAME = re.compile(r"<iframe\b.*?</iframe>", re.I | re.S)
_IMG = re.compile(r"<img\b([^>]*)/?>", re.I)


def _attribute(attrs: str, name: str) -> str:
    match = re.search(rf'{name}\s*=\s*"([^"]*)"', attrs, re.I)
    return match.group(1) if match else ""


def _image(attrs: str) -> str:
    return f"![{_attribute(attrs, 'alt')}]({_attribute(attrs, 'src')})"


def _video(inner: str) -> str:
    match = _IFRAME.search(inner)
    if not match:
        return ""
    src = _attribute(match.group(0), "src")
    youtube = re.search(r"youtube\.com/embed/([A-Za-z0-9_-]+)", src)
    if youtube:
        src = f"https://www.youtube.com/watch?v={youtube.group(1)}"
    return f"[Video]({src})" if src else ""


def _inline(value: str) -> str:
    """Convert the inline HTML the archive uses to Markdown."""
    text = re.sub(r"<br\s*/?>", "\n", value, flags=re.I)
    text = re.sub(r"<(strong|b)\b[^>]*>(.*?)</\1>", r"**\2**", text, flags=re.I | re.S)
    text = re.sub(r"<(em|i)\b[^>]*>(.*?)</\1>", r"*\2*", text, flags=re.I | re.S)
    text = re.sub(r'<a\b[^>]*href="([^"]*)"[^>]*>(.*?)</a>', r"[\2](\1)", text, flags=re.I | re.S)
    text = _IMG.sub(lambda match: _image(match.group(1)), text)
    text = _IFRAME.sub("", text)
    text = re.sub(r"<[^>]+>", "", text)
    text = html.unescape(text)
    text = re.sub(r"[ \t]+", " ", text)
    return text.strip()


def html_sections(value: str) -> list[str]:
    """Split the archive's HTML into one Markdown block per top-level element."""
    text = value or ""
    sections: list[str] = []
    position = 0
    for match in _BLOCK.finditer(text):
        before = _inline(text[position:match.start()])
        if before:
            sections.append(before)
        inner = match.group(2)
        body = _inline(inner)
        video = _video(inner)
        if body and video:
            sections.append(body + "\n\n" + video)
        elif body:
            sections.append(body)
        elif video:
            sections.append(video)
        position = match.end()
    tail = _inline(text[position:])
    if tail:
        sections.append(tail)
    return sections


def text_row(markdown: str) -> dict:
    return {"format": "text", "markdown": markdown}


def fact_row(label: str, value: str) -> dict:
    return {"format": "fact", "label": label, "value": value}


def list_row(label: str, items: list[dict]) -> dict:
    return {"format": "list", "label": label, "items": items}


def link_row(text: str, url: str) -> dict:
    return {"format": "link", "text": text, "url": url}


def _normalise_row(row) -> dict | None:
    if isinstance(row, str):
        return text_row(row) if row.strip() else None
    if not isinstance(row, dict):
        return None
    kind = row.get("format")
    if kind == "text":
        markdown = row.get("markdown")
        return text_row(markdown) if isinstance(markdown, str) and markdown.strip() else None
    if kind == "fact":
        label, value = row.get("label"), row.get("value")
        if isinstance(label, str) and isinstance(value, str) and label.strip():
            return fact_row(label, value)
        return None
    if kind == "heading":
        text = row.get("text")
        return {"format": "heading", "text": text} if isinstance(text, str) and text.strip() else None
    if kind == "link":
        text, url = row.get("text"), row.get("url")
        if isinstance(text, str) and isinstance(url, str) and url:
            return link_row(text, url)
        return None
    if kind == "list":
        label = row.get("label") or ""
        items = []
        for item in row.get("items") or []:
            if isinstance(item, str) and item.strip():
                items.append({"text": item})
            elif isinstance(item, dict) and isinstance(item.get("text"), str):
                entry = {"text": item["text"]}
                if isinstance(item.get("pin"), int):
                    entry["pin"] = item["pin"]
                items.append(entry)
        if items:
            return list_row(label, items)
    return None


def parse(value: str) -> list[dict] | None:
    """Return the rows of a stored envelope, or None if `value` is not one."""
    text = (value or "").strip()
    if not text.startswith("{"):
        return None
    try:
        data = json.loads(text)
    except (ValueError, TypeError):
        return None
    if not isinstance(data, dict):
        return None
    if isinstance(data.get("rows"), list):
        rows = [_normalise_row(row) for row in data["rows"]]
        return [row for row in rows if row]
    if isinstance(data.get("sections"), list):
        # Version 1: a flat list of Markdown sections.
        rows = []
        for section in data["sections"]:
            if isinstance(section, dict):
                section = section.get("markdown")
            if isinstance(section, str) and section.strip():
                rows.append(text_row(section))
        return rows
    return None


def rows_of(value: str, story_format: str) -> list[dict]:
    if (story_format or "markdown") == "html":
        return [text_row(section) for section in html_sections(value)]
    parsed = parse(value)
    if parsed is not None:
        return parsed
    text = (value or "").strip()
    return [text_row(text)] if text else []


def wrap(rows: list[dict]) -> str:
    """Serialise rows into the stored envelope; an empty story stays empty.

    The empty string matters: the lazy sweep deletes pins whose story is blank,
    and an empty envelope would look like content.
    """
    cleaned = [row for row in (_normalise_row(row) for row in rows) if row]
    if not cleaned:
        return ""
    return json.dumps(
        {"version": VERSION, "rows": cleaned},
        ensure_ascii=False,
        separators=(",", ":"),
    )


def markdown_of(rows: list[dict]) -> str:
    """Render rows as one Markdown document for the current editor and readers."""
    parts: list[str] = []
    for row in rows:
        kind = row.get("format")
        if kind == "text":
            parts.append(row.get("markdown", ""))
        elif kind == "heading":
            parts.append("## " + row.get("text", ""))
        elif kind == "fact":
            parts.append(f"**{row.get('label')}:** {row.get('value', '')}")
        elif kind == "link":
            parts.append(f"[{row.get('text', '')}]({row.get('url', '')})")
        elif kind == "list":
            lines = []
            if row.get("label"):
                lines.append(f"**{row['label']}**")
            for item in row.get("items", []):
                lines.append(f"- {item.get('text', '')}")
            parts.append("\n".join(lines))
    return "\n\n".join(part for part in parts if part.strip())
