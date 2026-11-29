#!/usr/bin/env python3
"""Generate a multi-year GitHub contribution calendar with animated snake heads.

Uses GitHub's GraphQL contributionsCollection one calendar year at a time.
Private contribution counts are included when the supplied token has the
required access (a classic PAT with read:user is the documented option).
"""
from __future__ import annotations

import datetime as dt
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

API_URL = "https://api.github.com/graphql"
LOGIN = os.environ.get("GITHUB_REPOSITORY_OWNER") or os.environ.get("GITHUB_USER_NAME") or "PachaiyappanV"
TOKEN = os.environ.get("GH_CONTRIBUTIONS_TOKEN") or os.environ.get("GITHUB_TOKEN")
OUT = Path("dist")

QUERY = """
query($login: String!, $from: DateTime!, $to: DateTime!) {
  user(login: $login) {
    createdAt
    contributionsCollection(from: $from, to: $to) {
      contributionCalendar {
        totalContributions
        weeks {
          contributionDays {
            date
            contributionCount
          }
        }
      }
    }
  }
}
"""


def graphql(payload: dict) -> dict:
    if not TOKEN:
        raise RuntimeError("Missing GH_CONTRIBUTIONS_TOKEN or GITHUB_TOKEN.")
    body = json.dumps({"query": QUERY, "variables": payload}).encode()
    request = urllib.request.Request(
        API_URL,
        data=body,
        headers={
            "Authorization": f"Bearer {TOKEN}",
            "Content-Type": "application/json",
            "Accept": "application/vnd.github+json",
            "User-Agent": "github-lifetime-contribution-snake",
        },
        method="POST",
    )
    for attempt in range(5):
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                result = json.loads(response.read().decode())
            if result.get("errors"):
                raise RuntimeError("GitHub GraphQL error: " + json.dumps(result["errors"]))
            return result["data"]
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode(errors="replace")
            if exc.code in (403, 429, 502, 503, 504) and attempt < 4:
                time.sleep(2 ** attempt)
                continue
            raise RuntimeError(f"GitHub API returned HTTP {exc.code}: {detail}") from exc
        except urllib.error.URLError:
            if attempt == 4:
                raise
            time.sleep(2 ** attempt)
    raise RuntimeError("GitHub API request failed after retries.")


def fetch_history() -> tuple[dict[int, dict[dt.date, int]], dict[int, int]]:
    now = dt.datetime.now(dt.timezone.utc)
    profile = graphql({
        "login": LOGIN,
        "from": "2008-01-01T00:00:00Z",
        "to": now.isoformat().replace("+00:00", "Z"),
    })["user"]
    if not profile:
        raise RuntimeError(f"GitHub user {LOGIN!r} was not found.")

    first_year = max(2008, dt.datetime.fromisoformat(
        profile["createdAt"].replace("Z", "+00:00")
    ).year)
    last_year = now.year
    history: dict[int, dict[dt.date, int]] = {}
    totals: dict[int, int] = {}

    for year in range(first_year, last_year + 1):
        start = f"{year}-01-01T00:00:00Z"
        end = min(
            dt.datetime(year, 12, 31, 23, 59, 59, tzinfo=dt.timezone.utc),
            now,
        ).isoformat().replace("+00:00", "Z")
        data = graphql({"login": LOGIN, "from": start, "to": end})["user"]
        calendar = data["contributionsCollection"]["contributionCalendar"]
        days: dict[dt.date, int] = {}
        for week in calendar["weeks"]:
            for day in week["contributionDays"]:
                date = dt.date.fromisoformat(day["date"])
                if date.year == year:
                    days[date] = int(day["contributionCount"])
        history[year] = days
        totals[year] = int(calendar["totalContributions"])
        print(f"{year}: {totals[year]} contributions")
    return history, totals


