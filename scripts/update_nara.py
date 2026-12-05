import json
import re
import unicodedata
from datetime import datetime, timezone, timedelta
from pathlib import Path
from urllib.request import Request, urlopen
from bs4 import BeautifulSoup

STANDINGS_URL = "https://www.jleague.jp/j3/standings/"
NARA_SCHEDULE_URL = (
    "https://naraclub.jp/schedule-results/2026-27%E3%82%B7%E3%83%BC%E3%82%BA%E3%83%B3"
)
NARA_PLAYER_URL = "https://naraclub.jp/player"
# Jリーグ公式 クラブ別選手一覧・出場記録（複数候補）
PLAYER_STATS_CANDIDATE_URLS = [
    "https://www.jleague.jp/club/nara/player/",
    "https://www.jleague.jp/stats/j3/player/all/nara/",
    "https://data.j-league.or.jp/SFTP01/?team_id=30985",
]
NARA_NEWS_URL = "https://naraclub.jp/archives/category/info"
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
        raw = res.read()
        for enc in ("utf-8", "cp932", "euc-jp"):
            try:
                return raw.decode(enc)
            except UnicodeDecodeError:
                continue
        return raw.decode("utf-8", errors="replace")


def to_int(text: str, default: int = 0) -> int:
    cleaned = re.sub(r"[^0-9-]", "", text or "")
    try:
        return int(cleaned)
    except ValueError:
        return default


def normalize_name(name: str) -> str:
    return re.sub(r"[\s　]+", "", unicodedata.normalize("NFKC", name or "")).strip()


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


def clean_date_text(raw_date: str, raw_ko: str) -> str:
    d = re.sub(r"\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2}", "", raw_date or "")
    d = re.sub(r"\b\d{1,2}:\d{2}:\d{2}\b", "", d)
    d = re.sub(r"\s+", " ", d).strip()
    ko = re.sub(r"\s+", " ", raw_ko or "").strip()
    if ko and ko not in d:
        return f"{d} {ko}".strip()
    return d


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


def fetch_j3_matches_from_club_site() -> tuple[list[dict], list[dict]]:
    html = fetch_html(NARA_SCHEDULE_URL)
    soup = BeautifulSoup(html, "html.parser")
    results = []
    upcoming = []
    sec_num = 0

    for table in soup.select("table"):
        prev_heading = table.find_previous(["h2", "h3", "h4"])
        heading_text = unicodedata.normalize(
            "NFKC", prev_heading.get_text(" ", strip=True) if prev_heading else ""
        )
        if any(cup in heading_text for cup in ["ルヴァン", "天皇杯", "予選"]):
            continue

        for tr in table.find_all("tr"):
            tds = [td.get_text(" ", strip=True) for td in tr.find_all("td")]
            if len(tds) < 4:
                continue

            comp_norm = unicodedata.normalize("NFKC", tds[4] if len(tds) > 4 else "")
            if comp_norm and "J3" not in comp_norm:
                continue

            home, away = parse_match_card(tds[1])
            if "奈良" not in home and "奈良" not in away:
                continue

            sec_num += 1
            sec_label = f"第{sec_num}節"
            date_full = clean_date_text(tds[0], tds[2] if len(tds) > 2 else "")
            venue_str = tds[6] if len(tds) > 6 else (tds[5] if len(tds) > 5 else "")
            score_pair = parse_score(tds[3])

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

    return results, upcoming


