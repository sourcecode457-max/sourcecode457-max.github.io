"""Build the static site: page fragments + layout + count files -> HTML files in the repo root.

Run from the repo root:
    python build.py

Reads   site.json, src/layout.html, src/pages/*.html, data/*.csv, data/totals.json
Writes  *.html, sitemap.xml, robots.txt in the repo root, and a log in logs/
Checks  every internal link and anchor, leftover template tokens, and lists every [PLACEHOLDER].
Exit code 0 means the build is clean. Any other code means a problem was logged.
"""
from __future__ import annotations

import csv
import html
import json
import logging
import math
import re
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
SRC = ROOT / "src"
DATA = ROOT / "data"
log = logging.getLogger("build")

PLACEHOLDER_RE = re.compile(r"\[PLACEHOLDER[^\]]*\]")
TOKEN_RE = re.compile(r"\{\{[^}]*\}\}")
LINK_RE = re.compile(r'(?:href|src)="([^"]*)"')
ID_RE = re.compile(r'\sid="([^"]+)"')
ICON_RE = re.compile(r"\{\{icon:([a-z-]+)\}\}")
EXTERNAL_PREFIXES = ("http://", "https://", "mailto:", "tel:", "data:")

ICONS: dict[str, str] = {
    "check": '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
    "table": '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 10h18M3 15h18M9 4v16"/>',
    "workflow": '<rect x="3" y="3" width="6" height="6" rx="1"/><rect x="15" y="15" width="6" height="6" rx="1"/><path d="M9 6h5a2 2 0 0 1 2 2v7"/>',
    "refresh": '<path d="M20 11a8 8 0 0 0-14.5-4.5L4 8"/><path d="M4 4v4h4"/><path d="M4 13a8 8 0 0 0 14.5 4.5L20 16"/><path d="M20 20v-4h-4"/>',
    "directory": '<path d="M4 5h6l2 2h8v12H4z"/><path d="M8 12h8M8 15h5"/>',
    "megaphone": '<path d="M4 10v4h3l7 4V6l-7 4z"/><path d="M17 9a4 4 0 0 1 0 6"/>',
    "chart": '<path d="M4 20V4"/><path d="M4 20h16"/><path d="M8 16v-5M12 16V8M16 16v-3"/>',
    "database": '<ellipse cx="12" cy="6" rx="7" ry="3"/><path d="M5 6v6c0 1.7 3.1 3 7 3s7-1.3 7-3V6"/><path d="M5 12v6c0 1.7 3.1 3 7 3s7-1.3 7-3v-6"/>',
    "globe": '<circle cx="12" cy="12" r="9"/><path d="M3 12h18"/><path d="M12 3a14 14 0 0 1 0 18a14 14 0 0 1 0-18"/>',
    "sparkle": '<path d="M12 3l2 6 6 2-6 2-2 6-2-6-6-2 6-2z"/>',
    "layers": '<path d="M12 3l9 5-9 5-9-5z"/><path d="M3 13l9 5 9-5"/>',
    "link": '<path d="M10 14a4 4 0 0 0 6 0l3-3a4 4 0 0 0-6-6l-1 1"/><path d="M14 10a4 4 0 0 0-6 0l-3 3a4 4 0 0 0 6 6l1-1"/>',
    "plus": '<circle cx="12" cy="12" r="9"/><path d="M12 8v8M8 12h8"/>',
    "search": '<circle cx="11" cy="11" r="6"/><path d="M20 20l-4.5-4.5"/>',
}

