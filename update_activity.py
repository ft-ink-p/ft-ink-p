"""Update the profile activity chart using the GitHub contribution calendar."""

from datetime import date, datetime, time, timedelta
from html import escape
import json
import os
from pathlib import Path
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
START = "<!-- actividad:inicio -->"
END = "<!-- actividad:fin -->"
MONTHS = ("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic")
WEEKS = 12
QUERY = """
query ProfileActivity($login: String!, $from: DateTime!, $to: DateTime!) {
  user(login: $login) {
    contributionsCollection(from: $from, to: $to) {
      contributionCalendar {
        weeks {
          contributionDays { date contributionCount }
        }
      }
    }
  }
}
"""


def week_start(day):
    return day - timedelta(days=day.weekday())


def short_date(day):
    return f"{day.day} {MONTHS[day.month - 1]}"


def count_text(count):
    return f"{count:,}".replace(",", " ")


def fetch_calendar(login, start, now, token):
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
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "Content-Type": "application/json",
            "User-Agent": "Profile-Activity-GitHub-Actions",
        },
        method="POST",
    )
    with urlopen(request, timeout=25) as response:
        result = json.load(response)
    if result.get("errors"):
        messages = [error["message"] for error in result["errors"]]
        raise RuntimeError(f"GitHub GraphQL: {', '.join(messages)}")
    user = result["data"]["user"]
    if user is None:
        raise RuntimeError(f"No se encontró el usuario {login}.")
    days = user["contributionsCollection"]["contributionCalendar"]["weeks"]
    return {
        day: item["contributionCount"]
        for week in days
        for item in week["contributionDays"]
        if start <= (day := date.fromisoformat(item["date"])) <= now.date()
    }


def weekly_totals(calendar, start, today):
    weeks = []
    for index in range(WEEKS):
        monday = start + timedelta(weeks=index)
        last_day = min(today, monday + timedelta(days=6))
        dates = (monday + timedelta(days=i) for i in range((last_day - monday).days + 1))
        counts = [calendar.get(day, 0) for day in dates]
        weeks.append((monday, last_day, sum(counts), sum(count > 0 for count in counts)))
    return weeks


def chart_svg(weeks, today):
    total = sum(week[2] for week in weeks)
    maximum = max(week[2] for week in weeks)
    active = sum(week[3] for week in weeks)
    scale = max(1, maximum)
    start_text = short_date(weeks[0][0])
    end_text = short_date(today)
    description = f"{total} contribuciones en {active} días activos, del {start_text} al {end_text}."
    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="790" height="328" viewBox="0 0 790 328" role="img" aria-labelledby="title desc">',
        '<title id="title">Contribuciones por semana</title>',
        f'<desc id="desc">{escape(description)}</desc>',
        '<rect x="1" y="1" width="788" height="326" rx="20" fill="#101722" stroke="#303B53" stroke-width="2"/>',
        '<g font-family="Segoe UI, system-ui, sans-serif" fill="#F1F5FF">',
        '<rect x="30" y="33" width="8" height="24" rx="4" fill="#B8A8FF"/>',
        '<text x="54" y="53" font-size="26" font-weight="700">Contribuciones por semana</text>',
        f'<text x="754" y="51" text-anchor="end" fill="#A7B5CD" font-size="17">{start_text} – {end_text}</text>',
    ]
    for index, (number, label, color) in enumerate([
        (total, "Contribuciones", "#BDF974"),
        (active, "Días activos", "#78DDE9"),
        (maximum, "Mejor semana", "#B8A8FF"),
    ]):
        x = 30 + index * 247
        parts.extend([
            f'<rect x="{x}" y="76" width="236" height="71" rx="10" fill="#1B2638" stroke="#303B53"/>',
            f'<text x="{x + 14}" y="109" font-size="26" font-weight="700" fill="{color}">{count_text(number)}</text>',
            f'<text x="{x + 14}" y="132" font-size="14" fill="#C8D4E7">{label}</text>',
        ])
    for y in (176, 223, 270):
        parts.append(f'<path d="M56 {y}h684" fill="none" stroke="#303B53"/>')

    for index, (monday, _, count, _) in enumerate(weeks):
        x = 64 + index * 57
        height = max(2, round(92 * count / scale))
        if count == 0:
            color = "#43506A"
        elif index == WEEKS - 1:
            color = "#BDF974"
        else:
            color = "#A79BF4"
        parts.append(
            f'<rect x="{x}" y="{270 - height}" width="37" height="{height}" rx="3" fill="{color}">'
            f'<title>{short_date(monday)}: {count} contribuciones</title></rect>'
        )
        if index in (0, 3, 7, 11):
            parts.append(
                f'<text x="{x + 18}" y="293" text-anchor="middle" font-size="15" fill="#A7B5CD">{short_date(monday)}</text>'
            )
    parts.extend([
        '<text x="754" y="315" text-anchor="end" font-size="13" fill="#A7B5CD">La última barra es la semana en curso.</text>',
        "</g>",
        "</svg>",
    ])
    return "\n".join(parts) + "\n"


def activity_markdown(login, calendar, weeks):
    total = sum(week[2] for week in weeks)
    active = sum(week[3] for week in weeks)
    latest = max((day for day, count in calendar.items() if count > 0), default=None)
    last_activity = (
        f" Última actividad el **{short_date(latest)} de {latest.year}**." if latest else ""
    )
    rows = "\n".join(
        f"| {short_date(monday)} – {short_date(last_day)} | {count_text(count)} | {days} |"
        for monday, last_day, count, days in reversed(weeks)
    )
    contribution_label = "contribución" if total == 1 else "contribuciones"
    day_label = "día activo" if active == 1 else "días activos"
    return f"""<p align="center">
  <a href="https://github.com/{login}#contribution-activity"><img src="./profile/activity.svg" width="790" alt="Gráfico de contribuciones por semana." /></a>
</p>

**{count_text(total)} {contribution_label}** y **{active} {day_label}** en las últimas 12 semanas.{last_activity}

<details>
<summary>Ver detalle por semana</summary>

| Semana | Contribuciones | Días activos |
| --- | ---: | ---: |
{rows}

</details>"""


def replace_activity(readme, activity):
    if readme.count(START) != 1 or readme.count(END) != 1:
        raise ValueError("El README debe contener un par de marcadores de actividad.")
    before, _, rest = readme.partition(START)
    _, end, after = rest.partition(END)
    if not end:
        raise ValueError("Los marcadores de actividad están en un orden incorrecto.")
    return f"{before}{START}\n{activity}\n{END}{after}"


def main():
    now = datetime.now(ZoneInfo("America/Bogota"))
    today = now.date()
    start = week_start(today) - timedelta(weeks=WEEKS - 1)
    login = os.environ["GITHUB_REPOSITORY_OWNER"]
    readme = ROOT / "README.md"
    original = readme.read_text(encoding="utf-8-sig")

    calendar = fetch_calendar(login, start, now, os.environ["GITHUB_TOKEN"])
    weeks = weekly_totals(calendar, start, today)
    new_readme = replace_activity(original, activity_markdown(login, calendar, weeks))
    chart = chart_svg(weeks, today)
    (ROOT / "profile/activity.svg").write_text(chart, encoding="utf-8", newline="\n")
    readme.write_text(new_readme, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
