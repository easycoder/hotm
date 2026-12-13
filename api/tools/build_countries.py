"""Build api/seed/countries.json from open data.

    cd api && .venv/bin/python tools/build_countries.py --codes FR,DE,IT
    cd api && .venv/bin/python tools/build_countries.py --all

The output is committed: the server never fetches these sources. `--all`
covers the UN members; run it again as the list is worked through.
"""
from __future__ import annotations

import argparse
import json
import sys
import urllib.request
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import country_sources  # noqa: E402
from app import story as story_lib  # noqa: E402

COUNTRIES_URL = "https://raw.githubusercontent.com/mledoze/countries/master/countries.json"
STATES_URL = "https://raw.githubusercontent.com/dr5hn/countries-states-cities-database/master/json/states.json"
POPULATION_URL = (
    "https://api.worldbank.org/v2/country/all/indicator/SP.POP.TOTL"
    "?format=json&date=2023&per_page=400"
)

# A country pin's zoom is chosen from its area. The thresholds are a proxy for
# "the whole country fits"; a very wide viewport and a phone cannot both be
# satisfied by one number.
ZOOM_STEPS = [
    (5_000_000, 3),
    (1_000_000, 4),
    (300_000, 5),
    (100_000, 6),
    (30_000, 7),
    (5_000, 8),
]


def fetch_json(url: str):
    request = urllib.request.Request(url, headers={"User-Agent": "hotm-country-build/1"})
    with urllib.request.urlopen(request, timeout=90) as response:
        return json.loads(response.read().decode("utf-8"))


def flag(code: str) -> str:
    return "".join(chr(0x1F1E6 + ord(letter) - ord("A")) for letter in code.upper())


def zoom_for(area) -> int:
    try:
        area = float(area)
    except (TypeError, ValueError):
        return 5
    for threshold, zoom in ZOOM_STEPS:
        if area >= threshold:
            return zoom
    return 9


def population_map(data) -> dict[str, int]:
    values = {}
    for row in data[1] or []:
        if row.get("value") is not None:
            values[row["countryiso3code"]] = int(row["value"])
    return values


def state_items(states, code: str) -> list[dict]:
    items = []
    seen = set()
    for state in states:
        if state.get("country_code") != code or state.get("level") != "1":
            continue
        name = (state.get("name") or "").strip()
        if name and name not in seen:
            seen.add(name)
            items.append({"text": name})
    return items


def country_rows(country: dict, population: int | None, states: list[dict]) -> list[dict]:
    rows: list[dict] = []
    name = country["name"]["common"]
    wikipedia = country_sources.wikipedia_url(name)

    if country.get("area"):
        rows.append(story_lib.fact_row("Land area", f"{int(country['area']):,} km²"))
    if population:
        rows.append(story_lib.fact_row("Population", f"{population:,} (World Bank, 2023)"))

    languages = sorted((country.get("languages") or {}).values(), key=str.lower)
    if languages:
        rows.append(story_lib.fact_row("Languages", ", ".join(languages)))

    currencies = []
    for code, details in (country.get("currencies") or {}).items():
        symbol = details.get("symbol")
        currencies.append(f"{details.get('name', code)}" + (f" ({symbol})" if symbol else ""))
    if currencies:
        rows.append(story_lib.fact_row("Currency", ", ".join(currencies)))

    if country.get("capital"):
        rows.append(story_lib.fact_row("Capital", ", ".join(country["capital"])))

    region = country.get("region") or ""
    subregion = country.get("subregion") or ""
    if region or subregion:
        rows.append(story_lib.fact_row("Region", " · ".join(part for part in (region, subregion) if part)))

    if country.get("cca2"):
        rows.append(story_lib.fact_row("ISO code", f"{country['cca2']} / {country.get('cca3', '')}".strip()))

    idd = country.get("idd") or {}
    if idd.get("root"):
        suffix = (idd.get("suffixes") or [""])[0]
        rows.append(story_lib.fact_row("Calling code", f"{idd['root']}{suffix}"))

    if country.get("tld"):
        rows.append(story_lib.fact_row("Internet TLD", ", ".join(country["tld"])))

    if states:
        rows.append(story_lib.list_row("States and provinces", states))

    return rows


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--codes", help="comma-separated ISO 3166-1 alpha-2 codes")
    parser.add_argument("--all", action="store_true", help="every UN member state")
    parser.add_argument("--output", default=str(ROOT / "seed" / "countries.json"))
    args = parser.parse_args()

    countries = fetch_json(COUNTRIES_URL)
    states = fetch_json(STATES_URL)
    populations = population_map(fetch_json(POPULATION_URL))

    by_code = {country["cca2"]: country for country in countries if country.get("cca2")}
    if args.all:
        chosen = sorted(
            (code for code, country in by_code.items() if country.get("unMember")),
            key=lambda code: by_code[code]["name"]["common"],
        )
    elif args.codes:
        chosen = [code.strip().upper() for code in args.codes.split(",") if code.strip()]
    else:
        parser.error("give --codes or --all")
        return 2

    output = []
    for code in chosen:
        country = by_code.get(code)
        if country is None:
            print(f"skip {code}: not in the country source", file=sys.stderr)
            continue
        name = country["name"]["common"]
        wikipedia = country_sources.wikipedia_url(name)
        rows = country_rows(country, populations.get(country["cca3"]), state_items(states, code))
        latitude, longitude = (country.get("latlng") or [0, 0])[:2]
        output.append(
            {
                "code": code,
                "title": f"{name} {flag(code)}",
                "latitude": latitude,
                "longitude": longitude,
                "zoom": zoom_for(country.get("area")),
                "source": country_sources.source_text(wikipedia),
                "sources": country_sources.source_list(wikipedia),
                "wikipedia": wikipedia,
                "rows": rows,
            }
        )

    payload = {
        "generated": date.today().isoformat(),
        "sources": {
            "countries": COUNTRIES_URL + " (ODbL)",
            "subdivisions": STATES_URL + " (ODbL)",
            "population": "World Bank SP.POP.TOTL 2023 (CC BY 4.0)",
        },
        "attribution": country_sources.source_text(),
        "countries": sorted(output, key=lambda item: item["title"]),
    }
    Path(args.output).write_text(
        json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8"
    )

    todo = ROOT / "seed" / "countries-todo.md"
    done = {item["code"] for item in output}
    lines = [
        "# Countries",
        "",
        "Generated from `build_countries.py`. Tick a country when its pin exists.",
        "",
    ]
    for code in sorted(by_code, key=lambda c: by_code[c]["name"]["common"]):
        country = by_code[code]
        if not country.get("unMember"):
            continue
        mark = "x" if code in done else " "
        lines.append(f"- [{mark}] {country['name']['common']} ({code})")
    todo.write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"{len(output)} countries written to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
