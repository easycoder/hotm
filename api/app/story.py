"""Story rows: the JSON envelope a pin's content is stored in.

A pin's `story` column holds a small JSON document:

    {"version": 3, "rows": [{"format": "heading2", "text": "Leeds"}]}

Each row is one editable block. The editor offers eight styles, and a row's
`format` names it:

    heading1, heading2, heading3   a heading, stored as plain `text`
    text                           Markdown
    image                          a photograph plus its layout

An `image` row also carries `layout` (`full`, `left`, `right` or `center`),
`src`, `alt`, an optional `width` percentage, and, for the left and right
layouts, the Markdown `markdown` that sits beside the picture.

The 2019 archive stored CKEditor HTML, so `html_sections` converts its
paragraph-level blocks to Markdown first. Older envelopes — version 2's
`fact`, `list`, `link` and `heading` rows, and version 1's flat sections —
are still read, and migration turns each into the styles above.
"""
from __future__ import annotations

import html
import json
import re

VERSION = 3

IMAGE_LAYOUTS = ("full", "left", "right", "center")
HEADING_LEVELS = {"heading1": 1, "heading2": 2, "heading3": 3}

_BLOCK = re.compile(r"<(p|div)\b[^>]*>(.*?)</\1>", re.I | re.S)
_IFRAME = re.compile(r"<iframe\b.*?</iframe>", re.I | re.S)
_IMG = re.compile(r"<img\b([^>]*)/?>", re.I)
_HEADING = re.compile(r"^(#{1,3})\s+(.+?)\s*$")
_IMAGE = re.compile(r"!\[([^\]]*)\]\(([^)]+)\)")
_STANDALONE_IMAGES = re.compile(r"^\s*(?:!\[[^\]]*\]\([^)]+\)\s*)+$")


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


def heading_row(level: int, text: str) -> dict:
    level = min(3, max(1, int(level)))
    return {"format": f"heading{level}", "text": text}


def image_row(
    src: str,
    alt: str = "",
    layout: str = "full",
    width: int | None = None,
    markdown: str = "",
) -> dict:
    if layout not in IMAGE_LAYOUTS:
        layout = "full"
    if width is None:
        width = {"full": 100, "left": 40, "right": 40, "center": 50}[layout]
    width = min(100, max(10, int(width)))
    row = {"format": "image", "layout": layout, "src": src, "alt": alt, "width": width}
    if markdown:
        row["markdown"] = markdown
    return row


# The country builder still speaks in facts, lists and links. They are all
# text rows now, so the helpers stay as a short way to write the Markdown the
# editor will show.
def fact_row(label: str, value: str) -> dict:
    return text_row(f"**{label}:** {value}".strip())


def list_row(label: str, items: list[dict]) -> dict:
    parts: list[str] = []
    if label:
        parts.append(f"**{label}**")
    for item in items:
        text = item.get("text", "") if isinstance(item, dict) else str(item)
        if isinstance(item, dict) and item.get("pin"):
            parts.append(f"- [{text}](pin:{item['pin']})")
        else:
            parts.append(f"- {text}")
    return text_row("\n".join(parts))


def link_row(text: str, url: str) -> dict:
    return text_row(f"[{text}]({url})")


def _legacy_text(row: dict) -> dict | None:
    """Read one of the version-2 row shapes as Markdown."""
    kind = row.get("format")
    if kind == "heading":
        text = row.get("text")
        return heading_row(2, text) if isinstance(text, str) and text.strip() else None
    if kind == "fact":
        label, value = row.get("label"), row.get("value")
        if isinstance(label, str) and isinstance(value, str) and label.strip():
            return text_row(f"**{label}:** {value}".strip())
        return None
    if kind == "link":
        text, url = row.get("text"), row.get("url")
        if isinstance(text, str) and isinstance(url, str) and url:
            return text_row(f"[{text}]({url})")
        return None
    if kind == "list":
        parts: list[str] = []
        if isinstance(row.get("label"), str) and row["label"].strip():
            parts.append(f"**{row['label']}**")
        for item in row.get("items") or []:
            if isinstance(item, str) and item.strip():
                parts.append(f"- {item}")
            elif isinstance(item, dict) and isinstance(item.get("text"), str):
                text = item["text"]
                if isinstance(item.get("pin"), int):
                    parts.append(f"- [{text}](pin:{item['pin']})")
                else:
                    parts.append(f"- {text}")
        return text_row("\n".join(parts)) if parts else None
    return None