def extract_players_generous(soup: BeautifulSoup) -> dict[int, dict]:
    """表形式・リスト形式・リンク形式を幅広く探索して選手を抽出"""
    found: dict[int, dict] = {}

    # パターン1: <table> 内の行を解析
    for tr in soup.select("table tr"):
        cells = [
            unicodedata.normalize("NFKC", td.get_text(" ", strip=True)).strip()
            for td in tr.find_all(["td", "th"])
        ]
        if len(cells) < 2:
            continue

        num = None
        pos = None
        name = ""
        nums = []

        for c in cells:
            # "10 選手名" のように同一セルに背番号と名前が入っているケースも分解
            m_combo = re.match(r"^(\d{1,2})\s+([^\d\s].{1,18})$", c)
            if m_combo and num is None:
                num = int(m_combo.group(1))
                if not name:
                    name = m_combo.group(2).strip()
                continue

            if num is None and re.fullmatch(r"\d{1,2}", c) and 1 <= int(c) <= 99:
                num = int(c)
            elif pos is None and c.upper() in {"GK", "DF", "MF", "FW"}:
                pos = c.upper()
            elif (
                not name
                and not re.fullmatch(r"[-0-9./cmkgCMKG()（）]+", c)
                and c.upper() not in {"GK", "DF", "MF", "FW"}
            ):
                cand = re.sub(r"\s+", " ", c).strip()
                if 2 <= len(cand) <= 22 and not any(
                    ng in cand for ng in ["背番号", "選手名", "ポジション", "出場", "得点", "生年月日"]
                ):
                    name = cand
            elif num is not None and re.fullmatch(r"\d{1,3}", c):
                val = int(c)
                if val <= 60:
                    nums.append(val)

        if num is not None and name and num not in found:
            apps = nums[0] if len(nums) >= 1 else 0
            goals = nums[-1] if len(nums) >= 2 else 0
            found[num] = {
                "num": num,
                "pos": pos or "MF",
                "name": name,
                "origin": "",
                "apps": apps,
                "starts": apps,
                "subs": 0,
                "goals": goals,
            }

    if len(found) >= 5:
        return found

    # パターン2: 選手個別ページへのリンク（/player/）と近接テキストから抽出
    current_pos = "MF"
    for tag in soup.find_all(["h2", "h3", "h4", "a", "li", "article", "div"]):
        txt = unicodedata.normalize("NFKC", tag.get_text(" ", strip=True)).strip()
        if tag.name in ("h2", "h3", "h4") and len(txt) <= 30:
            for code in ("GK", "DF", "MF", "FW"):
                if code in txt.upper():
                    current_pos = code
            continue

        href = tag.get("href") or ""
        if tag.name == "a" and "/player/" in href:
            # 親要素も含めて背番号・ポジション・名前を探す
            parent_txt = unicodedata.normalize(
                "NFKC", tag.parent.get_text(" ", strip=True) if tag.parent else txt
            )
            target = parent_txt if len(parent_txt) <= 80 else txt
            m = re.search(r"\b(\d{1,2})\b\s*(GK|DF|MF|FW)?\s*([一-龠ぁ-んァ-ヶー・A-Za-z\s]{2,20})", target)
            if m:
                num = int(m.group(1))
                pos = (m.group(2) or current_pos).upper()
                name = re.sub(r"\s+", " ", m.group(3)).strip()
                if 1 <= num <= 99 and 2 <= len(name) <= 20 and num not in found:
                    found[num] = {
                        "num": num,
                        "pos": pos,
                        "name": name,
                        "origin": "",
                        "apps": 0,
                        "starts": 0,
                        "subs": 0,
                        "goals": 0,
                    }

    return found


