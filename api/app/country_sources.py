"""Attribution for pin content generated from open country data.

The country pins are built from three open datasets: mledoze's country list,
the World Bank's population series and dr5hn's subdivisions. Each licence asks
for attribution, so every generated pin carries a `source` string in the
record. The browser shows that string as a "Source:" line under the pin's
title; there is no attribution row in the story any more. The Wikipedia link is
further reading rather than the origin of the facts, and is labelled as
Wikipedia's own CC BY-SA text.
"""
from __future__ import annotations

from urllib.parse import quote

from . import story as story_lib

COUNTRIES_URL = "https://github.com/mledoze/countries"
STATES_URL = "https://github.com/dr5hn/countries-states-cities-database"
POPULATION_URL = "https://data.worldbank.org/indicator/SP.POP.TOTL"
WIKIPEDIA_LICENCE_URL = "https://creativecommons.org/licenses/by-sa/4.0/"

SOURCE_MARKER = "**Sources:**"

# One entry per dataset, in the order the facts are stored. Keeping this list
# here means the builder, the importer and the migration cannot disagree about
# what a country pin is attributed to.
SOURCES = (
    {
        "name": "mledoze/countries",
        "url": COUNTRIES_URL,
        "licence": "ODbL",
        "licence_url": "https://opendatacommons.org/licenses/odbl/1-0/",
    },
    {
        "name": "World Bank",
        "url": POPULATION_URL,
        "licence": "CC BY 4.0",
        "licence_url": "https://creativecommons.org/licenses/by/4.0/",
    },
    {
        "name": "dr5hn countries-states-cities",
        "url": STATES_URL,
        "licence": "ODbL",
        "licence_url": "https://opendatacommons.org/licenses/odbl/1-0/",
    },
)


def wikipedia_url(name: str) -> str:
    return "https://en.wikipedia.org/wiki/" + quote((name or "").replace(" ", "_"))


def source_text(wikipedia: str = "") -> str:
    """A plain-text attribution for a country pin's `source` field.

    The per-country Wikipedia URL is part of the text rather than a separate
    row, so losing the old Sources row does not lose the article link.
    """
    parts = [f"{item['name']} ({item['licence']})" for item in SOURCES]
    if wikipedia:
        parts.append(f"Wikipedia (CC BY-SA 4.0): {wikipedia}")
    else:
        parts.append("Wikipedia (CC BY-SA 4.0, further reading)")
    return "; ".join(parts)


def source_list(wikipedia: str = "") -> list[dict]:
    """The same attribution as named, clickable links."""
    sources = [
        {"name": f"{item['name']} ({item['licence']})", "url": item["url"]}
        for item in SOURCES
    ]
    if wikipedia:
        sources.append({"name": "Wikipedia (CC BY-SA 4.0)", "url": wikipedia})
    return sources


def _wikipedia_from_rows(rows: list[dict]) -> str:
    for row in rows:
        markdown = (row.get("markdown") or "").strip()
        if markdown.startswith("[Wikipedia](") and markdown.endswith(")"):
            return markdown[len("[Wikipedia]("):-1]
    return ""


def _is_wikipedia_row(markdown: str) -> bool:
    return markdown.startswith("[Wikipedia](") and markdown.endswith(")")


def upgrade_country(
    story: str, story_format: str, source: str, sources: list[dict], country: dict
) -> tuple[str, str, list[dict], bool]:
    """Bring one country pin's attribution up to date and drop old rows.

    The first release put attribution in a visible Sources row. That row is now
    redundant: the browser renders the `sources` links under the title. This
    removes a Sources row and the older standalone Wikipedia row, and sets the
    source text and link list to the per-country values. Returns the story, the
    source, the sources and whether anything changed.
    """
    rows = story_lib.rows_of(story, story_format)
    wikipedia = (country.get("wikipedia") or "").strip() or _wikipedia_from_rows(rows)
    want_source = (country.get("source") or source_text(wikipedia)).strip()
    want_sources = country.get("sources") or source_list(wikipedia)

    kept: list[dict] = []
    removed = False
    for item in rows:
        markdown = (item.get("markdown") or "").strip()
        if item.get("format") == "text" and (
            SOURCE_MARKER in markdown or _is_wikipedia_row(markdown)
        ):
            removed = True
            continue
        kept.append(item)

    if removed:
        story = story_lib.wrap(kept)
    source = (source or "").strip()
    sources = sources or []
    changed = removed or source != want_source or sources != want_sources
    return story, want_source, want_sources, changed
