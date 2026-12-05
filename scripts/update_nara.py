import json
import re
import unicodedata
from datetime import datetime, timezone, timedelta
from pathlib import Path
from urllib.request import Request, urlopen
from bs4 import BeautifulSoup

STANDINGS_URL = "https://www.jleague.jp/j3/standings/"
SCHEDULE_URL = (
    "https://naraclub.jp/schedule-results/2026-27%E3%82%B7%E3%83%BC%E3%82%BA%E3%83%B3"
)
JSON_PATH = Path("data/nara_2026_27_live.json")


def fetch_html(url: str) -> str:
    req = Request(
        url,
        headers={
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0.0.0 Safari/537.36"
            )
        },
    )
    with urlopen(req, timeout=20) as res:
        return res.read().decode("utf-8", errors="replace")


def to_int(text: str, default: int = 0) -> int:
    cleaned = re.sub(r"[^0-9-]", "", text or "")
    try:
        return int(cleaned)
    except ValueError:
        return default


def clean_club_name(raw_club: str) -> str:
    text = re.sub(r"\s+", " ", raw_club or "").strip()
    if not text:
        return ""

    parts = text.split(" ")
    if len(parts) >= 2:
        first = parts[0]
        rest = " ".join(parts[1:])

        first_n = unicodedata.normalize("NFKC", first).lower()
        rest_n = unicodedata.normalize("NFKC", rest).lower()

        if rest_n == first_n or rest_n in first_n:
            return first

    return text


def fetch_j3_standings() -> list[dict]:
    html = fetch_html(STANDINGS_URL)
    soup = BeautifulSoup(html, "html.parser")
    standings = []

    for tr in soup.select("table tr"):
        cells = [td.get_text(" ", strip=True) for td in tr.find_all(["td", "th"])]
        if len(cells) < 10:
            continue

        rank = to_int(cells[0], default=-1)
        club = clean_club_name(cells[1])
        if rank < 1 or rank > 25 or not club:
            continue

        pts = to_int(cells[2])
        played = to_int(cells[3])
        w = to_int(cells[4])
        d = to_int(cells[5])
        l = to_int(cells[6])
        gf = to_int(cells[7])
        ga = to_int(cells[8])
        gd = to_int(cells[9], default=gf - ga)

        standings.append(
            {
                "rank": rank,
                "club": club,
                "pts": pts,
                "played": played,
                "w": w,
                "d": d,
                "l": l,
                "gf": gf,
                "ga": ga,
                "gd": gd,
            }
        )

    unique_by_rank = {}
    for row in standings:
        if row["rank"] not in unique_by_rank:
            unique_by_rank[row["rank"]] = row

    return [unique_by_rank[r] for r in sorted(unique_by_rank)]


def parse_match_card(match_text: str) -> tuple[str, str]:
    cleaned = unicodedata.normalize("NFKC", re.sub(r"\s+", " ", match_text or "")).strip()
    parts = re.split(r"\s+(?:vs|VS|ー|-)\s+", cleaned, maxsplit=1)
    if len(parts) == 2:
        return parts[0].strip(), parts[1].strip()
    return cleaned, "奈良クラブ"


def parse_score(score_text: str) -> tuple[int, int] | None:
    norm = unicodedata.normalize("NFKC", score_text or "")
    m = re.search(r"(\d+)\s*[-–−ー]\s*(\d+)", norm)
    if not m:
        return None
    return int(m.group(1)), int(m.group(2))