STATE_NAMES: dict[str, str] = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California", "CO": "Colorado",
    "CT": "Connecticut", "DE": "Delaware", "DC": "District of Columbia", "FL": "Florida", "GA": "Georgia", "HI": "Hawaii",
    "ID": "Idaho", "IL": "Illinois", "IN": "Indiana", "IA": "Iowa", "KS": "Kansas", "KY": "Kentucky", "LA": "Louisiana",
    "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota", "MS": "Mississippi",
    "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada", "NH": "New Hampshire", "NJ": "New Jersey",
    "NM": "New Mexico", "NY": "New York", "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma",
    "OR": "Oregon", "PA": "Pennsylvania", "RI": "Rhode Island", "SC": "South Carolina", "SD": "South Dakota",
    "TN": "Tennessee", "TX": "Texas", "UT": "Utah", "VT": "Vermont", "VA": "Virginia", "WA": "Washington",
    "WV": "West Virginia", "WI": "Wisconsin", "WY": "Wyoming",
}
# Tile grid map: each state is one tile, placed at (column, row) so the grid keeps the rough shape of the country.
STATE_TILES: dict[str, tuple[int, int]] = {
    "AK": (0, 0), "ME": (11, 0),
    "WI": (6, 1), "VT": (10, 1), "NH": (11, 1),
    "WA": (1, 2), "ID": (2, 2), "MT": (3, 2), "ND": (4, 2), "MN": (5, 2), "IL": (6, 2), "MI": (7, 2), "NY": (9, 2), "MA": (10, 2),
    "OR": (1, 3), "NV": (2, 3), "WY": (3, 3), "SD": (4, 3), "IA": (5, 3), "IN": (6, 3), "OH": (7, 3), "PA": (8, 3),
    "NJ": (9, 3), "CT": (10, 3), "RI": (11, 3),
    "CA": (1, 4), "UT": (2, 4), "CO": (3, 4), "NE": (4, 4), "MO": (5, 4), "KY": (6, 4), "WV": (7, 4), "VA": (8, 4),
    "MD": (9, 4), "DE": (10, 4),
    "AZ": (2, 5), "NM": (3, 5), "KS": (4, 5), "AR": (5, 5), "TN": (6, 5), "NC": (7, 5), "SC": (8, 5), "DC": (9, 5),
    "OK": (4, 6), "LA": (5, 6), "MS": (6, 6), "AL": (7, 6), "GA": (8, 6),
    "HI": (0, 7), "TX": (4, 7), "FL": (9, 7),
}
# Light to dark teal. The last two steps carry white text, the first three carry navy text.
MAP_RAMP = ("#d9f0ed", "#a8dcd5", "#6cc0b6", "#177a71", "#0b4f4a")
MAP_TEXT = ("#0b1f3a", "#0b1f3a", "#0b1f3a", "#ffffff", "#ffffff")
SAMPLE_ROWS_SHOWN = 15
SAMPLE_ZIP = "sample-100-records.zip"
# What each match level means. The wording follows the notes in the matching tool.
MATCH_LEVELS: dict[str, tuple[str, str]] = {
    "address + phone + name": ("Address, phone and name all agree.",
                               "Strongest link. The listing and the registry record are the same organisation."),
    "address + name": ("Address and name agree. The phone differs or is missing on one side.",
                       "Same organisation. Check the phone before you rely on it."),
    "address + phone": ("Address and phone agree. The name differs.",
                        "Often a clinician or a unit inside the organisation at that address. Treat the identifier as the "
                        "parent organisation's, not the listing's own, and check by hand before use."),
}
FIELD_LABELS = {
    "name": "facility_name", "type": "facility_type", "address": "street_address", "city": "city", "state": "state",
    "zip": "zip", "phone": "phone", "website": "website", "npi": "npi", "cms_certification_number": "cms_certification_number",
}


@dataclass(frozen=True)
class Inputs:
    config: dict[str, Any]
    layout: str
    pages: dict[str, str]
    sample_header: list[str]
    sample_rows: list[list[str]]
    totals: dict[str, Any]
    categories: list[tuple[str, int]]
    states: dict[str, int]
    completeness: list[tuple[str, int, int]]
    senior: list[tuple[str, int]]
    senior_totals: dict[str, Any]


class BuildError(Exception):
    """A problem in the inputs that stops the build. The message says what to fix."""


# === INPUT ===
def read_csv(path: Path) -> tuple[list[str], list[list[str]]]:
    """Read a CSV with every value kept as text, so ZIP codes keep their leading zeros."""
    if not path.is_file():
        raise BuildError(f"Missing file: {path.relative_to(ROOT)}. Restore it or run the count script again.")
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.reader(f))
    if len(rows) < 2:
        raise BuildError(f"{path.relative_to(ROOT)} has no data rows. Add at least one row under the header.")
    header, body = rows[0], rows[1:]
    for number, row in enumerate(body, start=2):
        if len(row) != len(header):
            raise BuildError(f"{path.relative_to(ROOT)} line {number} has {len(row)} values, expected {len(header)}.")
    return header, body


def to_count(value: str, where: str) -> int:
    if not value.isdigit():
        raise BuildError(f"{where}: '{value}' is not a whole number. Counts must be digits only.")
    return int(value)


