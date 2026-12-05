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
JLEAGUE_CLUB_PLAYER_URL = "https://www.jleague.jp/club/nara/player/"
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


def clean_player_name(raw_name: str) -> str:
    s = unicodedata.normalize("NFKC", raw_name or "").strip()
    # 先頭や末尾に付いたポジション表記・背番号・記号を除去
    s = re.sub(r"^(?:GK|DF|MF|FW)\s*", "", s, flags=re.IGNORECASE)
    s = re.sub(r"\s*(?:GK|DF|MF|FW)$", "", s, flags=re.IGNORECASE)
    s = re.sub(r"\b\d{1,2}\b", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def detect_pos_from_text(text: str) -> str | None:
    u = unicodedata.normalize("NFKC", text or "").upper()
    for code in ("GK", "DF", "MF", "FW"):
        if re.search(rf"(?<![A-Z]){code}(?![A-Z])", u):
            return code
    return None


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


def fetch_nara_club_roster_clean() -> list[dict]:
    """奈良クラブ公式選手ページから重複なく背番号・ポジション・選手名を抽出"""
    html = fetch_html(NARA_PLAYER_URL)
    soup = BeautifulSoup(html, "html.parser")

    seen_keys: set[str] = set()
    players: list[dict] = []

    # 選手詳細ページへのリンク（/player/123 など）を基準に1選手1件で抽出
    for a in soup.select("a[href*='/player/']"):
        href = a.get("href") or ""
        if href.rstrip("/").endswith("/player"):
            continue

        own_txt = unicodedata.normalize("NFKC", a.get_text(" ", strip=True)).strip()
        container = a.find_parent(["li", "article", "div"])
        box_txt = unicodedata.normalize(
            "NFKC", container.get_text(" ", strip=True) if container else own_txt
        )
        # カード全体が大きすぎる場合はリンク自身のテキストを使う
        sample_txt = box_txt if len(box_txt) <= 90 else own_txt

        num_m = re.search(r"\b(\d{1,2})\b", sample_txt)
        if not num_m:
            continue
        num = int(num_m.group(1))
        if not (1 <= num <= 99):
            continue

        pos = detect_pos_from_text(sample_txt)
        if not pos:
            prev_h = a.find_previous(["h2", "h3", "h4"])
            if prev_h:
                pos = detect_pos_from_text(prev_h.get_text(" ", strip=True))
        pos = pos or "MF"

        raw_name = re.sub(rf"\b{num}\b", " ", own_txt if own_txt else sample_txt)
        name = clean_player_name(raw_name)
        if not name or len(name) < 2 or len(name) > 16:
            continue
        if any(ng in name for ng in ["詳細", "プロフィール", "選手一覧", "GK", "DF", "MF", "FW"]):
            continue

        key = f"{num}_{normalize_name(name)}"
        name_only_key = normalize_name(name)
        if key in seen_keys or name_only_key in {normalize_name(p["name"]) for p in players}:
            continue
        seen_keys.add(key)

        players.append(
            {
                "num": num,
                "pos": pos,
                "name": name,
                "origin": "",
                "apps": 0,
                "starts": 0,
                "subs": 0,
                "goals": 0,
            }
        )

    return sorted(players, key=lambda x: x["num"])


def merge_jleague_stats(players: list[dict]) -> list[dict]:
    """Jリーグ公式ページから選手名に一致する出場数・得点数を反映"""
    try:
        html = fetch_html(JLEAGUE_CLUB_PLAYER_URL)
        soup = BeautifulSoup(html, "html.parser")
        stats_by_name: dict[str, tuple[int, int]] = {}

        for tr in soup.select("table tr"):
            cells = [
                unicodedata.normalize("NFKC", c.get_text(" ", strip=True)).strip()
                for c in tr.find_all(["td", "th"])
            ]
            if len(cells) < 3:
                continue

            row_joined = " ".join(cells)
            matched_p = None
            for p in players:
                n_clean = normalize_name(p["name"])
                if n_clean and n_clean in normalize_name(row_joined):
                    matched_p = p
                    break

            if not matched_p:
                continue

            nums = [int(c) for c in cells if re.fullmatch(r"\d{1,3}", c) and int(c) <= 60]
            # 背番号と重ならないように後ろ側の数値列から出場・得点を推定
            if len(nums) >= 2:
                apps = nums[-2]
                goals = nums[-1]
                stats_by_name[normalize_name(matched_p["name"])] = (apps, goals)

        for p in players:
            nk = normalize_name(p["name"])
            if nk in stats_by_name:
                apps, goals = stats_by_name[nk]
                p["apps"] = apps
                p["starts"] = apps
                p["goals"] = goals
    except Exception as exc:
        print("Stats merge error:", exc)

    return players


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
        players = fetch_nara_club_roster_clean()
        if len(players) >= 5:
            players = merge_jleague_stats(players)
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