def fetch_nara_schedule_and_results() -> dict:
    html = fetch_html(SCHEDULE_URL)
    soup = BeautifulSoup(html, "html.parser")

    results = []
    upcoming = []
    league_match_count = 0

    for table in soup.select("table"):
        headers = [th.get_text(" ", strip=True) for th in table.find_all("th")]
        header_join = " ".join(headers)
        # 試合表っぽいテーブルを対象にする
        if "試合" not in header_join and "結果" not in header_join:
            continue

        for tr in table.find_all("tr"):
            tds = [td.get_text(" ", strip=True) for td in tr.find_all("td")]
            if len(tds) < 4:
                continue

            date_str = re.sub(r"\s+", " ", tds[0]).strip()
            match_str = tds[1] if len(tds) > 1 else ""
            ko_str = tds[2] if len(tds) > 2 else ""
            score_str = tds[3] if len(tds) > 3 else ""
            comp_str = tds[4] if len(tds) > 4 else "J3"
            venue_str = tds[6] if len(tds) > 6 else (tds[5] if len(tds) > 5 else "")

            home, away = parse_match_card(match_str)
            if "奈良" not in home and "奈良" not in away:
                continue

            comp_norm = unicodedata.normalize("NFKC", comp_str).strip()
            is_j3 = "J3" in comp_norm or "Ｊ３" in comp_str
            if is_j3:
                league_match_count += 1
                sec_label = f"J3 第{league_match_count}節"
            else:
                sec_label = comp_norm or "公式戦"

            date_full = f"{date_str} {ko_str}".strip()
            score_pair = parse_score(score_str)

            if score_pair is not None:
                hs, as_ = score_pair
                results.append(
                    {
                        "sec": sec_label,
                        "date": date_full,
                        "home": home,
                        "away": away,
                        "hs": hs,
                        "as": as_,
                        "venue": venue_str,
                    }
                )
            else:
                upcoming.append(
                    {
                        "sec": sec_label,
                        "date": date_full,
                        "home": home,
                        "away": away,
                        "venue": venue_str,
                    }
                )

    prev_match = results[-1] if results else None
    next_match = upcoming[0] if upcoming else None

    # 「日程・会場」タブは直近の予定・直近の結果が見やすいように並べる
    results_desc = list(reversed(results))

    return {
        "prevMatch": prev_match,
        "nextMatch": next_match,
        "upcoming": upcoming,
        "results": results_desc,
    }


def main() -> None:
    jst = timezone(timedelta(hours=9))
    now_str = datetime.now(jst).strftime("%Y/%m/%d %H:%M JST")

    data = {}
    if JSON_PATH.exists():
        try:
            data = json.loads(JSON_PATH.read_text(encoding="utf-8"))
        except Exception:
            data = {}
    if not isinstance(data, dict):
        data = {}

    data.setdefault("meta", {})
    data["meta"]["season"] = "2026/27"

    status_notes = []

    # 1. 順位表の更新
    try:
        fetched_standings = fetch_j3_standings()
        if len(fetched_standings) >= 10:
            data["standings"] = fetched_standings
            status_notes.append(f"順位表({len(fetched_standings)}クラブ)")
            print(f"Fetched {len(fetched_standings)} clubs successfully.")
        else:
            status_notes.append("順位表要確認")
            print(f"Warning: only {len(fetched_standings)} rows parsed.")
    except Exception as exc:
        status_notes.append("順位表エラー")
        print("Standings fetch error:", exc)

    # 2. 試合結果・日程の更新
    try:
        sched = fetch_nara_schedule_and_results()
        if sched["results"] or sched["upcoming"]:
            if sched["results"]:
                data["results"] = sched["results"]
                data["prevMatch"] = sched["results"][0]
                data["meta"]["roundLabel"] = f"{sched['results'][0]['sec']}終了時点"
            if sched["upcoming"]:
                data["upcoming"] = sched["upcoming"]
                data["nextMatch"] = sched["upcoming"][0]
            status_notes.append(
                f"日程/結果(完了{len(sched['results'])}・予定{len(sched['upcoming'])})"
            )
            print(
                f"Fetched results={len(sched['results'])}, upcoming={len(sched['upcoming'])}"
            )
        else:
            status_notes.append("日程パース要確認")
            print("Warning: no schedule/result rows parsed.")
    except Exception as exc:
        status_notes.append("日程エラー")
        print("Schedule fetch error:", exc)

    joined_notes = " / ".join(status_notes) if status_notes else "前回データ維持"
    data["meta"]["source"] = f"自動更新: {joined_notes}（{now_str}）"

    JSON_PATH.parent.mkdir(parents=True, exist_ok=True)
    JSON_PATH.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
