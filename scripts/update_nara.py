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
SPONAVI_TEAM_URL = "https://soccer.yahoo.co.jp/jleague/team/30985"
SPONAVI_PLAYER_URL = "https://soccer.yahoo.co.jp/jleague/team/30985/player"
NARA_PLAYER_URL = "https://naraclub.jp/player"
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
        return res.read().decode("utf-8", errors="replace")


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


def normalize_pos(pos_raw: str) -> str:
    p = unicodedata.normalize("NFKC", pos_raw or "").upper().strip()
    if "GK" in p or "ゴールキーパー" in p:
        return "GK"
    if "DF" in p or "ディフェンダー" in p:
        return "DF"
    if "MF" in p or "ミッドフィルダー" in p:
        return "MF"
    if "FW" in p or "フォワード" in p:
        return "FW"
    return "MF"


def fetch_nara_roster_origins() -> dict[str, dict]:
    """奈良クラブ公式選手一覧から背番号・ポジション・出身地を取得"""
    roster = {}
    try:
        html = fetch_html(NARA_PLAYER_URL)
        soup = BeautifulSoup(html, "html.parser")
        for a in soup.select("a[href*='/player/']"):
            txt = unicodedata.normalize("NFKC", a.get_text(" ", strip=True))
            m = re.search(r"(\d{1,2})\s+(GK|DF|MF|FW)\s+([^\d]+)", txt)
            if not m:
                continue
            num = int(m.group(1))
            pos = normalize_pos(m.group(2))
            name = re.sub(r"\s+", " ", m.group(3)).strip()
            roster[normalize_name(name)] = {
                "num": num,
                "pos": pos,
                "name": name,
                "origin": "",
            }
    except Exception as exc:
        print("Club roster fetch error:", exc)
    return roster


def fetch_players_and_stats() -> list[dict]:
    """スポーツナビ選手成績テーブル＋クラブ公式選手情報を結合して返す"""
    roster_map = fetch_nara_roster_origins()
    players_by_num: dict[int, dict] = {}

    try:
        html = fetch_html(SPONAVI_PLAYER_URL)
        soup = BeautifulSoup(html, "html.parser")

        for tr in soup.select("table tr"):
            cells = [td.get_text(" ", strip=True) for td in tr.find_all(["td", "th"])]
            if len(cells) < 5:
                continue

            row_norm = [unicodedata.normalize("NFKC", c).strip() for c in cells]
            # 背番号・ポジション・選手名・出場・先発・途中・得点を含む行を解析
            num_idx = -1
            pos_val = ""
            for idx, val in enumerate(row_norm[:4]):
                if val.isdigit() and 1 <= int(val) <= 99 and num_idx == -1:
                    num_idx = idx
                elif val.upper() in {"GK", "DF", "MF", "FW"}:
                    pos_val = val.upper()

            if num_idx == -1 or not pos_val:
                continue

            num = int(row_norm[num_idx])
            # 選手名セルを特定
            name = ""
            for val in row_norm[:5]:
                if not val.isdigit() and val.upper() not in {"GK", "DF", "MF", "FW"} and len(val) >= 2:
                    name = re.sub(r"\s+", " ", val).strip()
                    break
            if not name:
                continue

            # 数値列から出場・先発・途中・得点を抽出
            nums = [to_int(v) for v in row_norm[4:] if re.fullmatch(r"[-0-9]+", v)]
            apps = nums[0] if len(nums) >= 1 else 0
            starts = nums[1] if len(nums) >= 2 else 0
            subs = nums[2] if len(nums) >= 3 else max(0, apps - starts)
            goals = nums[3] if len(nums) >= 4 else 0

            extra = roster_map.get(normalize_name(name), {})
            players_by_num[num] = {
                "num": num,
                "pos": pos_val,
                "name": name,
                "origin": extra.get("origin", ""),
                "apps": apps,
                "starts": starts,
                "subs": subs,
                "goals": goals,
            }
    except Exception as exc:
        print("Sponavi player stats fetch error:", exc)

    # スポーツナビから取れなかった選手がいればクラブ公式一覧から補完
    for info in roster_map.values():
        num = info["num"]
        if num not in players_by_num:
            players_by_num[num] = {
                "num": num,
                "pos": info["pos"],
                "name": info["name"],
                "origin": info.get("origin", ""),
                "apps": 0,
                "starts": 0,
                "subs": 0,
                "goals": 0,
            }

    return [players_by_num[n] for n in sorted(players_by_num)]


def fetch_latest_mom(players: list[dict], prev_match: dict | None) -> dict | None:
    """奈良クラブ公式ニュースから直近のMAN OF THE MATCH記事を検出"""
    try:
        html = fetch_html(NARA_NEWS_URL)
        soup = BeautifulSoup(html, "html.parser")
        for a in soup.select("a"):
            title = unicodedata.normalize("NFKC", a.get_text(" ", strip=True))
            if "MAN OF THE MATCH" not in title.upper() and "MOM" not in title.upper():
                continue

            # タイトルから選手名を照合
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
            status_notes.append(
                f"J3(完了{len(results)}・予定{len(upcoming)})"
            )
    except Exception as exc:
        status_notes.append("J3日程エラー")
        print("Schedule fetch error:", exc)

    # 3. 所属選手・個人成績の更新
    try:
        players = fetch_players_and_stats()
        if players:
            data["players"] = players
            status_notes.append(f"選手({len(players)}名)")
    except Exception as exc:
        status_notes.append("選手取得エラー")
        print("Players fetch error:", exc)

    # 4. 前節 MAN OF THE MATCH の更新（取得できた場合のみ上書き）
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