def load_config() -> dict[str, Any]:
    path = ROOT / "site.json"
    try:
        config = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as err:
        raise BuildError(f"site.json could not be read: {err}. Fix the JSON syntax.") from err
    for key, kind in (("site_name", str), ("base_url", str), ("base_path", str), ("contact_email", str),
                      ("pages", list), ("pricing", list)):
        if not isinstance(config.get(key), kind):
            raise BuildError(f"site.json: '{key}' is missing or has the wrong type. Expected {kind.__name__}.")
    if not config["base_path"].startswith("/") or not config["base_path"].endswith("/"):
        raise BuildError("site.json: 'base_path' must start and end with '/'. Use '/' for a user site, '/repo-name/' for a project site.")
    email = config["contact_email"]
    if email and not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]{2,}", email):
        raise BuildError("site.json: 'contact_email' is not a valid email address. Use the form name@domain.com, or leave it empty.")
    for page in config["pages"]:
        for key in ("file", "title", "description"):
            if not isinstance(page.get(key), str) or not page[key]:
                raise BuildError(f"site.json: a page entry is missing '{key}'.")
    for tier in config["pricing"]:
        for key in ("name", "price", "size", "detail", "volume"):
            if not isinstance(tier.get(key), str) or not tier[key]:
                raise BuildError(f"site.json: a pricing entry is missing '{key}'.")
        features = tier.get("features", [])
        if not isinstance(features, list) or not all(isinstance(item, str) and item for item in features):
            raise BuildError(f"site.json: 'features' of the pricing entry '{tier['name']}' must be a list of text lines.")
        if not isinstance(tier.get("badge", ""), str) or not isinstance(tier.get("per_record", ""), str):
            raise BuildError(f"site.json: 'badge' and 'per_record' of the pricing entry '{tier['name']}' must be text.")
        if not isinstance(tier.get("featured", False), bool):
            raise BuildError(f"site.json: 'featured' of the pricing entry '{tier['name']}' must be true or false.")
    return config