def _normalise_row(row) -> dict | None:
    if isinstance(row, str):
        return text_row(row) if row.strip() else None
    if not isinstance(row, dict):
        return None
    kind = row.get("format")
    if kind == "text":
        markdown = row.get("markdown")
        return text_row(markdown) if isinstance(markdown, str) and markdown.strip() else None
    if kind in HEADING_LEVELS:
        text = row.get("text")
        return heading_row(HEADING_LEVELS[kind], text) if isinstance(text, str) and text.strip() else None
    if kind == "image":
        src = row.get("src")
        if not isinstance(src, str) or not src.strip():
            return None
        alt = row.get("alt")
        markdown = row.get("markdown")
        width = row.get("width")
        try:
            width = int(width) if width is not None else None
        except (TypeError, ValueError):
            width = None
        return image_row(
            src.strip(),
            alt.strip() if isinstance(alt, str) else "",
            row.get("layout") if isinstance(row.get("layout"), str) else "full",
            width,
            markdown.strip() if isinstance(markdown, str) and markdown.strip() else "",
        )
    return _legacy_text(row)


def parse_envelope(value: str) -> dict | None:
    """Return the decoded envelope, or None when `value` is not one."""
    text = (value or "").strip()
    if not text.startswith("{"):
        return None
    try:
        data = json.loads(text)
    except (ValueError, TypeError):
        return None
    return data if isinstance(data, dict) else None


def split_text(markdown: str) -> list[dict]:
    """Turn one Markdown string into the blocks the row editor shows.

    A blank line starts a new row. A block that is only one or more images
    becomes image rows, which is how the archive's photographs are lifted out
    of its prose. Everything else stays in one text row, so lists and inline
    formatting survive intact.
    """
    text = (markdown or "").strip()
    if not text:
        return []
    rows: list[dict] = []
    for block in re.split(r"\n\s*\n", text):
        block = block.strip()
        if not block:
            continue
        heading = _HEADING.match(block)
        if heading:
            rows.append(heading_row(len(heading.group(1)), heading.group(2)))
            continue
        if _STANDALONE_IMAGES.match(block):
            for alt, src in _IMAGE.findall(block):
                rows.append(image_row(src.strip(), alt.strip()))
            continue
        rows.append(text_row(block))
    return rows


def split_text_rows(rows: list[dict]) -> list[dict]:
    """Expand a version-2 story into the version-3 row styles."""
    out: list[dict] = []
    for row in rows:
        normalised = _normalise_row(row)
        if normalised is None:
            continue
        if normalised["format"] == "text":
            out.extend(split_text(normalised.get("markdown", "")))
        else:
            out.append(normalised)
    return out


def parse(value: str) -> list[dict] | None:
    """Return the rows of a stored envelope, or None if `value` is not one."""
    data = parse_envelope(value)
    if data is None:
        return None
    if isinstance(data.get("rows"), list):
        rows = [_normalise_row(row) for row in data["rows"]]
        return [row for row in rows if row]
    if isinstance(data.get("sections"), list):
        # Version 1: a flat list of Markdown sections.
        rows: list[dict] = []
        for section in data["sections"]:
            if isinstance(section, dict):
                section = section.get("markdown")
            if isinstance(section, str) and section.strip():
                rows.extend(split_text(section))
        return rows
    return None


def rows_of(value: str, story_format: str) -> list[dict]:
    if (story_format or "markdown") == "html":
        return [row for section in html_sections(value) for row in split_text(section)]
    parsed = parse(value)
    if parsed is not None:
        return parsed
    return split_text(value)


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
    """Render rows as one Markdown document, for search and older clients."""
    parts: list[str] = []
    for row in rows:
        kind = row.get("format")
        if kind == "text":
            parts.append(row.get("markdown", ""))
        elif kind in HEADING_LEVELS:
            parts.append("#" * HEADING_LEVELS[kind] + " " + row.get("text", ""))
        elif kind == "image":
            markdown = f"![{row.get('alt', '')}]({row.get('src', '')})"
            if row.get("markdown"):
                markdown += "\n\n" + row["markdown"]
            parts.append(markdown)
    return "\n\n".join(part for part in parts if part.strip())