def esc(value: str) -> str:
    return (value.replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def make_svg(history: dict[int, dict[dt.date, int]], dark: bool) -> str:
    years = sorted(history)
    cell, gap = 5.2, 1.8
    step = cell + gap
    weeks_per_year = 53
    panel_w = weeks_per_year * step - gap
    panel_h = 7 * step - gap
    label_h, panel_gap_x, panel_gap_y = 18, 28, 18
    cols = 2
    rows = (len(years) + cols - 1) // cols
    margin = 14
    width = margin * 2 + cols * panel_w + (cols - 1) * panel_gap_x
    height = margin * 2 + rows * (label_h + panel_h) + (rows - 1) * panel_gap_y + 10

    bg = "#0d1117" if dark else "#ffffff"
    text = "#c9d1d9" if dark else "#24292f"
    muted = "#8b949e" if dark else "#57606a"
    empty = ["#161b22", "#0e4429", "#006d32", "#26a641", "#39d353"] if dark else [
        "#ebedf0", "#9be9a8", "#40c463", "#30a14e", "#216e39"
    ]

    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width:.0f}" height="{height:.0f}" viewBox="0 0 {width:.0f} {height:.0f}" role="img" aria-label="GitHub contribution history for {esc(LOGIN)}">',
        f'<rect width="100%" height="100%" rx="8" fill="{bg}"/>',
        f'<text x="{margin}" y="12" fill="{text}" font-family="Arial,sans-serif" font-size="10" font-weight="600">Contribution history · {years[0]}–{years[-1]}</text>',
    ]

    for idx, year in enumerate(years):
        col, row = idx % cols, idx // cols
        ox = margin + col * (panel_w + panel_gap_x)
        oy = margin + 16 + row * (label_h + panel_h + panel_gap_y)
        parts.append(
            f'<text x="{ox}" y="{oy}" fill="{text}" font-family="Arial,sans-serif" font-size="10" font-weight="600">{year}</text>'
        )

        jan1 = dt.date(year, 1, 1)
        first_monday = jan1 - dt.timedelta(days=jan1.weekday())
        path_points = []
        for day_offset in range((dt.date(year, 12, 31) - jan1).days + 1):
            date = jan1 + dt.timedelta(days=day_offset)
            week = (date - first_monday).days // 7
            weekday = date.weekday()
            x = ox + week * step
            y = oy + label_h + weekday * step
            count = history[year].get(date, 0)
            level = 0 if count == 0 else 1 if count == 1 else 2 if count <= 3 else 3 if count <= 6 else 4
            parts.append(
                f'<rect x="{x:.1f}" y="{y:.1f}" width="{cell:.1f}" height="{cell:.1f}" rx="1.1" fill="{empty[level]}">'
                f'<title>{date.isoformat()}: {count} contributions</title></rect>'
            )
            path_points.append((x + cell / 2, y + cell / 2))

        if len(path_points) > 1:
            path_d = "M " + " L ".join(f"{x:.1f} {y:.1f}" for x, y in path_points)
            snake = "#f78166" if dark else "#0969da"
            parts.append(
                f'<path d="{path_d}" fill="none" stroke="{snake}" stroke-width="1.7" '
                f'stroke-linecap="round" stroke-linejoin="round" opacity="0.20" '
                f'stroke-dasharray="18 10000"><animate attributeName="stroke-dashoffset" '
                f'from="0" to="-10000" dur="24s" repeatCount="indefinite"/></path>'
            )
            parts.append(
                f'<circle r="3.1" fill="{snake}" stroke="{bg}" stroke-width="1">'
                f'<animateMotion dur="24s" repeatCount="indefinite" path="{path_d}"/>'
                f'</circle>'
            )

    # Compact legend
    legend_y = height - 10
    parts.append(f'<text x="{width - 155:.1f}" y="{legend_y}" fill="{muted}" font-family="Arial,sans-serif" font-size="8">Less</text>')
    for level in range(5):
        x = width - 130 + level * 13
        parts.append(f'<rect x="{x}" y="{legend_y - 8}" width="9" height="9" rx="1.5" fill="{empty[level]}"/>')
    parts.append(f'<text x="{width - 55:.1f}" y="{legend_y}" fill="{muted}" font-family="Arial,sans-serif" font-size="8">More</text>')
    parts.append("</svg>")
    return "".join(parts)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    history, totals = fetch_history()
    if not history:
        raise RuntimeError("No contribution history was returned.")
    for filename, dark in (("github-snake.svg", False), ("github-snake-dark.svg", True)):
        (OUT / filename).write_text(make_svg(history, dark), encoding="utf-8")
    grand_total = sum(totals.values())
    print(f"Generated lifetime calendar for {LOGIN}: {grand_total} contributions across {len(history)} years.")
    print("Generated dist/github-snake.svg and dist/github-snake-dark.svg")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print(f"ERROR: {error}", file=sys.stderr)
        sys.exit(1)