def fetch_players_and_stats() -> list[dict]:
    players_by_num: dict[int, dict] = {}

    # 1. 奈良クラブ公式選手ページから取得
    try:
        html = fetch_html(NARA_PLAYER_URL)
        soup = BeautifulSoup(html, "html.parser")
        club_found = extract_players_generous(soup)
        print(f"[DEBUG] NARA_PLAYER_URL found={len(club_found)}")
        players_by_num.update(club_found)
    except Exception as exc:
        print("[DEBUG] NARA_PLAYER_URL error:", exc)

    # 2. Jリーグ公式・成績ページから出場数・得点を取得して結合
    for url in PLAYER_STATS_CANDIDATE_URLS:
        try:
            html = fetch_html(url)
            soup = BeautifulSoup(html, "html.parser")
            stats_found = extract_players_generous(soup)
            print(f"[DEBUG] {url} found={len(stats_found)}")
            if len(stats_found) >= 5:
                for num, p in stats_found.items():
                    if num in players_by_num:
                        if p["apps"] > 0:
                            players_by_num[num]["apps"] = p["apps"]
                            players_by_num[num]["starts"] = p["starts"]
                        if p["goals"] > 0:
                            players_by_num[num]["goals"] = p["goals"]
                    else:
                        players_by_num[num] = p
                break
        except Exception as exc:
            print(f"[DEBUG] {url} error:", exc)

    return [players_by_num[n] for n in sorted(players_by_num)]


def fetch_latest_mom(players: list[dict], prev_match: dict | None) -> dict | None:
    try:
        html = fetch_html(NARA_NEWS_URL)
        soup = BeautifulSoup(html, "html.parser")
        for a in soup.select("a"):
            title = unicodedata.normalize("NFKC", a.get_text(" ", strip=True))
            if "MAN OF THE MATCH" not in title.upper() and "MOM" not in title.upper():
                continue

            matched_player = None
            for p in players:
                p_clean = normalize_name(p["name"])
                if p_clean and p_clean in normalize_name(title):
                    matched_player = p
                    break

            sec_text = prev_match["sec"] if prev_match else "前節"
            match_label = (
                f"{prev_match['home']} {prev_match['hs']}-{prev_match['as']} {prev_match['away']}"
                if prev_match
                else ""
            )

            if matched_player:
                return {
                    "sec": sec_text,
                    "matchLabel": match_label,
                    "num": str(matched_player["num"]),
                    "name": matched_player["name"],
                    "pos": matched_player["pos"],
                    "reason": title,
                }
    except Exception as exc:
        print("MOM fetch error:", exc)
    return None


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
    except Exception as exc:
        status_notes.append("順位表エラー")
        print("Standings fetch error:", exc)

    # 2. 明治安田J3リーグの試合結果・日程の更新
    try:
        results, upcoming = fetch_j3_matches_from_club_site()
        if results or upcoming:
            if results:
                results_desc = list(reversed(results))
                data["results"] = results_desc
                data["prevMatch"] = results_desc[0]
                data["meta"]["roundLabel"] = f"J3 {results_desc[0]['sec']}終了時点"
            if upcoming:
                data["upcoming"] = upcoming
                data["nextMatch"] = upcoming[0]
            status_notes.append(f"J3(完了{len(results)}・予定{len(upcoming)})")
    except Exception as exc:
        status_notes.append("J3日程エラー")
        print("Schedule fetch error:", exc)

    # 3. 所属選手・個人成績の更新
    try:
        players = fetch_players_and_stats()
        if len(players) >= 5:
            data["players"] = players
            status_notes.append(f"選手({len(players)}名)")
        else:
            status_notes.append(f"選手要確認({len(players)}名)")
    except Exception as exc:
        status_notes.append("選手取得エラー")
        print("Players fetch error:", exc)

    # 4. 前節 MAN OF THE MATCH の更新
    if (
        isinstance(data.get("manOfTheMatch"), dict)
        and data["manOfTheMatch"].get("name") == "選手名"
    ):
        data["manOfTheMatch"] = None

    try:
        mom = fetch_latest_mom(data.get("players", []), data.get("prevMatch"))
        if mom:
            data["manOfTheMatch"] = mom
            status_notes.append("MOM更新")
    except Exception as exc:
        print("MOM update error:", exc)

    joined_notes = " / ".join(status_notes) if status_notes else "前回データ維持"
    data["meta"]["source"] = f"自動更新: {joined_notes}（{now_str}）"

    JSON_PATH.parent.mkdir(parents=True, exist_ok=True)
    JSON_PATH.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
