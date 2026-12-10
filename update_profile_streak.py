"""Generate the local profile card from GitHub's contribution calendar."""

from datetime import date, datetime, time, timedelta
import json
import os
from pathlib import Path
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

DAY = timedelta(days=1)
SPAN = 365
GRID_WEEKS = 26
MONTHS = ("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic")
COLORS = ("#27354C", "#476943", "#6C9754", "#9BCB65", "#C4FA80")
QUERY = """
query DailyActivity($login: String!, $from: DateTime!, $to: DateTime!) {
  user(login: $login) {
    contributionsCollection(from: $from, to: $to) {
      contributionCalendar {
        weeks { contributionDays { date contributionCount } }
      }
    }
  }
}
"""


def read_calendar(login, token, start, now):
    payload = {
        "query": QUERY,
        "variables": {
            "login": login,
            "from": datetime.combine(start, time.min, tzinfo=now.tzinfo).isoformat(),
            "to": now.isoformat(),
        },
    }
    request = Request(
        "https://api.github.com/graphql",
        method="POST",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "User-Agent": "GitHub-Profile-Activity",
        },
    )
    with urlopen(request, timeout=25) as response:
        result = json.load(response)
    if result.get("errors") or not result.get("data", {}).get("user"):
        raise RuntimeError(f"No fue posible leer el calendario de {login}. Revisa el acceso de GitHub Actions.")
    calendar = result["data"]["user"]["contributionsCollection"]["contributionCalendar"]
    today = now.date()
    return {
        day: row["contributionCount"]
        for week in calendar["weeks"]
        for row in week["contributionDays"]
        if start <= (day := date.fromisoformat(row["date"])) <= today
    }


def streaks(counts):
    """Return the current and the longest streak from oldest day to today."""
    run = longest = 0
    for count in counts:
        run = run + 1 if count else 0
        longest = max(longest, run)
    if counts and counts[-1] == 0:
        run = 0
        for count in reversed(counts[:-1]):
            if not count:
                break
            run += 1
    return run, longest


def svg_card(calendar, today, start):
    counts = [calendar.get(start + offset * DAY, 0) for offset in range(SPAN)]
    current, longest = streaks(counts)
    total = sum(counts)
    current_days = "día" if current == 1 else "días"
    longest_days = "día" if longest == 1 else "días"
    as_of = f"{today.day} {MONTHS[today.month - 1]} {today.year}"
    grid_start = today - timedelta(days=today.weekday(), weeks=GRID_WEEKS - 1)
    svg = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="790" height="330" viewBox="0 0 790 330" role="img" aria-labelledby="title desc">',
        '<title id="title">Racha y actividad diaria de GitHub</title>',
        f'<desc id="desc">Racha actual de {current} {current_days}, mejor racha de {longest} {longest_days} y {total} contribuciones en los últimos 365 días.</desc>',
        '<rect x="1" y="1" width="788" height="328" rx="23" fill="#101722" stroke="#354361"/>',
        '<g font-family="Segoe UI, DejaVu Sans, sans-serif">',
        '<rect x="29" y="29" width="8" height="24" rx="4" fill="#C4FA80"/>',
        '<text x="53" y="49" fill="#F4F6FF" font-size="27" font-weight="700">Racha diaria</text>',
        f'<text x="760" y="46" fill="#AAB9D3" font-size="15" text-anchor="end">365 días · {as_of}</text>',
    ]
    for index, (value, label, color) in enumerate((
        (f"{current} {'día' if current == 1 else 'días'}", "Racha actual", "#C4FA80"),
        (f"{longest} {'día' if longest == 1 else 'días'}", "Mejor racha", "#B9A9FF"),
        (f"{total:,}".replace(",", " "), "Contribuciones", "#80DDEB"),
    )):
        x = 29 + 247 * index
        svg += [
            f'<rect x="{x}" y="70" width="235" height="72" rx="12" fill="#1C2940" stroke="#354361"/>',
            f'<text x="{x+15}" y="104" fill="{color}" font-size="26" font-weight="700">{value}</text>',
            f'<text x="{x+15}" y="127" fill="#C9D5E9" font-size="14">{label}</text>',
        ]
    last_month = None
    for column in range(GRID_WEEKS):
        monday = grid_start + timedelta(weeks=column)
        x = 66 + column * 26
        if monday.month != last_month:
            svg.append(f'<text x="{x}" y="166" fill="#AAB9D3" font-size="13">{MONTHS[monday.month - 1]}</text>')
            last_month = monday.month
        for row in range(7):
            day = monday + row * DAY
            if day > today:
                break
            count = calendar.get(day, 0)
            color = COLORS[sum(count >= threshold for threshold in (1, 3, 6, 10))]
            svg.append(
                f'<rect x="{x}" y="{176 + row * 17}" width="19" height="13" rx="3" fill="{color}">'
                f'<title>{day.isoformat()}: {count}</title></rect>'
            )
    for row, name in ((0, "Lun"), (2, "Mié"), (4, "Vie")):
        svg.append(f'<text x="30" y="{187 + row * 17}" fill="#AAB9D3" font-size="12">{name}</text>')
    svg.append('<text x="30" y="312" fill="#AAB9D3" font-size="13">Un cuadro por día · 26 semanas</text>')
    svg.append('<text x="591" y="312" fill="#AAB9D3" font-size="13">Menos</text>')
    for index, color in enumerate(COLORS):
        svg.append(f'<rect x="{638 + index * 19}" y="301" width="13" height="13" rx="3" fill="{color}"/>')
    svg += ['<text x="736" y="312" fill="#AAB9D3" font-size="13">Más</text>', "</g>", "</svg>"]
    return "\n".join(svg) + "\n"


def main():
    now = datetime.now(ZoneInfo("America/Bogota"))
    today = now.date()
    start = today - (SPAN - 1) * DAY
    calendar = read_calendar(
        os.environ["GITHUB_REPOSITORY_OWNER"], os.environ["GITHUB_TOKEN"], start, now,
    )
    Path(__file__).with_name("perfil-racha.svg").write_text(
        svg_card(calendar, today, start), encoding="utf-8", newline="\n",
    )


if __name__ == "__main__":
    main()