def load_inputs() -> Inputs:
    config = load_config()
    layout_path = SRC / "layout.html"
    if not layout_path.is_file():
        raise BuildError("Missing file: src/layout.html.")
    pages: dict[str, str] = {}
    for page in config["pages"]:
        fragment = SRC / "pages" / page["file"]
        if not fragment.is_file():
            raise BuildError(f"Missing page file: src/pages/{page['file']}. Create it or remove the page from site.json.")
        pages[page["file"]] = fragment.read_text(encoding="utf-8")

    sample_header, sample_rows = read_csv(DATA / "sample-facilities.csv")
    _, category_rows = read_csv(DATA / "category-counts.csv")
    _, state_rows = read_csv(DATA / "state-counts.csv")
    _, field_rows = read_csv(DATA / "field-completeness.csv")
    try:
        totals = json.loads((DATA / "totals.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as err:
        raise BuildError(f"data/totals.json could not be read: {err}. Run the count script again.") from err
    for key in ("all_listings", "records", "distinct_npis", "states_with_records", "categories_listed", "records_in_listed_categories"):
        if not isinstance(totals.get(key), int):
            raise BuildError(f"data/totals.json: '{key}' is missing or is not a whole number.")
    if not isinstance(totals.get("counted_on"), str):
        raise BuildError("data/totals.json: 'counted_on' is missing.")

    categories = [(name, to_count(count, f"category-counts.csv '{name}'")) for name, count in category_rows]
    states = {code: to_count(count, f"state-counts.csv '{code}'") for code, count in state_rows}
    completeness = [(field, to_count(filled, f"field-completeness.csv '{field}'"), to_count(total, f"field-completeness.csv '{field}'"))
                    for field, filled, total in field_rows]

    _, senior_rows = read_csv(DATA / "senior-counts.csv")
    senior = [(name, to_count(count, f"senior-counts.csv '{name}'")) for name, count in senior_rows]
    try:
        senior_totals = json.loads((DATA / "senior-totals.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as err:
        raise BuildError(f"data/senior-totals.json could not be read: {err}. Run the senior count script again.") from err
    if not isinstance(senior_totals.get("senior_records"), int) or not isinstance(senior_totals.get("counted_on"), str):
        raise BuildError("data/senior-totals.json: 'senior_records' or 'counted_on' is missing.")
    if sum(count for _name, count in senior) != senior_totals["senior_records"]:
        raise BuildError("Senior category counts do not add up to 'senior_records' in senior-totals.json. Run the senior count script again.")
    if totals["records"] > totals["all_listings"]:
        raise BuildError("totals.json: 'records' is larger than 'all_listings'. Run the count script again.")

    unknown = sorted(set(states) - set(STATE_TILES))
    missing = sorted(set(STATE_TILES) - set(states))
    if unknown or missing:
        raise BuildError(f"state-counts.csv does not match the map. Unknown codes: {unknown}. Missing codes: {missing}.")
    if sum(states.values()) != totals["records"]:
        raise BuildError(f"State counts add up to {sum(states.values()):,}, but totals.json says {totals['records']:,}. Run the count script again.")
    if sum(count for _name, count in categories) != totals["records_in_listed_categories"]:
        raise BuildError("Category counts do not add up to 'records_in_listed_categories' in totals.json. Run the count script again.")
    return Inputs(config, layout_path.read_text(encoding="utf-8"), pages, sample_header, sample_rows, totals, categories, states, completeness,
                  senior, senior_totals)


# === LOGIC ===
def esc(value: str) -> str:
    return html.escape(value, quote=True)


def icon(name: str) -> str:
    if name not in ICONS:
        raise BuildError(f"Unknown icon '{name}'. Add it to ICONS in build.py or use one of: {', '.join(sorted(ICONS))}.")
    return ('<svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" '
            f'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">{ICONS[name]}</svg>')


def percent_text(filled: int, total: int) -> str:
    """Percent filled, cut (not rounded up) to one decimal, so 99.97 never shows as 100."""
    if total == 0:
        return "n/a"
    if filled == total:
        return "100%"
    return f"{math.floor(filled * 1000 / total) / 10:.1f}%"


def bar_svg(share: float) -> str:
    width = max(0.0, min(100.0, share * 100))
    return ('<svg class="bar-svg" viewBox="0 0 100 8" preserveAspectRatio="none" aria-hidden="true">'
            f'<rect width="100" height="8" rx="4" fill="#e3e9f0"/><rect width="{width:.1f}" height="8" rx="4" fill="#0f766e"/></svg>')


def render_table(header: list[str], rows: list[list[str]], caption: str, css_class: str) -> str:
    head = "".join(f'<th scope="col">{esc(h)}</th>' for h in header)
    body = []
    for row in rows:
        cells = [f'<th scope="row">{esc(row[0])}</th>']
        cells += [f"<td>{esc(v)}</td>" if v else '<td><span class="empty">(blank)</span></td>' for v in row[1:]]
        body.append("<tr>" + "".join(cells) + "</tr>")
    return (f'<table class="{css_class}"><caption class="sr-only">{esc(caption)}</caption>'
            f"<thead><tr>{head}</tr></thead><tbody>{''.join(body)}</tbody></table>")


def sample_zip_size() -> str:
    path = DATA / SAMPLE_ZIP
    if not path.is_file():
        raise BuildError(f"Missing file: data/{SAMPLE_ZIP}. Build the public sample again (see HOW_TO_RUN.txt).")
    return f"{path.stat().st_size / 1_000_000:.1f} MB"


def render_field_guide(header: list[str], rows: list[list[str]]) -> str:
    """One row per column of the sample file: meaning, a real example, how many sample records have it filled."""
    guide_header, guide_rows = read_csv(DATA / "sample-field-guide.csv")
    if guide_header != ["field", "meaning", "source", "note"]:
        raise BuildError("data/sample-field-guide.csv must have the columns field, meaning, source, note.")
    guide = {row[0]: row for row in guide_rows}
    missing = [name for name in header if name not in guide]
    extra = [name for name in guide if name not in header]
    if missing or extra:
        raise BuildError(f"sample-field-guide.csv does not match the sample columns. Missing: {missing}. Not in the sample: {extra}.")
    body = []
    for index, name in enumerate(header):
        values = [row[index] for row in rows]
        filled = sum(1 for value in values if value.strip())
        example = next((value for value in values if value.strip()), "")
        if len(example) > 48:
            example = example[:45] + "..."
        _field, meaning, source, note = guide[name]
        note_html = f'<br><span class="muted">{esc(note)}</span>' if note else ""
        body.append(
            f'<tr><th scope="row"><code>{esc(name)}</code></th><td>{esc(meaning)}{note_html}</td>'
            f'<td><code>{esc(example)}</code></td><td class="num">{filled} of {len(rows)}</td><td>{esc(source)}</td></tr>')
    return ('<div class="table-wrap"><table class="data-table"><caption class="sr-only">Meaning, example and fill count of each column in the sample file</caption>'
            '<thead><tr><th scope="col">Field</th><th scope="col">What it means</th><th scope="col">Example from the sample</th>'
            f'<th scope="col" class="num">Filled</th><th scope="col">Source</th></tr></thead><tbody>{"".join(body)}</tbody></table></div>')


def render_match_levels(header: list[str], rows: list[list[str]]) -> str:
    """Match levels with their meaning and how many sample records carry each, for the NPI link and the CMS link."""
    npi_index, cms_index = header.index("npi_match_level"), header.index("cms_match_level")
    npi_counts: dict[str, int] = {}
    cms_counts: dict[str, int] = {}
    for row in rows:
        npi_counts[row[npi_index]] = npi_counts.get(row[npi_index], 0) + 1
        cms_counts[row[cms_index]] = cms_counts.get(row[cms_index], 0) + 1
    levels = list(MATCH_LEVELS) + sorted(level for level in {*npi_counts, *cms_counts} if level and level not in MATCH_LEVELS)
    body = []
    for level in levels:
        agrees, use = MATCH_LEVELS.get(level, ("Not described yet.", "Ask us before you rely on this level."))
        body.append(f'<tr><th scope="row"><code>{esc(level)}</code></th><td>{esc(agrees)}</td><td>{esc(use)}</td>'
                    f'<td class="num">{npi_counts.get(level, 0)}</td><td class="num">{cms_counts.get(level, 0)}</td></tr>')
    blank_npi, blank_cms = npi_counts.get("", 0), cms_counts.get("", 0)
    if blank_npi or blank_cms:
        body.append('<tr><th scope="row"><span class="empty">(blank)</span></th><td>No match was found.</td>'
                    f'<td>The record has no identifier of this kind.</td><td class="num">{blank_npi}</td><td class="num">{blank_cms}</td></tr>')
    return ('<div class="table-wrap"><table class="data-table"><caption class="sr-only">Match levels, their meaning, and counts in the sample</caption>'
            '<thead><tr><th scope="col">Match level</th><th scope="col">What agreed</th><th scope="col">How to use it</th>'
            '<th scope="col" class="num">NPI links in sample</th><th scope="col" class="num">CMS links in sample</th></tr></thead>'
            f'<tbody>{"".join(body)}</tbody></table></div>')


def render_preview(header: list[str], rows: list[list[str]]) -> str:
    wanted = ["facility_name", "google_category", "npi", "ccn"]
    missing = [name for name in wanted if name not in header]
    if missing:
        raise BuildError(f"data/sample-facilities.csv is missing the columns {missing}. Build the sample file again.")
    indexes = [header.index(name) for name in wanted]
    return render_table(wanted, [[row[i] for i in indexes] for row in rows[:4]], "Four rows from the free sample", "data-table")


def render_pricing(tiers: list[dict[str, Any]], root: str) -> str:
    """Price cards. Optional per tier: badge, per_record, features (list), featured (the dark card)."""
    cards = []
    for tier in tiers:
        featured = bool(tier.get("featured", False))
        badge = f'<span class="price-badge">{esc(tier["badge"])}</span>' if tier.get("badge") else ""
        per_record = f'<p class="price-per">{esc(tier["per_record"])}</p>' if tier.get("per_record") else ""
        features = "".join(f"<li>{icon('check')}<span>{esc(item)}</span></li>" for item in tier.get("features", []))
        feature_list = f'<ul class="price-features">{features}</ul>' if features else ""
        button_class = "button primary" if featured else "button"
        cards.append(
            f'<li class="card price-card{" price-card-featured" if featured else ""}">'
            f'{badge}<h3>{esc(tier["name"])}</h3>'
            f'<p class="price">{esc(tier["price"])}</p>{per_record}'
            f'<p class="price-size">{esc(tier["size"])}</p>'
            f'<p class="price-detail">{esc(tier["detail"])}</p>{feature_list}'
            f'<a class="{button_class}" href="{root}contact.html?intent=custom&amp;volume={esc(tier["volume"])}">Request a Quote</a>'
            "</li>")
    return f'<ul class="cards cards-3 price-cards">{"".join(cards)}</ul>'


def render_stats(totals: dict[str, Any]) -> str:
    tiles = (
        (f'{totals["all_listings"]:,}', "facility listings collected"),
        (f'{totals["records"]:,}', "organised and linked to an NPI"),
        (f'{totals["states_with_records"]}', "states with records, counting DC"),
        (f'{totals["categories_listed"]}', "categories with 1,000 or more records"),
    )
    items = "".join(f'<li class="stat"><span class="stat-value">{value}</span><span class="stat-label">{esc(label)}</span></li>'
                    for value, label in tiles)
    return f'<ul class="stats">{items}</ul>'


def map_bins(states: dict[str, int]) -> list[int]:
    """Four cut points that split the states into five groups of about equal size."""
    ordered = sorted(states.values())
    return [ordered[min(len(ordered) - 1, (len(ordered) * step) // 5)] for step in (1, 2, 3, 4)]


def render_state_map(states: dict[str, int]) -> str:
    cuts = map_bins(states)
    tile_w, tile_h, gap = 70, 58, 6
    width = 12 * (tile_w + gap) - gap
    height = 8 * (tile_h + gap) - gap
    parts = [f'<svg class="state-map" viewBox="0 0 {width} {height}" role="img" '
             'aria-label="Tile map of the United States. Each tile is one state with its record count. Darker tiles have more records.">']
    for code, (col, row) in sorted(STATE_TILES.items()):
        count = states[code]
        level = sum(1 for cut in cuts if count >= cut)
        x, y = col * (tile_w + gap), row * (tile_h + gap)
        parts.append(
            f'<g><title>{esc(STATE_NAMES[code])}: {count:,} records</title>'
            f'<rect x="{x}" y="{y}" width="{tile_w}" height="{tile_h}" rx="6" fill="{MAP_RAMP[level]}"/>'
            f'<text class="map-code" x="{x + tile_w / 2:.0f}" y="{y + 25}" text-anchor="middle" fill="{MAP_TEXT[level]}">{code}</text>'
            f'<text class="map-count" x="{x + tile_w / 2:.0f}" y="{y + 44}" text-anchor="middle" fill="{MAP_TEXT[level]}">{count:,}</text></g>')
    parts.append("</svg>")

    bounds = [min(states.values()), *cuts, max(states.values()) + 1]
    legend = "".join(
        f'<li><svg class="swatch" viewBox="0 0 16 16" aria-hidden="true"><rect width="16" height="16" rx="3" fill="{MAP_RAMP[i]}"/></svg>'
        f"{bounds[i]:,} to {bounds[i + 1] - 1:,}</li>" for i in range(5))
    ordered = sorted(states.items(), key=lambda item: (-item[1], item[0]))
    rows = "".join(f'<tr><th scope="row">{esc(STATE_NAMES[code])}</th><td class="num">{count:,}</td></tr>' for code, count in ordered)
    table = ('<details class="map-details"><summary>Show the counts as a table</summary><div class="table-wrap">'
             '<table class="data-table"><caption class="sr-only">Records per state</caption>'
             f'<thead><tr><th scope="col">State</th><th scope="col" class="num">Records</th></tr></thead><tbody>{rows}</tbody></table></div></details>')
    return (f'<figure class="map-figure">{"".join(parts)}'
            f'<figcaption><ul class="map-legend" aria-label="Records per state">{legend}</ul></figcaption></figure>{table}')


def render_category_tables(categories: list[tuple[str, int]]) -> str:
    top = categories[0][1] if categories else 1
    half = math.ceil(len(categories) / 2)
    tables = []
    for start, chunk in ((0, categories[:half]), (half, categories[half:])):
        rows = "".join(
            f'<tr><td class="num">{start + i}</td><th scope="row">{esc(name)}</th><td class="num">{count:,}</td>'
            f'<td class="bar-cell">{bar_svg(count / top)}</td></tr>'
            for i, (name, count) in enumerate(chunk, start=1))
        tables.append('<div class="table-wrap"><table class="data-table"><caption class="sr-only">Records per category</caption>'
                      '<thead><tr><th scope="col" class="num">#</th><th scope="col">Category</th>'
                      '<th scope="col" class="num">Records</th><th scope="col"><span class="sr-only">Relative size</span></th></tr></thead>'
                      f"<tbody>{rows}</tbody></table></div>")
    return f'<div class="two-col table-pair">{"".join(tables)}</div>'


def render_senior_table(rows: list[tuple[str, int]]) -> str:
    top = max((count for _name, count in rows), default=1)
    body = "".join(
        f'<tr><th scope="row">{esc(name)}</th><td class="num">{count:,}</td><td class="bar-cell">{bar_svg(count / top)}</td></tr>'
        for name, count in rows)
    return ('<div class="table-wrap table-narrow"><table class="data-table"><caption class="sr-only">Senior care records per category</caption>'
            '<thead><tr><th scope="col">Category</th><th scope="col" class="num">Records</th>'
            f'<th scope="col"><span class="sr-only">Relative size</span></th></tr></thead><tbody>{body}</tbody></table></div>')


def render_completeness(rows: list[tuple[str, int, int]]) -> str:
    body = "".join(
        f'<tr><th scope="row"><code>{esc(FIELD_LABELS.get(field, field))}</code></th><td class="num">{filled:,}</td>'
        f'<td class="num">{percent_text(filled, total)}</td><td class="bar-cell">{bar_svg(filled / total if total else 0)}</td></tr>'
        for field, filled, total in rows)
    return ('<div class="table-wrap"><table class="data-table"><caption class="sr-only">How many records have each field filled</caption>'
            '<thead><tr><th scope="col">Field</th><th scope="col" class="num">Records filled</th><th scope="col" class="num">Share</th>'
            f'<th scope="col"><span class="sr-only">Share bar</span></th></tr></thead><tbody>{body}</tbody></table></div>')


def render_nav(config: dict[str, Any], current: str, root: str, footer: bool) -> str:
    links = []
    for page in config["pages"]:
        if not page.get("in_nav"):
            continue
        aria = ' aria-current="page"' if page["file"] == current and not footer else ""
        links.append(f'<a href="{root}{page["file"]}"{aria}>{esc(page["nav_label"])}</a>')
    return "\n        ".join(links)


def render_page(inputs: Inputs, page: dict[str, Any], shared: dict[str, str]) -> str:
    config = inputs.config
    is_404 = page["file"] == "404.html"
    # The 404 page is served for any address depth, so it needs links that start at the site root.
    root = config["base_path"] if is_404 else ""
    site_name = esc(config["site_name"])
    is_home = page["file"] == "index.html"
    page_title = f'{esc(page["title"])} | {site_name}'
    canonical = config["base_url"].rstrip("/") + config["base_path"] + ("" if is_home else page["file"])
    email = config["contact_email"]
    email_display = (f'<a href="mailto:{esc(email)}">{esc(email)}</a>' if email
                     else '<span class="ph">[PLACEHOLDER: business email address]</span>')
    values = {
        "content": inputs.pages[page["file"]],
        "page_title": page_title,
        "description": esc(page["description"]),
        "canonical": esc(canonical),
        "robots": '<meta name="robots" content="noindex">\n  ' if not page.get("in_sitemap") else "",
        "site_name": site_name,
        "nav": render_nav(config, page["file"], root, footer=False),
        "footer_nav": render_nav(config, page["file"], root, footer=True),
        "contact_email": esc(email),
        "contact_email_display": email_display,
        "pricing_cards": render_pricing(config["pricing"], root),
        **shared,
    }
    out = inputs.layout
    # "content" goes in first, so tokens inside the page fragment are filled by the same pass.
    for key in ["content", *[k for k in values if k != "content"]]:
        out = out.replace("{{" + key + "}}", values[key])
    out = ICON_RE.sub(lambda m: icon(m.group(1)), out)
    return out.replace("{{root}}", root)


def check_output(name: str, text: str, outputs: dict[str, str], base_path: str) -> list[str]:
    """Return one message per broken link, missing anchor, or leftover template token in a generated page."""
    problems = [f"{name}: leftover template token {token}" for token in sorted(set(TOKEN_RE.findall(text)))]
    for target in sorted(set(LINK_RE.findall(text))):
        if target.startswith(EXTERNAL_PREFIXES):
            continue
        path_part, _, fragment = target.partition("#")
        path_part = path_part.partition("?")[0]
        if path_part.startswith(base_path):
            path_part = path_part[len(base_path):]
        target_file = path_part or name
        if target_file in outputs:
            if fragment and fragment not in ID_RE.findall(outputs[target_file]):
                problems.append(f"{name}: link '{target}' points to an anchor that does not exist in {target_file}")
        elif not (ROOT / target_file).is_file():
            problems.append(f"{name}: link '{target}' points to a file that does not exist")
    return problems


# === OUTPUT ===
def write_outputs(inputs: Inputs, outputs: dict[str, str]) -> None:
    config = inputs.config
    for name, text in outputs.items():
        (ROOT / name).write_text(text, encoding="utf-8", newline="\n")
    base = config["base_url"].rstrip("/") + config["base_path"]
    urls = "".join(f"  <url><loc>{esc(base + ('' if p['file'] == 'index.html' else p['file']))}</loc></url>\n"
                   for p in config["pages"] if p.get("in_sitemap"))
    (ROOT / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + urls + "</urlset>\n",
        encoding="utf-8", newline="\n")
    (ROOT / "robots.txt").write_text(f"User-agent: *\nAllow: /\n\nSitemap: {base}sitemap.xml\n", encoding="utf-8", newline="\n")


def main() -> int:
    log_dir = ROOT / "logs"
    log_dir.mkdir(exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        handlers=[logging.StreamHandler(sys.stdout),
                  logging.FileHandler(log_dir / f"build-{datetime.now():%Y-%m-%d}.log", encoding="utf-8")],
    )
    log.info("build start")
    try:
        inputs = load_inputs()
        totals = inputs.totals
        shared = {
            "sample_table": render_table(inputs.sample_header, inputs.sample_rows[:SAMPLE_ROWS_SHOWN], "Rows from the free sample", "data-table nowrap"),
            "sample_rows_shown": str(min(SAMPLE_ROWS_SHOWN, len(inputs.sample_rows))),
            "sample_zip_size": sample_zip_size(),
            "field_guide_table": render_field_guide(inputs.sample_header, inputs.sample_rows),
            "match_levels_table": render_match_levels(inputs.sample_header, inputs.sample_rows),
            "sample_preview": render_preview(inputs.sample_header, inputs.sample_rows),
            "sample_row_count": str(len(inputs.sample_rows)),
            "sample_column_count": str(len(inputs.sample_header)),
            "stats": render_stats(totals),
            "state_map": render_state_map(inputs.states),
            "category_table": render_category_tables(inputs.categories),
            "completeness_table": render_completeness(inputs.completeness),
            "senior_table": render_senior_table(inputs.senior),
            "senior_total": f'{inputs.senior_totals["senior_records"]:,}',
            "senior_counted_on": esc(inputs.senior_totals["counted_on"]),
            "all_listings": f'{totals["all_listings"]:,}',
            "total_records": f'{totals["records"]:,}',
            "distinct_npis": f'{totals["distinct_npis"]:,}',
            "categories_listed": str(totals["categories_listed"]),
            "records_in_listed_categories": f'{totals["records_in_listed_categories"]:,}',
            "states_with_records": str(totals["states_with_records"]),
            "counted_on": esc(totals["counted_on"]),
        }
        outputs = {page["file"]: render_page(inputs, page, shared) for page in inputs.config["pages"]}
    except BuildError as err:
        log.error("%s", err)
        return 1

    problems: list[str] = []
    for name, text in outputs.items():
        problems += check_output(name, text, outputs, inputs.config["base_path"])
    if problems:
        for problem in problems:
            log.error("%s", problem)
        log.error("build stopped: %d problems, 0 files written", len(problems))
        return 1

    write_outputs(inputs, outputs)

    placeholder_total = 0
    for name, text in outputs.items():
        for found in PLACEHOLDER_RE.findall(text):
            placeholder_total += 1
            log.warning("placeholder in %s: %s", name, found)
    links_checked = sum(len(set(LINK_RE.findall(text))) for text in outputs.values())
    log.info("pages written: %d, plus sitemap.xml and robots.txt", len(outputs))
    log.info("links checked: %d, broken: 0", links_checked)
    log.info("counts shown: %s records, %d categories, %d states", f'{totals["records"]:,}', len(inputs.categories), len(inputs.states))
    log.info("sample rows: %d, placeholders left: %d", len(inputs.sample_rows), placeholder_total)
    if not inputs.config["contact_email"]:
        log.warning("contact_email is empty in site.json: the contact form cannot open an email until it is set")
    log.info("build end ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
